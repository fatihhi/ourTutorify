"""Penyimpanan file materi.

Saat ini file disimpan di folder `uploads/` di samping main.py (cukup untuk demo/lokal).
Saat deploy ke hosting yang penyimpanannya sementara, CUKUP ganti isi tiga fungsi di bawah
(save_file, file_path/open, delete_file) agar memakai layanan seperti Supabase Storage.
Endpoint, form, dan tabel `materials` tidak perlu diubah.
"""
from pathlib import Path

UPLOAD_DIR = Path(__file__).resolve().parent / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

EXTENSIONS = {"PDF": "pdf", "DOCX": "docx"}
MEDIA_TYPES = {
    "PDF": "application/pdf",
    "DOCX": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def file_path(material_id: str, file_type: str) -> Path:
    # Nama file diturunkan dari id materi (UUID buatan server), bukan dari nama file pengguna
    return UPLOAD_DIR / f"{material_id}.{EXTENSIONS[file_type]}"


def save_file(material_id: str, file_type: str, data: bytes) -> None:
    file_path(material_id, file_type).write_bytes(data)


def file_exists(material_id: str, file_type: str) -> bool:
    return file_type in EXTENSIONS and file_path(material_id, file_type).is_file()


def delete_file(material_id: str, file_type: str) -> None:
    if file_type not in EXTENSIONS:
        return
    try:
        file_path(material_id, file_type).unlink(missing_ok=True)
    except OSError:
        pass  # file gagal dihapus tidak boleh menggagalkan penghapusan data


# ==========================================
# FOTO BUKTI ABSENSI
# ==========================================
PHOTO_DIR = UPLOAD_DIR / "attendance"
PHOTO_DIR.mkdir(exist_ok=True)

PHOTO_MEDIA_TYPES = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}


def photo_path(attendance_id: str, ext: str) -> Path:
    return PHOTO_DIR / f"{attendance_id}.{ext}"


def save_photo(attendance_id: str, ext: str, data: bytes) -> None:
    photo_path(attendance_id, ext).write_bytes(data)


def photo_exists(attendance_id: str, ext: str) -> bool:
    return ext in PHOTO_MEDIA_TYPES and photo_path(attendance_id, ext).is_file()


def delete_photo(attendance_id: str, ext: str) -> None:
    if ext not in PHOTO_MEDIA_TYPES:
        return
    try:
        photo_path(attendance_id, ext).unlink(missing_ok=True)
    except OSError:
        pass


# ==========================================
# BUKTI TRANSFER (foto yang dilampirkan orang tua pada tagihan)
# ==========================================
PROOF_DIR = UPLOAD_DIR / "payments"
PROOF_DIR.mkdir(exist_ok=True)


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
    proof_path(payment_id, ext).write_bytes(data)


def proof_exists(payment_id: str, ext: str) -> bool:
    return ext in PHOTO_MEDIA_TYPES and proof_path(payment_id, ext).is_file()


def delete_proof(payment_id: str, ext: str) -> None:
    if ext not in PHOTO_MEDIA_TYPES:
        return
    try:
        proof_path(payment_id, ext).unlink(missing_ok=True)
    except OSError:
        pass
