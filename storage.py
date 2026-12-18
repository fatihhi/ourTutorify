"""Penyimpanan file (materi, foto absensi, bukti transfer).

Cara kerja: setiap file ditulis ke folder `uploads/` (cepat, dipakai langsung oleh endpoint) DAN
disalin ke tabel `stored_files` di database. Jika file di disk hilang (misalnya hosting menghapus disk
saat restart/deploy), ia otomatis dipulihkan dari database saat pertama kali diminta.
Dengan begitu file tidak hilang walau website dipindah ke komputer atau hosting lain, selama
database-nya sama. Endpoint, form, dan tabel lain tidak perlu diubah.

Catatan: database menyimpan isi file apa adanya (BYTEA). Untuk file puluhan MB atau ribuan file,
pindahkan ke layanan object storage (S3/R2); cukup ganti isi fungsi _db_put/_db_get/_db_delete di bawah.
"""
import logging
from pathlib import Path

import psycopg2

from database import get_db_connection

logger = logging.getLogger("ourtutorify")

UPLOAD_DIR = Path(__file__).resolve().parent / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

EXTENSIONS = {"PDF": "pdf", "DOCX": "docx"}
MEDIA_TYPES = {
    "PDF": "application/pdf",
    "DOCX": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

PHOTO_DIR = UPLOAD_DIR / "attendance"
PHOTO_DIR.mkdir(exist_ok=True)
PROOF_DIR = UPLOAD_DIR / "payments"
PROOF_DIR.mkdir(exist_ok=True)

PHOTO_MEDIA_TYPES = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}

KIND_MATERIAL, KIND_PHOTO, KIND_PROOF = "material", "attendance", "payment"


# ==========================================
# CADANGAN DI DATABASE
# ==========================================
def _ensure_table() -> None:
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS stored_files (
                        kind VARCHAR(20) NOT NULL,
                        file_id VARCHAR(80) NOT NULL,
                        ext VARCHAR(10) NOT NULL,
                        data BYTEA NOT NULL,
                        created_at TIMESTAMP DEFAULT NOW(),
                        PRIMARY KEY (kind, file_id, ext)
                    );
                    """
                )
    except Exception:
        logger.exception("Gagal menyiapkan tabel stored_files (file hanya tersimpan di disk)")


_ensure_table()


def store_in_db(kind: str, file_id: str, ext: str, data: bytes) -> None:
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO stored_files (kind, file_id, ext, data) VALUES (%s, %s, %s, %s)
                ON CONFLICT (kind, file_id, ext) DO UPDATE SET data = EXCLUDED.data;
                """,
                (kind, file_id, ext, psycopg2.Binary(data)),
            )


def _db_get(kind: str, file_id: str, ext: str):
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM stored_files WHERE kind = %s AND file_id = %s AND ext = %s;",
                    (kind, file_id, ext),
                )
                row = cur.fetchone()
        return bytes(row["data"]) if row else None
    except Exception:
        logger.exception("Gagal membaca file dari database")
        return None


def _db_delete(kind: str, file_id: str, ext: str) -> None:
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM stored_files WHERE kind = %s AND file_id = %s AND ext = %s;",
                    (kind, file_id, ext),
                )
    except Exception:
        logger.exception("Gagal menghapus cadangan file di database")


# ==========================================
# PEMBANTU UMUM
# ==========================================
def _save(path: Path, kind: str, file_id: str, ext: str, data: bytes) -> None:
    path.write_bytes(data)
    try:
        store_in_db(kind, file_id, ext, data)
    except Exception:
        path.unlink(missing_ok=True)  # jangan menyisakan file yang tidak punya cadangan
        raise


def _exists(path: Path, kind: str, file_id: str, ext: str) -> bool:
    """True jika file ada di disk; jika tidak, coba pulihkan dari database."""
    if path.is_file():
        return True
    data = _db_get(kind, file_id, ext)
    if data is None:
        return False
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    return True


def _delete(path: Path, kind: str, file_id: str, ext: str) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass  # file gagal dihapus tidak boleh menggagalkan penghapusan data
    _db_delete(kind, file_id, ext)


# ==========================================
# MATERI (PDF / DOCX)
# ==========================================
def file_path(material_id: str, file_type: str) -> Path:
    # Nama file diturunkan dari id materi (UUID buatan server), bukan dari nama file pengguna
    return UPLOAD_DIR / f"{material_id}.{EXTENSIONS[file_type]}"


def save_file(material_id: str, file_type: str, data: bytes) -> None:
    _save(file_path(material_id, file_type), KIND_MATERIAL, material_id, EXTENSIONS[file_type], data)


def file_exists(material_id: str, file_type: str) -> bool:
    return file_type in EXTENSIONS and _exists(
        file_path(material_id, file_type), KIND_MATERIAL, material_id, EXTENSIONS[file_type]
    )


def delete_file(material_id: str, file_type: str) -> None:
    if file_type not in EXTENSIONS:
        return
    _delete(file_path(material_id, file_type), KIND_MATERIAL, material_id, EXTENSIONS[file_type])


# ==========================================
# FOTO BUKTI ABSENSI
# ==========================================
def photo_path(attendance_id: str, ext: str) -> Path:
    return PHOTO_DIR / f"{attendance_id}.{ext}"


def save_photo(attendance_id: str, ext: str, data: bytes) -> None:
    _save(photo_path(attendance_id, ext), KIND_PHOTO, attendance_id, ext, data)


def photo_exists(attendance_id: str, ext: str) -> bool:
    return ext in PHOTO_MEDIA_TYPES and _exists(photo_path(attendance_id, ext), KIND_PHOTO, attendance_id, ext)


def delete_photo(attendance_id: str, ext: str) -> None:
    if ext not in PHOTO_MEDIA_TYPES:
        return
    _delete(photo_path(attendance_id, ext), KIND_PHOTO, attendance_id, ext)


# ==========================================
# BUKTI TRANSFER (foto yang dilampirkan orang tua pada tagihan)
# ==========================================
def detect_image_type(data: bytes):
    """Kenali JPG/PNG/WEBP dari ISI file (bukan dari nama atau tipe yang diklaim pengunggah)."""
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def proof_path(payment_id: str, ext: str) -> Path:
    return PROOF_DIR / f"{payment_id}.{ext}"


def save_proof(payment_id: str, ext: str, data: bytes) -> None:
    _save(proof_path(payment_id, ext), KIND_PROOF, payment_id, ext, data)


def proof_exists(payment_id: str, ext: str) -> bool:
    return ext in PHOTO_MEDIA_TYPES and _exists(proof_path(payment_id, ext), KIND_PROOF, payment_id, ext)


def delete_proof(payment_id: str, ext: str) -> None:
    if ext not in PHOTO_MEDIA_TYPES:
        return
    _delete(proof_path(payment_id, ext), KIND_PROOF, payment_id, ext)
