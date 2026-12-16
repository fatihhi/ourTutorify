"""Endpoint rekap absensi bulanan, khusus tutor yang login (hanya data muridnya)."""
import logging

from fastapi import APIRouter, Depends, HTTPException, Query

from auth import require_tutor
from database import get_db_connection

logger = logging.getLogger("ourtutorify")

router = APIRouter(prefix="/api/reports", tags=["reports"])


def _ensure_group_column() -> None:
    """Kolom penanda sesi kembar (kelas barengan). Dibuat otomatis jika belum ada."""
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("ALTER TABLE sessions ADD COLUMN IF NOT EXISTS group_id VARCHAR(36);")
    except Exception:
        logger.exception("Gagal memastikan kolom sessions.group_id")


_ensure_group_column()

# Dasar semua query: absensi milik murid tutor ini, lengkap dengan tanggal sesinya
_FROM = """
    FROM attendances a
    JOIN students s ON a.student_id = s.id
    JOIN sessions sess ON a.session_id = sess.id
    WHERE s.tutor_id = %s
"""
_IN_YEAR = " AND EXTRACT(YEAR FROM sess.session_date) = %s"


@router.get("/monthly")
def monthly_report(year: int = Query(ge=2000, le=2100), user: dict = Depends(require_tutor)):
    """Rekap satu tahun.

    - months: per bulan, jumlah pertemuan dan murid aktif (murid yang punya absensi).
      Sesi kembar kelas barengan (group_id sama) dihitung SATU pertemuan.
    - by_student: per murid per bulan, jumlah Hadir / Izin / Tidak hadir
    - years: semua tahun yang punya data absensi (untuk pilihan tahun)
    Tiap murid di kelas barengan tetap punya sesi dan absensinya sendiri.
    """
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT EXTRACT(MONTH FROM sess.session_date)::int AS month,
                           COUNT(DISTINCT COALESCE(sess.group_id, sess.id)) AS meetings,
                           COUNT(DISTINCT a.student_id) AS active_students
                    """ + _FROM + _IN_YEAR + " GROUP BY 1 ORDER BY 1;",
                    (user["id"], year),
                )
                months = [dict(r) for r in cur.fetchall()]

                cur.execute(
                    """
                    SELECT s.id AS student_id,
                           s.full_name,
                           EXTRACT(MONTH FROM sess.session_date)::int AS month,
                           COUNT(*) FILTER (WHERE a.status = 'PRESENT') AS present,
                           COUNT(*) FILTER (WHERE a.status = 'EXCUSED') AS excused,
                           COUNT(*) FILTER (WHERE a.status = 'ABSENT') AS absent
                    """ + _FROM + _IN_YEAR + " GROUP BY s.id, s.full_name, 3 ORDER BY s.full_name, 3;",
                    (user["id"], year),
                )
                by_student = [dict(r) for r in cur.fetchall()]

                cur.execute(
                    "SELECT DISTINCT EXTRACT(YEAR FROM sess.session_date)::int AS year " + _FROM + " ORDER BY year DESC;",
                    (user["id"],),
                )
                years = [r["year"] for r in cur.fetchall()]
    except Exception:
        logger.exception("Gagal membuat rekap bulanan")
        raise HTTPException(status_code=500, detail="Terjadi kesalahan pada server")

    return {"status": "success", "data": {"year": year, "months": months, "by_student": by_student, "years": years}}
