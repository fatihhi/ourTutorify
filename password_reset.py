"""Logika lupa password (tanpa FastAPI, supaya mudah diuji).

Keamanan:
- Token acak 256-bit, hanya HASH-nya (SHA-256) yang disimpan di database.
- Berlaku 30 menit dan hanya bisa dipakai SEKALI. Permintaan baru membatalkan token lama.
- Permintaan reset selalu dijawab sama, apa pun emailnya, agar email terdaftar tidak bisa ditebak.
- Tautan dibangun dari APP_BASE_URL di .env, bukan dari header Host (mencegah tautan palsu).
"""
import hashlib
import logging
import os
import secrets
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import mailer
from database import get_db_connection

logger = logging.getLogger("ourtutorify")

TOKEN_MINUTES = 30
COOLDOWN_SECONDS = 60


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)  # UTC tanpa zona, cocok dengan kolom TIMESTAMP


def _ensure_table() -> None:
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS password_resets (
                        token_hash VARCHAR(64) PRIMARY KEY,
                        user_id VARCHAR(36) NOT NULL,
                        expires_at TIMESTAMP NOT NULL,
                        used_at TIMESTAMP,
                        created_at TIMESTAMP NOT NULL
                    );
                    """
                )
    except Exception:
        logger.exception("Gagal menyiapkan tabel password_resets")


_ensure_table()


# ---------- pembatas permintaan (di memori; hitungan reset saat server restart) ----------
_hits = defaultdict(list)


def allow(key: str, limit: int, window_seconds: int) -> bool:
    now = time.time()
    recent = [t for t in _hits[key] if now - t < window_seconds]
    _hits[key] = recent
    if len(recent) >= limit:
        return False
    recent.append(now)
    return True


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def base_url() -> str:
    return os.getenv("APP_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


def request_reset(email: str):
    """Buat token untuk akun TUTOR dengan email itu. Kembalikan info untuk dikirim, atau None."""
    email = (email or "").strip().lower()
    if not email:
        return None
    now = _now()
    token = secrets.token_urlsafe(32)
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, name, email FROM users WHERE email = %s AND role = 'TUTOR';", (email,))
            user = cur.fetchone()
            if not user:
                return None
            cur.execute(
                "SELECT 1 FROM password_resets WHERE user_id = %s AND used_at IS NULL AND created_at > %s;",
                (user["id"], now - timedelta(seconds=COOLDOWN_SECONDS)),
            )
            if cur.fetchone():
                return None  # baru saja diminta; abaikan diam-diam agar tidak jadi alat spam
            cur.execute(
                "UPDATE password_resets SET used_at = %s WHERE user_id = %s AND used_at IS NULL;",
                (now, user["id"]),
            )
            cur.execute(
                "INSERT INTO password_resets (token_hash, user_id, expires_at, created_at) VALUES (%s, %s, %s, %s);",
                (_hash(token), user["id"], now + timedelta(minutes=TOKEN_MINUTES), now),
            )
    return {
        "name": user["name"],
        "email": user["email"],
        "link": f"{base_url()}/frontend/reset.html#token={token}",
    }


def send_reset_email(info: dict) -> str:
    body = (
        f"Halo {info['name']},\n\n"
        "Kami menerima permintaan untuk mengatur ulang password akun ourTutorify Anda.\n"
        f"Buka tautan berikut (berlaku {TOKEN_MINUTES} menit, hanya bisa dipakai sekali):\n\n"
        f"{info['link']}\n\n"
        "Jika Anda tidak meminta ini, abaikan email ini. Password Anda tidak berubah.\n\n"
        "ourTutorify"
    )
    return mailer.send_mail(info["email"], "Atur ulang password ourTutorify", body)


def reset_password(token: str, new_password_hash: str) -> bool:
    """Pakai token (sekali pakai) untuk mengganti password. True jika berhasil."""
    now = _now()
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE password_resets SET used_at = %s
                WHERE token_hash = %s AND used_at IS NULL AND expires_at > %s
                RETURNING user_id;
                """,
                (now, _hash(token), now),
            )
            row = cur.fetchone()
            if not row:
                return False
            cur.execute("UPDATE users SET password_hash = %s WHERE id = %s;", (new_password_hash, row["user_id"]))
            cur.execute(
                "UPDATE password_resets SET used_at = %s WHERE user_id = %s AND used_at IS NULL;",
                (now, row["user_id"]),
            )
    return True
