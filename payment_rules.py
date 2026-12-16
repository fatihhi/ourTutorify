"""Aturan tagihan terlambat (otomatis, dihitung saat data dibaca; tidak perlu cron atau kolom baru).

Tagihan yang BELUM LUNAS dianggap TERLAMBAT mulai tanggal 1 bulan berikutnya setelah bulan tagihan.
Contoh: tagihan "Oktober 2026" yang belum lunas menjadi terlambat mulai 1 November 2026.

Ingin aturan lain (misalnya 14 hari setelah akhir bulan)? Cukup ubah fungsi due_date() di bawah.
"""
from datetime import date, datetime, timedelta, timezone
from typing import Optional

MONTHS_ID = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
]
WIB = timezone(timedelta(hours=7))


def today_wib() -> date:
    return datetime.now(WIB).date()


def parse_billing_month(label) -> Optional[date]:
    """'Oktober 2026' -> date(2026, 10, 1); None jika formatnya tidak dikenali."""
    parts = str(label or "").strip().split()
    if len(parts) != 2 or not parts[1].isdigit() or len(parts[1]) != 4:
        return None
    names = [m.lower() for m in MONTHS_ID]
    if parts[0].lower() not in names:
        return None
    return date(int(parts[1]), names.index(parts[0].lower()) + 1, 1)


def due_date(label) -> Optional[date]:
    """Tanggal pertama bulan setelah bulan tagihan."""
    start = parse_billing_month(label)
    if not start:
        return None
    return date(start.year + 1, 1, 1) if start.month == 12 else date(start.year, start.month + 1, 1)


def effective_status(status: str, billing_month, today: Optional[date] = None) -> str:
    """PENDING yang sudah lewat jatuh tempo menjadi OVERDUE. Status lain (PAID, OVERDUE) tidak diubah."""
    if status != "PENDING":
        return status
    due = due_date(billing_month)
    return "OVERDUE" if due and (today or today_wib()) >= due else status
