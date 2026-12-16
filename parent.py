"""Tampilan orang tua: masuk dengan PIN murid, hanya baca.

Prinsip keamanan:
- Sesi orang tua PUNYA COOKIE SENDIRI (ourtutorify_parent), terpisah dari sesi tutor.
  Token-nya bertanda typ="parent" dan hanya memuat daftar id murid yang PIN-nya sudah dimasukkan.
- Setiap endpoint memeriksa bahwa murid yang diminta ada di daftar itu. Orang tua tidak pernah
  bisa melihat murid lain, dan tidak ada endpoint tulis di sini.
- PIN tidak pernah dikirim balik ke browser dan tidak dicatat di log.
- Satu-satunya penulisan: orang tua boleh menandai "saya sudah transfer" pada tagihan anaknya yang belum lunas.
  Itu hanya pemberitahuan; tutor-lah yang memastikan dan menandai lunas.
- Percobaan PIN salah dibatasi per alamat IP (lihat MAX_FAILS / WINDOW_SECONDS).
"""
import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import storage
from auth import COOKIE_SECURE
from config import JWT_SECRET
from database import get_db_connection
from payment_rules import effective_status

logger = logging.getLogger("ourtutorify")

router = APIRouter(prefix="/api/parent", tags=["parent"])

PARENT_COOKIE = "ourtutorify_parent"
SESSION_HOURS = 24 * 7      # orang tua tetap masuk selama 7 hari (atau sampai menekan Keluar)
MAX_CHILDREN = 6            # jumlah anak maksimal dalam satu sesi

MAX_FAILS = 5               # PIN salah yang diizinkan ...
WINDOW_SECONDS = 10 * 60    # ... dalam rentang waktu ini, per alamat IP

def ensure_parent_schema() -> None:
    """Kolom penanda 'orang tua mengabari sudah transfer'. Aman dijalankan berulang."""
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("ALTER TABLE payments ADD COLUMN IF NOT EXISTS parent_claimed_at TIMESTAMP;")
                cur.execute("ALTER TABLE payments ADD COLUMN IF NOT EXISTS proof_photo VARCHAR(10);")
    except Exception:
        logger.exception("Gagal menyiapkan kolom parent_claimed_at")


ensure_parent_schema()

INTERNAL_FILE_PREFIX = "/api/materials/"   # sama dengan main.py: penanda file yang diunggah ke website
PIN_FORMAT = re.compile(r"^[A-Z0-9]{4,10}$")
HTTP_URL = re.compile(r"^https?://\S+$")


# ==========================================
# PEMBATAS PERCOBAAN PIN (disimpan di memori; reset saat server restart)
# ==========================================
_fails: dict = {}
_fails_lock = threading.Lock()


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _recent_fails(ip: str) -> list:
    now = time.time()
    recent = [t for t in _fails.get(ip, []) if now - t < WINDOW_SECONDS]
    if recent:
        _fails[ip] = recent
    else:
        _fails.pop(ip, None)
    return recent


def _check_not_locked(ip: str) -> None:
    with _fails_lock:
        recent = _recent_fails(ip)
        if len(recent) >= MAX_FAILS:
            wait = int(WINDOW_SECONDS - (time.time() - recent[0])) + 1
            minutes = max(1, (wait + 59) // 60)
            raise HTTPException(
                status_code=429,
                detail=f"Terlalu banyak PIN salah. Coba lagi dalam {minutes} menit.",
                headers={"Retry-After": str(wait)},
            )


def _record_fail(ip: str) -> None:
    with _fails_lock:
        _recent_fails(ip)
        _fails.setdefault(ip, []).append(time.time())


def _clear_fails(ip: str) -> None:
    with _fails_lock:
        _fails.pop(ip, None)


# ==========================================
# SESI
# ==========================================
def _make_token(student_ids: list) -> str:
    payload = {
        "sub": "parent-view",   # bukan id user mana pun, jadi tidak bisa dipakai di endpoint tutor
        "typ": "parent",
        "sids": student_ids,
        "exp": datetime.now(timezone.utc) + timedelta(hours=SESSION_HOURS),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def _read_student_ids(request: Request) -> Optional[list]:
    """Daftar id murid dalam sesi, atau None jika tidak ada sesi orang tua yang sah."""
    token = request.cookies.get(PARENT_COOKIE)
    if not token:
        return None
    try:
        data = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    if data.get("typ") != "parent":
        return None
    ids = data.get("sids")
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        return None
    return ids


def parent_session(request: Request, response: Response) -> list:
    ids = _read_student_ids(request)
    if not ids:
        raise HTTPException(status_code=401, detail="Silakan masukkan PIN anak Anda")
    response.headers["Cache-Control"] = "no-store"
    return ids


def _set_cookie(response: Response, student_ids: list) -> None:
    response.set_cookie(
        key=PARENT_COOKIE,
        value=_make_token(student_ids),
        max_age=SESSION_HOURS * 3600,
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
    )


def _fetch_children(cur, student_ids: list) -> list:
    if not student_ids:
        return []
    cur.execute(
        """
        SELECT s.id, s.full_name, s.grade_level, subj.subject_name, u.name AS tutor_name
        FROM students s
        LEFT JOIN subjects subj ON s.subject_id = subj.id
        JOIN users u ON s.tutor_id = u.id
        WHERE s.id = ANY(%s)
        ORDER BY s.full_name;
        """,
        (student_ids,),
    )
    return [dict(r) for r in cur.fetchall()]


def _server_error() -> HTTPException:
    return HTTPException(status_code=500, detail="Terjadi kesalahan pada server")


# ==========================================
# MODEL
# ==========================================
class PinLogin(BaseModel):
    pin: str = Field(min_length=1, max_length=30)


# ==========================================
# ENDPOINT
# ==========================================
@router.post("/login")
def parent_login(body: PinLogin, request: Request, response: Response):
    ip = _client_ip(request)
    _check_not_locked(ip)

    pin = re.sub(r"\s+", "", body.pin).upper()
    student_id = None
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                if PIN_FORMAT.match(pin):
                    cur.execute("SELECT id FROM students WHERE UPPER(student_code) = %s;", (pin,))
                    row = cur.fetchone()
                    student_id = row["id"] if row else None
    except Exception:
        logger.exception("Gagal memeriksa PIN")
        raise _server_error()

    if not student_id:
        _record_fail(ip)
        raise HTTPException(status_code=401, detail="PIN tidak ditemukan. Periksa lagi, atau tanyakan ke tutor.")

    _clear_fails(ip)
    ids = _read_student_ids(request) or []
    if student_id not in ids:
        if len(ids) >= MAX_CHILDREN:
            raise HTTPException(status_code=400, detail=f"Maksimal {MAX_CHILDREN} anak dalam satu sesi.")
        ids.append(student_id)
    _set_cookie(response, ids)
    response.headers["Cache-Control"] = "no-store"

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                children = _fetch_children(cur, ids)
    except Exception:
        logger.exception("Gagal mengambil daftar anak")
        raise _server_error()
    return {"status": "success", "data": {"children": children, "added_id": student_id}}


@router.post("/logout")
def parent_logout(response: Response):
    response.delete_cookie(PARENT_COOKIE)
    return {"status": "success", "message": "Berhasil keluar"}


@router.get("/children")
def parent_children(student_ids: list = Depends(parent_session)):
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                children = _fetch_children(cur, student_ids)
    except Exception:
        logger.exception("Gagal mengambil daftar anak")
        raise _server_error()
    if not children:  # semua murid dalam sesi sudah dihapus tutor
        raise HTTPException(status_code=401, detail="Silakan masukkan PIN anak Anda")
    return {"status": "success", "data": children}


@router.get("/children/{student_id}/overview")
def parent_overview(student_id: str, student_ids: list = Depends(parent_session)):
    if student_id not in student_ids:
        raise HTTPException(status_code=404, detail="Data tidak ditemukan")

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                children = _fetch_children(cur, [student_id])
                if not children:
                    raise HTTPException(status_code=404, detail="Data tidak ditemukan")
                student = children[0]

                cur.execute(
                    """
                    SELECT u.bank_name, u.bank_account_number AS account_number,
                           u.bank_account_holder AS account_holder
                    FROM students s JOIN users u ON s.tutor_id = u.id
                    WHERE s.id = %s;
                    """,
                    (student_id,),
                )
                bank = dict(cur.fetchone() or {})

                cur.execute(
                    """
                    SELECT a.id, sess.session_date AS date, sess.topic, a.status, a.notes,
                           (a.proof_photo IS NOT NULL) AS has_photo
                    FROM attendances a
                    LEFT JOIN sessions sess ON a.session_id = sess.id
                    WHERE a.student_id = %s
                    ORDER BY sess.session_date DESC NULLS LAST, a.created_at DESC;
                    """,
                    (student_id,),
                )
                attendances = [dict(r) for r in cur.fetchall()]

                cur.execute(
                    """
                    SELECT id, title, score, weight, exam_date
                    FROM grades WHERE student_id = %s
                    ORDER BY exam_date ASC, created_at ASC;
                    """,
                    (student_id,),
                )
                grades = [dict(r) for r in cur.fetchall()]

                cur.execute(
                    """
                    SELECT id, title, file_type, file_url, created_at
                    FROM materials WHERE student_id = %s
                    ORDER BY created_at DESC;
                    """,
                    (student_id,),
                )
                materials = []
                for m in cur.fetchall():
                    url = str(m["file_url"] or "")
                    if url.startswith(INTERNAL_FILE_PREFIX):
                        link = f"/api/parent/materials/{m['id']}/file"   # file di server: lewat endpoint orang tua
                    elif HTTP_URL.match(url):
                        link = url                                       # tautan luar
                    else:
                        link = None
                    materials.append({
                        "id": m["id"], "title": m["title"], "file_type": m["file_type"],
                        "url": link, "created_at": m["created_at"],
                    })

                cur.execute(
                    """
                    SELECT id, amount, billing_month, payment_status, payment_date, parent_claimed_at, proof_photo
                    FROM payments WHERE student_id = %s
                    ORDER BY created_at DESC;
                    """,
                    (student_id,),
                )
                payments = [dict(r) for r in cur.fetchall()]
    except HTTPException:
        raise
    except Exception:
        logger.exception("Gagal membuat ringkasan orang tua")
        raise _server_error()

    for p in payments:
        p["payment_status"] = effective_status(p["payment_status"], p["billing_month"])
        p["claimed_at"] = p.pop("parent_claimed_at")
        p["has_proof"] = bool(p.pop("proof_photo", None))   # nama file tidak dikirim ke browser

    total_weight = sum(float(g["weight"]) for g in grades)
    average = (
        round(sum(float(g["score"]) * float(g["weight"]) for g in grades) / total_weight, 1)
        if total_weight > 0 else None
    )

    return {
        "status": "success",
        "data": {
            "student": student,
            "bank": bank,
            "attendances": attendances,
            "grades": grades,
            "grade_average": average,
            "materials": materials,
            "payments": payments,
        },
    }


def _set_claim(payment_id: str, student_ids: list, claim: bool):
    stamp = "COALESCE(parent_claimed_at, NOW() AT TIME ZONE 'Asia/Jakarta')" if claim else "NULL"
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    UPDATE payments SET parent_claimed_at = {stamp}
                    WHERE id = %s AND student_id = ANY(%s) AND payment_status <> 'PAID'
                    RETURNING id, parent_claimed_at;
                    """,
                    (payment_id, student_ids),
                )
                row = cur.fetchone()
    except Exception:
        logger.exception("Gagal menyimpan konfirmasi transfer")
        raise _server_error()
    if not row:
        raise HTTPException(status_code=404, detail="Tagihan tidak ditemukan atau sudah lunas")
    return {"status": "success", "data": {"id": row["id"], "claimed_at": row["parent_claimed_at"]}}


@router.post("/payments/{payment_id}/claim")
def parent_claim_payment(payment_id: str, student_ids: list = Depends(parent_session)):
    return _set_claim(payment_id, student_ids, True)


@router.delete("/payments/{payment_id}/claim")
def parent_unclaim_payment(payment_id: str, student_ids: list = Depends(parent_session)):
    return _unclaim_and_remove_proof(payment_id, student_ids)


MAX_PROOF_BYTES = 5 * 1024 * 1024  # 5 MB


def _unclaim_and_remove_proof(payment_id: str, student_ids: list):
    """Batalkan 'sudah transfer' dan hapus foto buktinya (hanya untuk tagihan yang belum lunas)."""
    removed_ext = None
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT proof_photo FROM payments
                    WHERE id = %s AND student_id = ANY(%s) AND payment_status <> 'PAID'
                    FOR UPDATE;
                    """,
                    (payment_id, student_ids),
                )
                row = cur.fetchone()
                if not row:
                    raise HTTPException(status_code=404, detail="Tagihan tidak ditemukan atau sudah lunas")
                removed_ext = row["proof_photo"]
                cur.execute(
                    "UPDATE payments SET parent_claimed_at = NULL, proof_photo = NULL WHERE id = %s;",
                    (payment_id,),
                )
    except HTTPException:
        raise
    except Exception:
        logger.exception("Gagal membatalkan konfirmasi transfer")
        raise _server_error()
    if removed_ext:
        storage.delete_proof(payment_id, removed_ext)
    return {"status": "success", "data": {"id": payment_id, "claimed_at": None}}


@router.post("/payments/{payment_id}/proof")
def parent_upload_proof(
    payment_id: str,
    request: Request,
    file: UploadFile = File(...),
    student_ids: list = Depends(parent_session),
):
    """Orang tua melampirkan foto bukti transfer. Sekaligus menandai 'sudah transfer' jika belum."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_PROOF_BYTES + 1024 * 1024:
        raise HTTPException(status_code=413, detail="Ukuran foto maksimal 5 MB")
    data = file.file.read(MAX_PROOF_BYTES + 1)
    if len(data) > MAX_PROOF_BYTES:
        raise HTTPException(status_code=413, detail="Ukuran foto maksimal 5 MB")
    ext = storage.detect_image_type(data)
    if not ext:
        raise HTTPException(status_code=400, detail="Foto harus berformat JPG, PNG, atau WEBP")

    previous_ext = None
    saved = False
    claimed_at = None
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT proof_photo FROM payments
                    WHERE id = %s AND student_id = ANY(%s) AND payment_status <> 'PAID'
                    FOR UPDATE;
                    """,
                    (payment_id, student_ids),
                )
                row = cur.fetchone()
                if not row:
                    raise HTTPException(status_code=404, detail="Tagihan tidak ditemukan atau sudah lunas")
                previous_ext = row["proof_photo"]

                storage.save_proof(payment_id, ext, data)
                saved = True
                cur.execute(
                    """
                    UPDATE payments
                    SET proof_photo = %s,
                        parent_claimed_at = COALESCE(parent_claimed_at, NOW() AT TIME ZONE 'Asia/Jakarta')
                    WHERE id = %s
                    RETURNING parent_claimed_at;
                    """,
                    (ext, payment_id),
                )
                claimed_at = cur.fetchone()["parent_claimed_at"]
    except HTTPException:
        raise
    except Exception:
        if saved and ext != previous_ext:
            storage.delete_proof(payment_id, ext)
        logger.exception("Gagal menyimpan bukti transfer")
        raise _server_error()

    if previous_ext and previous_ext != ext:
        storage.delete_proof(payment_id, previous_ext)   # format lama (misal png -> jpg) dibersihkan
    return {"status": "success", "data": {"id": payment_id, "claimed_at": claimed_at, "has_proof": True}}


@router.get("/payments/{payment_id}/proof")
def parent_payment_proof(payment_id: str, student_ids: list = Depends(parent_session)):
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, proof_photo FROM payments WHERE id = %s AND student_id = ANY(%s);",
                    (payment_id, student_ids),
                )
                row = cur.fetchone()
    except Exception:
        logger.exception("Gagal mengambil bukti transfer")
        raise _server_error()

    if not row or not row["proof_photo"] or not storage.proof_exists(row["id"], row["proof_photo"]):
        raise HTTPException(status_code=404, detail="Bukti tidak ditemukan")

    return FileResponse(
        storage.proof_path(row["id"], row["proof_photo"]),
        media_type=storage.PHOTO_MEDIA_TYPES[row["proof_photo"]],
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-cache"},
    )


@router.get("/materials/{material_id}/file")
def parent_material_file(material_id: str, student_ids: list = Depends(parent_session)):
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, title, file_type, file_url
                    FROM materials WHERE id = %s AND student_id = ANY(%s);
                    """,
                    (material_id, student_ids),
                )
                row = cur.fetchone()
    except Exception:
        logger.exception("Gagal mengambil file materi")
        raise _server_error()

    if (
        not row
        or not str(row["file_url"] or "").startswith(INTERNAL_FILE_PREFIX)
        or not storage.file_exists(row["id"], row["file_type"])
    ):
        raise HTTPException(status_code=404, detail="File tidak ditemukan")

    ext = storage.EXTENSIONS[row["file_type"]]
    return FileResponse(
        storage.file_path(row["id"], row["file_type"]),
        media_type=storage.MEDIA_TYPES[row["file_type"]],
        filename=f"{row['title']}.{ext}",
        content_disposition_type="inline" if row["file_type"] == "PDF" else "attachment",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.get("/attendances/{attendance_id}/photo")
def parent_attendance_photo(attendance_id: str, student_ids: list = Depends(parent_session)):
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, proof_photo FROM attendances WHERE id = %s AND student_id = ANY(%s);",
                    (attendance_id, student_ids),
                )
                row = cur.fetchone()
    except Exception:
        logger.exception("Gagal mengambil foto absensi")
        raise _server_error()

    if not row or not row["proof_photo"] or not storage.photo_exists(row["id"], row["proof_photo"]):
        raise HTTPException(status_code=404, detail="Foto tidak ditemukan")

    return FileResponse(
        storage.photo_path(row["id"], row["proof_photo"]),
        media_type=storage.PHOTO_MEDIA_TYPES[row["proof_photo"]],
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-cache"},
    )
