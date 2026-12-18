import io
import logging
import secrets
import uuid
import zipfile
from datetime import datetime
from typing import Literal, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from psycopg2 import errors as pg_errors
from pydantic import BaseModel, Field

from auth import get_current_user, require_tutor
from auth import router as auth_router
from parent import router as parent_router
from reports import router as reports_router
import reminders
from reminders import router as reminders_router
from account import router as account_router
import storage
from database import create_student_record, get_db_connection
from payment_rules import effective_status

logger = logging.getLogger("ourtutorify")

app = FastAPI(title="ourTutorify Backend", version="1.8", lifespan=reminders.lifespan)

app.include_router(auth_router)
app.include_router(parent_router)
app.include_router(reports_router)
app.include_router(reminders_router)
app.include_router(account_router)

app.mount("/frontend", StaticFiles(directory="frontend"), name="frontend")


@app.get("/")
def root():
    return RedirectResponse(url="/frontend/index.html")


@app.get("/orangtua")
def parent_page():
    return RedirectResponse(url="/frontend/parent.html")


# ==========================================
# HELPER
# ==========================================
PIN_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # tanpa O, I, 0, 1 agar tidak membingungkan


def generate_pin() -> str:
    return "".join(secrets.choice(PIN_ALPHABET) for _ in range(6))


MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB
INTERNAL_FILE_PREFIX = "/api/materials/"  # file_url milik file yang diunggah ke website ini


def detect_file_type(data: bytes) -> Optional[str]:
    """Kenali PDF/DOCX dari ISI file, bukan dari nama atau ekstensinya."""
    if data.startswith(b"%PDF-"):
        return "PDF"
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = set(z.namelist())
            if "[Content_Types].xml" in names and "word/document.xml" in names:
                return "DOCX"
        except zipfile.BadZipFile:
            return None
    return None


def detect_image_type(data: bytes) -> Optional[str]:
    """Kenali JPG/PNG/WEBP dari ISI file. Mengembalikan ekstensi, atau None."""
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def remove_uploaded_files(rows) -> None:
    for r in rows:
        if str(r["file_url"] or "").startswith(INTERNAL_FILE_PREFIX):
            storage.delete_file(r["id"], r["file_type"])


def server_error() -> HTTPException:
    return HTTPException(status_code=500, detail="Terjadi kesalahan pada server")


def get_optional_user(request: Request) -> Optional[dict]:
    """Seperti get_current_user, tetapi mengembalikan None jika belum login."""
    try:
        return get_current_user(request)
    except HTTPException:
        return None


def run_list_query(sql: str, params: list) -> dict:
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, tuple(params))
                rows = [dict(r) for r in cur.fetchall()]
        return {"status": "success", "data": rows}
    except Exception:
        logger.exception("Query gagal")
        raise server_error()


MONTHS_ID = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
]


def month_label(value: str) -> str:
    """'2026-10' -> 'Oktober 2026' (format yang sama dengan data tagihan yang sudah ada)."""
    year, month = value.split("-")
    return f"{MONTHS_ID[int(month) - 1]} {year}"


def ensure_schema() -> None:
    """Tambahkan kolom rekening ke tabel users bila belum ada. Aman dijalankan berulang."""
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    ALTER TABLE users
                        ADD COLUMN IF NOT EXISTS bank_name VARCHAR(50),
                        ADD COLUMN IF NOT EXISTS bank_account_number VARCHAR(30),
                        ADD COLUMN IF NOT EXISTS bank_account_holder VARCHAR(100);
                    """
                )
                cur.execute("ALTER TABLE attendances ADD COLUMN IF NOT EXISTS proof_photo VARCHAR(10);")
    except Exception:
        logger.exception("Gagal menyiapkan kolom tambahan pada database")


ensure_schema()


# ==========================================
# PYDANTIC MODELS
# ==========================================
class StudentCreate(BaseModel):
    subject_id: str = Field(min_length=1, max_length=36)
    full_name: str = Field(min_length=2, max_length=100)
    grade_level: str = Field(min_length=1, max_length=30)


class StudentUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    grade_level: Optional[str] = Field(default=None, min_length=1, max_length=30)
    subject_id: Optional[str] = Field(default=None, min_length=1, max_length=36)


class AttendanceCreate(BaseModel):
    student_id: str = Field(min_length=1, max_length=36)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")  # Format: 'YYYY-MM-DD'
    topic: str = Field(min_length=1, max_length=150)
    status: Literal["PRESENT", "ABSENT", "EXCUSED"] = "PRESENT"
    notes: Optional[str] = Field(default="-", max_length=500)
    session_id: Optional[str] = Field(default=None, max_length=36)


class AttendanceUpdate(BaseModel):
    date: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    topic: Optional[str] = Field(default=None, min_length=1, max_length=150)
    status: Optional[Literal["PRESENT", "ABSENT", "EXCUSED"]] = None
    notes: Optional[str] = Field(default=None, max_length=500)


class GradeCreate(BaseModel):
    student_id: str = Field(min_length=1, max_length=36)
    title: str = Field(min_length=1, max_length=100)
    score: float = Field(ge=0, le=100)
    weight: int = Field(default=1, ge=1, le=100)
    exam_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")  # Format: 'YYYY-MM-DD'


class GradeUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=100)
    score: Optional[float] = Field(default=None, ge=0, le=100)
    weight: Optional[int] = Field(default=None, ge=1, le=100)
    exam_date: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


URL_PATTERN = r"^https?://[^\s]+$"  # hanya http/https, mencegah javascript: dan sejenisnya


class MaterialCreate(BaseModel):
    student_id: str = Field(min_length=1, max_length=36)
    title: str = Field(min_length=1, max_length=150)
    file_type: Literal["PDF", "LINK", "DOCX"] = "LINK"
    file_url: str = Field(pattern=URL_PATTERN, max_length=2000)


class MaterialUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=150)
    file_type: Optional[Literal["PDF", "LINK", "DOCX"]] = None
    file_url: Optional[str] = Field(default=None, pattern=URL_PATTERN, max_length=2000)


MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"  # dari <input type="month">, contoh 2026-10


class PaymentCreate(BaseModel):
    student_id: str = Field(min_length=1, max_length=36)
    billing_month: str = Field(pattern=MONTH_PATTERN)
    amount: float = Field(gt=0, le=99999999)


class PaymentUpdate(BaseModel):
    billing_month: Optional[str] = Field(default=None, pattern=MONTH_PATTERN)
    amount: Optional[float] = Field(default=None, gt=0, le=99999999)


class PaymentStatusUpdate(BaseModel):
    status: Literal["PENDING", "PAID"]
    payment_date: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class BankAccountUpdate(BaseModel):
    bank_name: str = Field(min_length=2, max_length=50)
    account_number: str = Field(pattern=r"^[0-9][0-9 \-]{3,28}[0-9]$")  # 5-30 karakter: angka, spasi, strip
    account_holder: str = Field(min_length=2, max_length=100)


# ==========================================
# API ENDPOINTS: STUDENTS (khusus tutor, hanya murid miliknya)
# ==========================================
@app.get("/api/students")
def api_get_students(user: dict = Depends(require_tutor)):
    query = """
        SELECT
            s.*,
            subj.subject_name
        FROM students s
        LEFT JOIN subjects subj ON s.subject_id = subj.id
        WHERE s.tutor_id = %s
        ORDER BY s.id ASC;
    """
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query, (user["id"],))
                rows = [dict(r) for r in cur.fetchall()]
        return rows
    except Exception:
        logger.exception("Gagal mengambil murid")
        raise server_error()


@app.post("/api/students")
def api_create_student(student: StudentCreate, user: dict = Depends(require_tutor)):
    # ID dan PIN dibuat oleh server; tutor_id diambil dari akun yang login
    for _ in range(5):
        try:
            created = create_student_record(
                student_id=str(uuid.uuid4()),
                tutor_id=user["id"],
                subject_id=student.subject_id,
                full_name=student.full_name.strip(),
                grade_level=student.grade_level.strip(),
                student_code=generate_pin(),
            )
            return {"status": "success", "message": "Murid berhasil ditambahkan", "data": created}
        except pg_errors.UniqueViolation:
            continue  # PIN kebetulan sudah dipakai, coba PIN lain
        except pg_errors.ForeignKeyViolation:
            raise HTTPException(status_code=400, detail="Program/mata pelajaran tidak ditemukan")
        except Exception:
            logger.exception("Gagal menambah murid")
            raise server_error()
    raise HTTPException(status_code=500, detail="Gagal membuat kode akses unik, coba lagi")


@app.put("/api/students/{student_id}")
def api_update_student(student_id: str, body: StudentUpdate, user: dict = Depends(require_tutor)):
    if all(v is None for v in body.model_dump().values()):
        raise HTTPException(status_code=400, detail="Tidak ada data yang diubah")

    query = """
        UPDATE students
        SET full_name = COALESCE(%s, full_name),
            grade_level = COALESCE(%s, grade_level),
            subject_id = COALESCE(%s, subject_id)
        WHERE id = %s AND tutor_id = %s
        RETURNING *;
    """
    full_name = body.full_name.strip() if body.full_name else None
    grade_level = body.grade_level.strip() if body.grade_level else None
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query, (full_name, grade_level, body.subject_id, student_id, user["id"]))
                updated = cur.fetchone()
    except pg_errors.ForeignKeyViolation:
        raise HTTPException(status_code=400, detail="Program/mata pelajaran tidak ditemukan")
    except Exception:
        logger.exception("Gagal mengubah murid")
        raise server_error()

    if not updated:
        raise HTTPException(status_code=404, detail="Murid tidak ditemukan")
    return {"status": "success", "message": "Data murid diperbarui", "data": dict(updated)}


@app.delete("/api/students/{student_id}")
def api_delete_student(student_id: str, user: dict = Depends(require_tutor)):
    # Catatan: menghapus murid ikut menghapus nilai, materi, absensi, dan tagihannya (ON DELETE CASCADE)
    query = "DELETE FROM students WHERE id = %s AND tutor_id = %s RETURNING id;"
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT m.id, m.file_type, m.file_url
                    FROM materials m
                    JOIN students s ON m.student_id = s.id
                    WHERE s.id = %s AND s.tutor_id = %s;
                    """,
                    (student_id, user["id"]),
                )
                student_materials = cur.fetchall()
                cur.execute(
                    """
                    SELECT a.id, a.proof_photo
                    FROM attendances a
                    JOIN students s ON a.student_id = s.id
                    WHERE s.id = %s AND s.tutor_id = %s AND a.proof_photo IS NOT NULL;
                    """,
                    (student_id, user["id"]),
                )
                student_photos = cur.fetchall()
                cur.execute(
                    """
                    SELECT p.id, p.proof_photo
                    FROM payments p
                    JOIN students s ON p.student_id = s.id
                    WHERE s.id = %s AND s.tutor_id = %s AND p.proof_photo IS NOT NULL;
                    """,
                    (student_id, user["id"]),
                )
                student_proofs = cur.fetchall()
                cur.execute(query, (student_id, user["id"]))
                deleted = cur.fetchone()
    except Exception:
        logger.exception("Gagal menghapus murid")
        raise server_error()

    if not deleted:
        raise HTTPException(status_code=404, detail="Murid tidak ditemukan")
    remove_uploaded_files(student_materials)
    for p in student_photos:
        storage.delete_photo(p["id"], p["proof_photo"])
    for p in student_proofs:
        storage.delete_proof(p["id"], p["proof_photo"])
    return {"status": "success", "message": "Murid berhasil dihapus", "data": dict(deleted)}


# ==========================================
# API ENDPOINTS: ATTENDANCES & REPORTS (khusus tutor)
# ==========================================
@app.post("/api/attendances")
def api_create_attendance(attendance: AttendanceCreate, user: dict = Depends(require_tutor)):
    try:
        parsed_dt = datetime.strptime(attendance.date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="Tanggal tidak valid, gunakan format YYYY-MM-DD")

    att_id = str(uuid.uuid4())
    sess_id = attendance.session_id or str(uuid.uuid4())

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM students WHERE id = %s AND tutor_id = %s;",
                    (attendance.student_id, user["id"]),
                )
                if not cur.fetchone():
                    raise HTTPException(status_code=404, detail="Murid tidak ditemukan")

                if attendance.session_id:
                    cur.execute(
                        "SELECT 1 FROM sessions WHERE id = %s AND student_id = %s;",
                        (attendance.session_id, attendance.student_id),
                    )
                    if not cur.fetchone():
                        raise HTTPException(status_code=404, detail="Sesi tidak ditemukan")
                else:
                    cur.execute(
                        """
                        INSERT INTO sessions (id, student_id, session_date, topic, status)
                        VALUES (%s, %s, %s, %s, 'COMPLETED');
                        """,
                        (sess_id, attendance.student_id, parsed_dt, attendance.topic),
                    )

                cur.execute(
                    """
                    INSERT INTO attendances (id, session_id, student_id, status, notes)
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING *;
                    """,
                    (att_id, sess_id, attendance.student_id, attendance.status, attendance.notes),
                )
                created = dict(cur.fetchone())
    except HTTPException:
        raise
    except Exception:
        logger.exception("Gagal mencatat absensi")
        raise server_error()

    return {"status": "success", "message": "Absensi berhasil dicatat", "data": created}


@app.put("/api/attendances/{attendance_id}")
def api_update_attendance(attendance_id: str, body: AttendanceUpdate, user: dict = Depends(require_tutor)):
    if all(v is None for v in body.model_dump().values()):
        raise HTTPException(status_code=400, detail="Tidak ada data yang diubah")

    parsed_dt = None
    if body.date:
        try:
            parsed_dt = datetime.strptime(body.date, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail="Tanggal tidak valid, gunakan format YYYY-MM-DD")
    topic = body.topic.strip() if body.topic else None

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                # Pastikan absensi ini milik murid dari tutor yang login
                cur.execute(
                    """
                    SELECT a.session_id
                    FROM attendances a
                    JOIN students s ON a.student_id = s.id
                    WHERE a.id = %s AND s.tutor_id = %s;
                    """,
                    (attendance_id, user["id"]),
                )
                found = cur.fetchone()
                if not found:
                    raise HTTPException(status_code=404, detail="Absensi tidak ditemukan")

                cur.execute(
                    """
                    UPDATE attendances
                    SET status = COALESCE(%s, status),
                        notes = COALESCE(%s, notes)
                    WHERE id = %s
                    RETURNING *;
                    """,
                    (body.status, body.notes, attendance_id),
                )
                updated = dict(cur.fetchone())

                if found["session_id"] and (topic is not None or parsed_dt is not None):
                    cur.execute(
                        """
                        UPDATE sessions
                        SET topic = COALESCE(%s, topic),
                            session_date = COALESCE(%s, session_date)
                        WHERE id = %s;
                        """,
                        (topic, parsed_dt, found["session_id"]),
                    )
    except HTTPException:
        raise
    except Exception:
        logger.exception("Gagal mengubah absensi")
        raise server_error()

    return {"status": "success", "message": "Absensi diperbarui", "data": updated}


@app.delete("/api/attendances/{attendance_id}")
def api_delete_attendance(attendance_id: str, user: dict = Depends(require_tutor)):
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT a.session_id
                    FROM attendances a
                    JOIN students s ON a.student_id = s.id
                    WHERE a.id = %s AND s.tutor_id = %s;
                    """,
                    (attendance_id, user["id"]),
                )
                found = cur.fetchone()
                if not found:
                    raise HTTPException(status_code=404, detail="Absensi tidak ditemukan")

                cur.execute("DELETE FROM attendances WHERE id = %s RETURNING proof_photo;", (attendance_id,))
                removed = cur.fetchone()

                # Sesi "COMPLETED" yang tidak punya absensi lagi ikut dibersihkan
                if found["session_id"]:
                    cur.execute(
                        """
                        DELETE FROM sessions
                        WHERE id = %s
                          AND status = 'COMPLETED'
                          AND NOT EXISTS (SELECT 1 FROM attendances WHERE session_id = %s);
                        """,
                        (found["session_id"], found["session_id"]),
                    )
    except HTTPException:
        raise
    except Exception:
        logger.exception("Gagal menghapus absensi")
        raise server_error()

    if removed and removed["proof_photo"]:
        storage.delete_photo(attendance_id, removed["proof_photo"])
    return {"status": "success", "message": "Absensi dihapus", "data": {"id": attendance_id}}


@app.post("/api/attendances/{attendance_id}/photo")
def api_upload_attendance_photo(
    attendance_id: str,
    request: Request,
    file: UploadFile = File(...),
    user: dict = Depends(require_tutor),
):
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_UPLOAD_BYTES + 1024 * 1024:
        raise HTTPException(status_code=413, detail="Ukuran foto maksimal 5 MB")

    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Ukuran foto maksimal 5 MB")
    ext = detect_image_type(data)
    if not ext:
        raise HTTPException(status_code=400, detail="Foto harus berformat JPG, PNG, atau WEBP")

    previous_ext = None
    saved = False
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT a.proof_photo
                    FROM attendances a
                    JOIN students s ON a.student_id = s.id
                    WHERE a.id = %s AND s.tutor_id = %s;
                    """,
                    (attendance_id, user["id"]),
                )
                row = cur.fetchone()
                if not row:
                    raise HTTPException(status_code=404, detail="Absensi tidak ditemukan")
                previous_ext = row["proof_photo"]

                storage.save_photo(attendance_id, ext, data)
                saved = True
                cur.execute("UPDATE attendances SET proof_photo = %s WHERE id = %s;", (ext, attendance_id))
    except HTTPException:
        raise
    except Exception:
        if saved and ext != previous_ext:
            storage.delete_photo(attendance_id, ext)
        logger.exception("Gagal menyimpan foto absensi")
        raise server_error()

    # Foto lama dengan format berbeda (misal png -> jpg) dibersihkan
    if previous_ext and previous_ext != ext:
        storage.delete_photo(attendance_id, previous_ext)
    return {"status": "success", "message": "Foto bukti disimpan", "data": {"id": attendance_id, "proof_photo": ext}}


@app.get("/api/attendances/{attendance_id}/photo")
def api_get_attendance_photo(
    attendance_id: str,
    user: dict = Depends(require_tutor),
):
    # Hanya tutor pemilik. Orang tua memakai /api/parent/attendances/{id}/photo
    sql = """
        SELECT a.id, a.proof_photo
        FROM attendances a
        JOIN students s ON a.student_id = s.id
        WHERE a.id = %s
    """
    params: list = [attendance_id]
    sql += " AND s.tutor_id = %s"
    params.append(user["id"])

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, tuple(params))
                row = cur.fetchone()
    except Exception:
        logger.exception("Gagal mengambil foto absensi")
        raise server_error()

    if not row or not row["proof_photo"] or not storage.photo_exists(row["id"], row["proof_photo"]):
        raise HTTPException(status_code=404, detail="Foto tidak ditemukan")

    return FileResponse(
        storage.photo_path(row["id"], row["proof_photo"]),
        media_type=storage.PHOTO_MEDIA_TYPES[row["proof_photo"]],
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-cache"},
    )


@app.delete("/api/attendances/{attendance_id}/photo")
def api_delete_attendance_photo(attendance_id: str, user: dict = Depends(require_tutor)):
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT a.proof_photo
                    FROM attendances a
                    JOIN students s ON a.student_id = s.id
                    WHERE a.id = %s AND s.tutor_id = %s;
                    """,
                    (attendance_id, user["id"]),
                )
                row = cur.fetchone()
                if not row:
                    raise HTTPException(status_code=404, detail="Absensi tidak ditemukan")
                cur.execute("UPDATE attendances SET proof_photo = NULL WHERE id = %s;", (attendance_id,))
    except HTTPException:
        raise
    except Exception:
        logger.exception("Gagal menghapus foto absensi")
        raise server_error()

    if row["proof_photo"]:
        storage.delete_photo(attendance_id, row["proof_photo"])
    return {"status": "success", "message": "Foto dihapus", "data": {"id": attendance_id}}


@app.get("/api/attendances/{student_id}")
def api_get_student_attendances(student_id: str, user: dict = Depends(require_tutor)):
    query = """
        SELECT
            a.id,
            a.session_id,
            a.student_id,
            a.status,
            a.notes,
            a.created_at,
            sess.session_date,
            sess.topic
        FROM attendances a
        JOIN students s ON a.student_id = s.id
        LEFT JOIN sessions sess ON a.session_id = sess.id
        WHERE a.student_id = %s AND s.tutor_id = %s
        ORDER BY sess.session_date DESC NULLS LAST, a.created_at DESC;
    """
    return run_list_query(query, [student_id, user["id"]])


@app.get("/api/reports/summary")
def api_get_attendance_summary(user: dict = Depends(require_tutor)):
    query = """
        SELECT
            a.id,
            s.id AS student_id,
            sess.session_date AS date,
            sess.topic,
            a.status,
            a.notes,
            a.proof_photo,
            s.full_name,
            s.grade_level
        FROM attendances a
        JOIN students s ON a.student_id = s.id
        LEFT JOIN sessions sess ON a.session_id = sess.id
        WHERE s.tutor_id = %s
        ORDER BY sess.session_date DESC NULLS LAST, a.created_at DESC;
    """
    return run_list_query(query, [user["id"]])


# ==========================================
# API ENDPOINTS: GRADES, MATERIALS & PAYMENTS
# Tutor yang login: hanya melihat data muridnya.
# Tanpa login: hanya boleh jika membawa PIN murid (SEMENTARA, sampai alur orang tua dibangun).
# ==========================================
def scope_clause(user: dict, student_id: Optional[str], params: list) -> str:
    """Batasi data ke murid milik tutor yang login. Orang tua memakai /api/parent/* (parent.py)."""
    clause = " AND s.tutor_id = %s"
    params.append(user["id"])
    if student_id:
        clause += " AND s.id = %s"
        params.append(student_id)
    return clause


@app.get("/api/grades")
def api_get_grades(
    student_id: Optional[str] = Query(default=None),
    user: dict = Depends(require_tutor),
):
    params: list = []
    sql = """
        SELECT
            g.id,
            g.student_id,
            s.full_name,
            s.student_code,
            g.title,
            g.score,
            g.weight,
            g.exam_date
        FROM grades g
        JOIN students s ON g.student_id = s.id
        WHERE 1=1
    """
    sql += scope_clause(user, student_id, params)
    sql += " ORDER BY g.exam_date ASC, g.created_at ASC;"
    return run_list_query(sql, params)


def parse_date_or_400(value: str):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="Tanggal tidak valid, gunakan format YYYY-MM-DD")


@app.post("/api/grades")
def api_create_grade(body: GradeCreate, user: dict = Depends(require_tutor)):
    exam_date = parse_date_or_400(body.exam_date)
    grade_id = str(uuid.uuid4())
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM students WHERE id = %s AND tutor_id = %s;",
                    (body.student_id, user["id"]),
                )
                if not cur.fetchone():
                    raise HTTPException(status_code=404, detail="Murid tidak ditemukan")
                cur.execute(
                    """
                    INSERT INTO grades (id, student_id, title, score, weight, exam_date)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING *;
                    """,
                    (grade_id, body.student_id, body.title.strip(), round(body.score, 2), body.weight, exam_date),
                )
                created = dict(cur.fetchone())
    except HTTPException:
        raise
    except Exception:
        logger.exception("Gagal menambah nilai")
        raise server_error()
    return {"status": "success", "message": "Nilai berhasil dicatat", "data": created}


@app.put("/api/grades/{grade_id}")
def api_update_grade(grade_id: str, body: GradeUpdate, user: dict = Depends(require_tutor)):
    if all(v is None for v in body.model_dump().values()):
        raise HTTPException(status_code=400, detail="Tidak ada data yang diubah")

    exam_date = parse_date_or_400(body.exam_date) if body.exam_date else None
    title = body.title.strip() if body.title else None
    score = round(body.score, 2) if body.score is not None else None
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE grades
                    SET title = COALESCE(%s, title),
                        score = COALESCE(%s, score),
                        weight = COALESCE(%s, weight),
                        exam_date = COALESCE(%s, exam_date)
                    WHERE id = %s
                      AND student_id IN (SELECT id FROM students WHERE tutor_id = %s)
                    RETURNING *;
                    """,
                    (title, score, body.weight, exam_date, grade_id, user["id"]),
                )
                updated = cur.fetchone()
    except Exception:
        logger.exception("Gagal mengubah nilai")
        raise server_error()

    if not updated:
        raise HTTPException(status_code=404, detail="Nilai tidak ditemukan")
    return {"status": "success", "message": "Nilai diperbarui", "data": dict(updated)}


@app.delete("/api/grades/{grade_id}")
def api_delete_grade(grade_id: str, user: dict = Depends(require_tutor)):
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    DELETE FROM grades
                    WHERE id = %s
                      AND student_id IN (SELECT id FROM students WHERE tutor_id = %s)
                    RETURNING id;
                    """,
                    (grade_id, user["id"]),
                )
                deleted = cur.fetchone()
    except Exception:
        logger.exception("Gagal menghapus nilai")
        raise server_error()

    if not deleted:
        raise HTTPException(status_code=404, detail="Nilai tidak ditemukan")
    return {"status": "success", "message": "Nilai dihapus", "data": dict(deleted)}


@app.get("/api/materials")
def api_get_materials(
    student_id: Optional[str] = Query(default=None),
    user: dict = Depends(require_tutor),
):
    params: list = []
    sql = """
        SELECT
            m.id,
            m.student_id,
            s.full_name,
            s.student_code,
            m.title,
            m.file_type,
            m.file_url,
            m.created_at
        FROM materials m
        JOIN students s ON m.student_id = s.id
        WHERE 1=1
    """
    sql += scope_clause(user, student_id, params)
    sql += " ORDER BY m.created_at DESC;"
    return run_list_query(sql, params)


@app.post("/api/materials/upload")
def api_upload_material(
    request: Request,
    student_id: str = Form(..., min_length=1, max_length=36),
    title: str = Form(..., min_length=1, max_length=150),
    file: UploadFile = File(...),
    user: dict = Depends(require_tutor),
):
    # Tolak lebih awal kalau ukuran yang diumumkan browser sudah kebesaran
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_UPLOAD_BYTES + 1024 * 1024:
        raise HTTPException(status_code=413, detail="Ukuran file maksimal 5 MB")

    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Ukuran file maksimal 5 MB")
    if not data:
        raise HTTPException(status_code=400, detail="File kosong")

    file_type = detect_file_type(data)
    if not file_type:
        raise HTTPException(status_code=400, detail="Hanya file PDF atau DOCX yang diterima")

    clean_title = title.strip()
    if not clean_title:
        raise HTTPException(status_code=400, detail="Judul wajib diisi")

    material_id = str(uuid.uuid4())
    file_url = f"{INTERNAL_FILE_PREFIX}{material_id}/file"
    saved = False
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM students WHERE id = %s AND tutor_id = %s;",
                    (student_id, user["id"]),
                )
                if not cur.fetchone():
                    raise HTTPException(status_code=404, detail="Murid tidak ditemukan")

                storage.save_file(material_id, file_type, data)
                saved = True
                cur.execute(
                    """
                    INSERT INTO materials (id, student_id, title, file_type, file_url)
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING *;
                    """,
                    (material_id, student_id, clean_title, file_type, file_url),
                )
                created = dict(cur.fetchone())
    except HTTPException:
        if saved:
            storage.delete_file(material_id, file_type)
        raise
    except Exception:
        if saved:
            storage.delete_file(material_id, file_type)
        logger.exception("Gagal mengunggah materi")
        raise server_error()
    return {"status": "success", "message": "File berhasil diunggah", "data": created}


@app.get("/api/materials/{material_id}/file")
def api_get_material_file(
    material_id: str,
    user: dict = Depends(require_tutor),
):
    # Hanya tutor pemilik. Orang tua memakai /api/parent/materials/{id}/file
    sql = """
        SELECT m.id, m.title, m.file_type, m.file_url
        FROM materials m
        JOIN students s ON m.student_id = s.id
        WHERE m.id = %s
    """
    params: list = [material_id]
    sql += " AND s.tutor_id = %s"
    params.append(user["id"])

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, tuple(params))
                row = cur.fetchone()
    except Exception:
        logger.exception("Gagal mengambil file materi")
        raise server_error()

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


@app.post("/api/materials")
def api_create_material(body: MaterialCreate, user: dict = Depends(require_tutor)):
    material_id = str(uuid.uuid4())
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM students WHERE id = %s AND tutor_id = %s;",
                    (body.student_id, user["id"]),
                )
                if not cur.fetchone():
                    raise HTTPException(status_code=404, detail="Murid tidak ditemukan")
                cur.execute(
                    """
                    INSERT INTO materials (id, student_id, title, file_type, file_url)
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING *;
                    """,
                    (material_id, body.student_id, body.title.strip(), body.file_type, body.file_url.strip()),
                )
                created = dict(cur.fetchone())
    except HTTPException:
        raise
    except Exception:
        logger.exception("Gagal menambah materi")
        raise server_error()
    return {"status": "success", "message": "Materi berhasil ditambahkan", "data": created}


@app.put("/api/materials/{material_id}")
def api_update_material(material_id: str, body: MaterialUpdate, user: dict = Depends(require_tutor)):
    if all(v is None for v in body.model_dump().values()):
        raise HTTPException(status_code=400, detail="Tidak ada data yang diubah")

    title = body.title.strip() if body.title else None
    file_url = body.file_url.strip() if body.file_url else None
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                if body.file_type is not None or body.file_url is not None:
                    cur.execute(
                        """
                        SELECT m.file_url
                        FROM materials m
                        JOIN students s ON m.student_id = s.id
                        WHERE m.id = %s AND s.tutor_id = %s;
                        """,
                        (material_id, user["id"]),
                    )
                    current = cur.fetchone()
                    if current and str(current["file_url"] or "").startswith(INTERNAL_FILE_PREFIX):
                        raise HTTPException(
                            status_code=400,
                            detail="File yang diunggah tidak bisa diganti. Hapus lalu unggah ulang.",
                        )
                cur.execute(
                    """
                    UPDATE materials
                    SET title = COALESCE(%s, title),
                        file_type = COALESCE(%s, file_type),
                        file_url = COALESCE(%s, file_url)
                    WHERE id = %s
                      AND student_id IN (SELECT id FROM students WHERE tutor_id = %s)
                    RETURNING *;
                    """,
                    (title, body.file_type, file_url, material_id, user["id"]),
                )
                updated = cur.fetchone()
    except HTTPException:
        raise
    except Exception:
        logger.exception("Gagal mengubah materi")
        raise server_error()

    if not updated:
        raise HTTPException(status_code=404, detail="Materi tidak ditemukan")
    return {"status": "success", "message": "Materi diperbarui", "data": dict(updated)}


@app.delete("/api/materials/{material_id}")
def api_delete_material(material_id: str, user: dict = Depends(require_tutor)):
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    DELETE FROM materials
                    WHERE id = %s
                      AND student_id IN (SELECT id FROM students WHERE tutor_id = %s)
                    RETURNING id, file_type, file_url;
                    """,
                    (material_id, user["id"]),
                )
                deleted = cur.fetchone()
    except Exception:
        logger.exception("Gagal menghapus materi")
        raise server_error()

    if not deleted:
        raise HTTPException(status_code=404, detail="Materi tidak ditemukan")
    remove_uploaded_files([deleted])
    return {"status": "success", "message": "Materi dihapus", "data": {"id": deleted["id"]}}


@app.get("/api/payments")
def api_get_payments(
    student_id: Optional[str] = Query(default=None),
    user: dict = Depends(require_tutor),
):
    params: list = []
    sql = """
        SELECT
            p.id,
            p.student_id,
            s.full_name,
            s.student_code,
            p.amount,
            p.billing_month,
            p.payment_status,
            p.payment_date,
            p.parent_claimed_at,
            p.proof_photo
        FROM payments p
        JOIN students s ON p.student_id = s.id
        WHERE 1=1
    """
    sql += scope_clause(user, student_id, params)
    sql += " ORDER BY p.created_at DESC;"
    result = run_list_query(sql, params)
    for p in result["data"]:  # PENDING yang lewat jatuh tempo tampil sebagai OVERDUE (lihat payment_rules.py)
        p["payment_status"] = effective_status(p["payment_status"], p["billing_month"])
    return result


# ==========================================
# API ENDPOINTS: TAGIHAN & REKENING TUTOR
# ==========================================
@app.post("/api/payments")
def api_create_payment(body: PaymentCreate, user: dict = Depends(require_tutor)):
    label = month_label(body.billing_month)
    payment_id = str(uuid.uuid4())
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM students WHERE id = %s AND tutor_id = %s;",
                    (body.student_id, user["id"]),
                )
                if not cur.fetchone():
                    raise HTTPException(status_code=404, detail="Murid tidak ditemukan")
                cur.execute(
                    "SELECT 1 FROM payments WHERE student_id = %s AND billing_month = %s;",
                    (body.student_id, label),
                )
                if cur.fetchone():
                    raise HTTPException(status_code=409, detail=f"Tagihan {label} untuk murid ini sudah ada")
                cur.execute(
                    """
                    INSERT INTO payments (id, student_id, amount, billing_month)
                    VALUES (%s, %s, %s, %s)
                    RETURNING *;
                    """,
                    (payment_id, body.student_id, round(body.amount, 2), label),
                )
                created = dict(cur.fetchone())
    except HTTPException:
        raise
    except Exception:
        logger.exception("Gagal menambah tagihan")
        raise server_error()
    return {"status": "success", "message": "Tagihan berhasil ditambahkan", "data": created}


@app.put("/api/payments/{payment_id}")
def api_update_payment(payment_id: str, body: PaymentUpdate, user: dict = Depends(require_tutor)):
    if body.billing_month is None and body.amount is None:
        raise HTTPException(status_code=400, detail="Tidak ada data yang diubah")

    label = month_label(body.billing_month) if body.billing_month else None
    amount = round(body.amount, 2) if body.amount is not None else None
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, student_id FROM payments
                    WHERE id = %s AND student_id IN (SELECT id FROM students WHERE tutor_id = %s);
                    """,
                    (payment_id, user["id"]),
                )
                current = cur.fetchone()
                if not current:
                    raise HTTPException(status_code=404, detail="Tagihan tidak ditemukan")
                if label:
                    cur.execute(
                        "SELECT 1 FROM payments WHERE student_id = %s AND billing_month = %s AND id <> %s;",
                        (current["student_id"], label, payment_id),
                    )
                    if cur.fetchone():
                        raise HTTPException(status_code=409, detail=f"Tagihan {label} untuk murid ini sudah ada")
                cur.execute(
                    """
                    UPDATE payments
                    SET amount = COALESCE(%s, amount),
                        billing_month = COALESCE(%s, billing_month)
                    WHERE id = %s
                    RETURNING *;
                    """,
                    (amount, label, payment_id),
                )
                updated = dict(cur.fetchone())
    except HTTPException:
        raise
    except Exception:
        logger.exception("Gagal mengubah tagihan")
        raise server_error()
    return {"status": "success", "message": "Tagihan diperbarui", "data": updated}


@app.put("/api/payments/{payment_id}/status")
def api_set_payment_status(payment_id: str, body: PaymentStatusUpdate, user: dict = Depends(require_tutor)):
    # Tandai lunas (PAID) atau batalkan lunas (kembali PENDING)
    if body.status == "PAID":
        if body.payment_date:
            try:
                paid_on = datetime.strptime(body.payment_date, "%Y-%m-%d").date()
            except ValueError:
                raise HTTPException(status_code=400, detail="Tanggal tidak valid, gunakan format YYYY-MM-DD")
        else:
            paid_on = datetime.now().date()
    else:
        paid_on = None

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE payments
                    SET payment_status = %s, payment_date = %s, parent_claimed_at = NULL
                    WHERE id = %s
                      AND student_id IN (SELECT id FROM students WHERE tutor_id = %s)
                    RETURNING *;
                    """,
                    (body.status, paid_on, payment_id, user["id"]),
                )
                updated = cur.fetchone()
    except Exception:
        logger.exception("Gagal mengubah status tagihan")
        raise server_error()

    if not updated:
        raise HTTPException(status_code=404, detail="Tagihan tidak ditemukan")
    message = "Tagihan ditandai lunas" if body.status == "PAID" else "Status lunas dibatalkan"
    return {"status": "success", "message": message, "data": dict(updated)}


@app.get("/api/payments/{payment_id}/proof")
def api_get_payment_proof(payment_id: str, user: dict = Depends(require_tutor)):
    # Foto bukti transfer yang dilampirkan orang tua; hanya tutor pemilik tagihan
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT p.id, p.proof_photo
                    FROM payments p
                    JOIN students s ON p.student_id = s.id
                    WHERE p.id = %s AND s.tutor_id = %s;
                    """,
                    (payment_id, user["id"]),
                )
                row = cur.fetchone()
    except Exception:
        logger.exception("Gagal mengambil bukti transfer")
        raise server_error()

    if not row or not row["proof_photo"] or not storage.proof_exists(row["id"], row["proof_photo"]):
        raise HTTPException(status_code=404, detail="Bukti tidak ditemukan")

    return FileResponse(
        storage.proof_path(row["id"], row["proof_photo"]),
        media_type=storage.PHOTO_MEDIA_TYPES[row["proof_photo"]],
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-cache"},
    )


@app.delete("/api/payments/{payment_id}")
def api_delete_payment(payment_id: str, user: dict = Depends(require_tutor)):
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    DELETE FROM payments
                    WHERE id = %s
                      AND student_id IN (SELECT id FROM students WHERE tutor_id = %s)
                    RETURNING id, proof_photo;
                    """,
                    (payment_id, user["id"]),
                )
                deleted = cur.fetchone()
    except Exception:
        logger.exception("Gagal menghapus tagihan")
        raise server_error()

    if not deleted:
        raise HTTPException(status_code=404, detail="Tagihan tidak ditemukan")
    if deleted["proof_photo"]:
        storage.delete_proof(deleted["id"], deleted["proof_photo"])
    return {"status": "success", "message": "Tagihan dihapus", "data": {"id": deleted["id"]}}


@app.get("/api/payment-account")
def api_get_payment_account(
    user: dict = Depends(require_tutor),
):
    # Tutor melihat rekeningnya sendiri. Orang tua mendapat rekening tutor anaknya lewat /api/parent/*
    cols = "bank_name, bank_account_number AS account_number, bank_account_holder AS account_holder"
    sql = f"SELECT {cols} FROM users WHERE id = %s;"
    params = (user["id"],)

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                row = cur.fetchone()
    except Exception:
        logger.exception("Gagal mengambil rekening")
        raise server_error()
    return {"status": "success", "data": dict(row) if row else {}}


@app.put("/api/payment-account")
def api_set_payment_account(body: BankAccountUpdate, user: dict = Depends(require_tutor)):
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE users
                    SET bank_name = %s, bank_account_number = %s, bank_account_holder = %s
                    WHERE id = %s;
                    """,
                    (body.bank_name.strip(), body.account_number.strip(), body.account_holder.strip(), user["id"]),
                )
    except Exception:
        logger.exception("Gagal menyimpan rekening")
        raise server_error()
    return {
        "status": "success",
        "message": "Rekening disimpan",
        "data": {
            "bank_name": body.bank_name.strip(),
            "account_number": body.account_number.strip(),
            "account_holder": body.account_holder.strip(),
        },
    }


@app.get("/api/subjects")
def api_get_subjects(user: dict = Depends(get_current_user)):
    return run_list_query("SELECT id, subject_name FROM subjects ORDER BY subject_name;", [])