"""Akun tutor yang sedang login: ubah profil (nama, nomor HP) dan ganti password.

Dipakai oleh halaman Profil dan Ubah password di dasbor (frontend/shell.js).
- Email tidak bisa diubah (dipakai untuk masuk).
- Ganti password wajib memasukkan password lama; salah memasukkan berulang kali dibatasi per akun.
- Sesi login lain yang masih aktif tetap berlaku sampai kedaluwarsa (token bersifat stateless).
"""
import logging
import re
import threading
import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import get_current_user, hash_password, verify_password
from database import get_db_connection

logger = logging.getLogger("ourtutorify")

router = APIRouter(prefix="/api/account", tags=["account"])

PHONE_PATTERN = re.compile(r"^[0-9+\-\s()]{6,20}$")
MAX_FAILS = 5               # password lama salah yang diizinkan ...
WINDOW_SECONDS = 15 * 60    # ... dalam rentang waktu ini, per akun


# ---- pembatas percobaan (di memori; reset saat server restart) ----
_fails: dict = {}
_lock = threading.Lock()


def _recent(user_id: str) -> list:
    now = time.time()
    recent = [t for t in _fails.get(user_id, []) if now - t < WINDOW_SECONDS]
    if recent:
        _fails[user_id] = recent
    else:
        _fails.pop(user_id, None)
    return recent


def _check_not_locked(user_id: str) -> None:
    with _lock:
        recent = _recent(user_id)
        if len(recent) >= MAX_FAILS:
            wait = int(WINDOW_SECONDS - (time.time() - recent[0])) + 1
            raise HTTPException(
                status_code=429,
                detail=f"Terlalu banyak percobaan. Coba lagi dalam {max(1, (wait + 59) // 60)} menit.",
                headers={"Retry-After": str(wait)},
            )


def _record_fail(user_id: str) -> None:
    with _lock:
        _recent(user_id)
        _fails.setdefault(user_id, []).append(time.time())


def _clear_fails(user_id: str) -> None:
    with _lock:
        _fails.pop(user_id, None)


def _server_error() -> HTTPException:
    return HTTPException(status_code=500, detail="Terjadi kesalahan pada server")


# ---- model ----
class ProfileUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    phone_number: Optional[str] = Field(default=None, max_length=30)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=72)
    new_password: str = Field(min_length=8, max_length=72)


# ---- endpoint ----
@router.get("/profile")
def get_profile(user: dict = Depends(get_current_user)):
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT name, email, phone_number FROM users WHERE id = %s;", (user["id"],))
                row = cur.fetchone()
    except Exception:
        logger.exception("Gagal membaca profil")
        raise _server_error()
    if not row:
        raise HTTPException(status_code=404, detail="Akun tidak ditemukan")
    return {"status": "success", "data": dict(row)}


@router.put("/profile")
def update_profile(body: ProfileUpdate, user: dict = Depends(get_current_user)):
    name = body.name.strip()
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="Nama minimal 2 karakter")
    phone = (body.phone_number or "").strip() or None
    if phone and not PHONE_PATTERN.match(phone):
        raise HTTPException(status_code=400, detail="Nomor HP tidak valid (6-20 karakter: angka, +, -, spasi, tanda kurung)")
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE users SET name = %s, phone_number = %s WHERE id = %s RETURNING name, email, phone_number;",
                    (name, phone, user["id"]),
                )
                row = cur.fetchone()
    except Exception:
        logger.exception("Gagal menyimpan profil")
        raise _server_error()
    if not row:
        raise HTTPException(status_code=404, detail="Akun tidak ditemukan")
    return {"status": "success", "data": dict(row)}


@router.post("/change-password")
def change_password(body: PasswordChange, user: dict = Depends(get_current_user)):
    if len(body.new_password.encode("utf-8")) > 72:
        raise HTTPException(status_code=400, detail="Password baru terlalu panjang (maks 72 byte)")
    if body.new_password == body.current_password:
        raise HTTPException(status_code=400, detail="Password baru harus berbeda dari yang lama")
    _check_not_locked(user["id"])

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT password_hash FROM users WHERE id = %s;", (user["id"],))
                row = cur.fetchone()
                if not row or not verify_password(body.current_password, row["password_hash"]):
                    ok = False
                else:
                    ok = True
                    cur.execute(
                        "UPDATE users SET password_hash = %s WHERE id = %s;",
                        (hash_password(body.new_password), user["id"]),
                    )
    except Exception:
        logger.exception("Gagal mengganti password")
        raise _server_error()

    if not ok:
        _record_fail(user["id"])
        raise HTTPException(status_code=400, detail="Password saat ini salah")
    _clear_fails(user["id"])
    return {"status": "success", "message": "Password berhasil diganti"}
