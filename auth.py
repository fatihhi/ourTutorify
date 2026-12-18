import os
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from config import JWT_SECRET
from database import get_db_connection

if not JWT_SECRET:
    raise RuntimeError("JWT_SECRET belum diatur. Tambahkan ke file .env.")

COOKIE_NAME = "ourtutorify_session"
TOKEN_HOURS = 12
# Ubah ke true di .env saat website sudah memakai HTTPS (deploy)
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"

router = APIRouter(prefix="/api/auth", tags=["auth"])


# ==========================================
# PASSWORD & TOKEN
# ==========================================
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_token(user_id: str, role: str) -> str:
    payload = {
        "sub": user_id,
        "role": role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=TOKEN_HOURS),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


# ==========================================
# DEPENDENCY: dipakai untuk melindungi endpoint lain
# ==========================================
def get_current_user(request: Request) -> dict:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="Belum login")
    try:
        data = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Sesi tidak valid atau sudah berakhir")

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, name, email, role, phone_number FROM users WHERE id = %s;", (data["sub"],))
            user = cur.fetchone()
    if not user:
        raise HTTPException(status_code=401, detail="Akun tidak ditemukan")
    return dict(user)


def require_tutor(user: dict = Depends(get_current_user)) -> dict:
    if user["role"] != "TUTOR":
        raise HTTPException(status_code=403, detail="Hanya untuk akun tutor")
    return user


# ==========================================
# MODEL REQUEST
# ==========================================
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(pattern=EMAIL_PATTERN, max_length=100)
    password: str = Field(min_length=8, max_length=72)
    phone_number: str | None = Field(default=None, max_length=20, pattern=r"^[0-9+\-\s()]{6,20}$")


class ProfileUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    phone_number: str | None = Field(default=None, max_length=20, pattern=r"^[0-9+\-\s()]{6,20}$")


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=72)
    new_password: str = Field(min_length=8, max_length=72)


class LoginRequest(BaseModel):
    email: str = Field(max_length=100)
    password: str = Field(max_length=72)


def _set_session_cookie(response: Response, user_id: str, role: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=create_token(user_id, role),
        max_age=TOKEN_HOURS * 3600,
        httponly=True,   # tidak bisa dibaca JavaScript, melindungi dari XSS
        samesite="lax",
        secure=COOKIE_SECURE,
    )


# ==========================================
# ENDPOINT
# ==========================================
@router.post("/register")
def register(body: RegisterRequest, response: Response):
    # Pendaftaran publik hanya untuk TUTOR. Akun lain dibuat lewat alur lain.
    if len(body.password.encode("utf-8")) > 72:
        raise HTTPException(status_code=400, detail="Password terlalu panjang (maks 72 byte)")

    email = body.email.strip().lower()
    user_id = str(uuid.uuid4())
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM users WHERE email = %s;", (email,))
                if cur.fetchone():
                    raise HTTPException(status_code=409, detail="Email sudah terdaftar")
                cur.execute(
                    """
                    INSERT INTO users (id, name, email, password_hash, phone_number, role)
                    VALUES (%s, %s, %s, %s, %s, 'TUTOR');
                    """,
                    (user_id, body.name.strip(), email, hash_password(body.password), body.phone_number),
                )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=500, detail="Pendaftaran gagal, coba lagi nanti")

    _set_session_cookie(response, user_id, "TUTOR")
    return {"status": "success", "data": {"id": user_id, "name": body.name.strip(), "email": email, "role": "TUTOR"}}


@router.post("/login")
def login(body: LoginRequest, response: Response):
    email = body.email.strip().lower()
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, email, role, password_hash FROM users WHERE email = %s;", (email,)
            )
            user = cur.fetchone()

    # Pesan sengaja dibuat sama agar tidak membocorkan email mana yang terdaftar
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Email atau password salah")

    _set_session_cookie(response, user["id"], user["role"])
    return {
        "status": "success",
        "data": {"id": user["id"], "name": user["name"], "email": user["email"], "role": user["role"]},
    }


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME)
    return {"status": "success", "message": "Berhasil keluar"}


@router.get("/me")
def me(user: dict = Depends(get_current_user)):
    return {"status": "success", "data": user}


@router.put("/me")
def update_me(body: ProfileUpdate, user: dict = Depends(get_current_user)):
    """Ubah nama dan nomor HP akun yang sedang masuk. Email tidak bisa diubah."""
    name = body.name.strip()
    phone = (body.phone_number or "").strip() or None
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET name = %s, phone_number = %s WHERE id = %s;", (name, phone, user["id"]))
    except Exception:
        raise HTTPException(status_code=500, detail="Gagal menyimpan perubahan, coba lagi nanti")
    return {"status": "success", "data": {**user, "name": name, "phone_number": phone}}


@router.post("/change-password")
def change_password(body: PasswordChange, user: dict = Depends(get_current_user)):
    if len(body.new_password.encode("utf-8")) > 72:
        raise HTTPException(status_code=400, detail="Password baru terlalu panjang (maks 72 byte)")
    if body.new_password == body.current_password:
        raise HTTPException(status_code=400, detail="Password baru harus berbeda dari yang lama")
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT password_hash FROM users WHERE id = %s;", (user["id"],))
                row = cur.fetchone()
                # 400 (bukan 401) agar halaman tidak mengira sesi berakhir
                if not row or not verify_password(body.current_password, row["password_hash"]):
                    raise HTTPException(status_code=400, detail="Password saat ini salah")
                cur.execute(
                    "UPDATE users SET password_hash = %s WHERE id = %s;",
                    (hash_password(body.new_password), user["id"]),
                )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=500, detail="Gagal mengganti password, coba lagi nanti")
    return {"status": "success", "message": "Password berhasil diganti"}
