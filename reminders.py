"""Pengingat tagihan otomatis untuk tutor.

Setiap hari (setelah pukul 08.00 WIB, selama server menyala) tiap tutor yang punya tagihan TERLAMBAT atau
SEGERA JATUH TEMPO (dalam 3 hari) menerima satu ringkasan lewat email. Satu tutor dikirimi maksimal sekali
per hari (dicatat di tabel reminder_log). Tutor juga bisa memicunya sendiri lewat POST /api/reminders/run.

Orang tua tidak punya email/nomor di sistem (mereka masuk dengan PIN), jadi pengingat ke orang tua dikirim
tutor lewat tombol "Ingatkan via WhatsApp" di daftar tagihan.

Matikan penjadwal dengan REMINDERS_ENABLED=false di .env.
"""
import asyncio
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException

import mailer
from auth import require_tutor
from database import get_db_connection
from payment_rules import WIB, due_date, effective_status, today_wib

logger = logging.getLogger("ourtutorify")

SOON_DAYS = 3             # "segera jatuh tempo" = tinggal 1-3 hari lagi sebelum menjadi terlambat
SEND_AFTER_HOUR_WIB = 8
CHECK_EVERY_SECONDS = 3600

router = APIRouter(prefix="/api/reminders", tags=["reminders"])


def _ensure_table() -> None:
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS reminder_log (
                        tutor_id VARCHAR(36) NOT NULL,
                        sent_on DATE NOT NULL,
                        PRIMARY KEY (tutor_id, sent_on)
                    );
                    """
                )
    except Exception:
        logger.exception("Gagal menyiapkan tabel reminder_log")


_ensure_table()


def rupiah(amount) -> str:
    return "Rp " + f"{int(float(amount)):,}".replace(",", ".")


def collect(cur, today, only_tutor_id=None) -> dict:
    """Kelompokkan tagihan yang perlu diingatkan per tutor."""
    sql = """
        SELECT t.id AS tutor_id, t.name AS tutor_name, t.email AS tutor_email,
               s.full_name, p.billing_month, p.amount, p.payment_status
        FROM payments p
        JOIN students s ON p.student_id = s.id
        JOIN users t ON s.tutor_id = t.id
        WHERE p.payment_status <> 'PAID'
    """
    params = []
    if only_tutor_id:
        sql += " AND t.id = %s"
        params.append(only_tutor_id)
    sql += " ORDER BY t.id, s.full_name;"
    cur.execute(sql, tuple(params))

    groups = {}
    for r in cur.fetchall():
        status = effective_status(r["payment_status"], r["billing_month"], today)
        due = due_date(r["billing_month"])
        item = {"student": r["full_name"], "month": r["billing_month"], "amount": r["amount"], "days": None}
        if status == "OVERDUE":
            bucket = "overdue"
            item["days"] = (today - due).days if due else None
        elif due and 0 < (due - today).days <= SOON_DAYS:
            bucket = "soon"
            item["days"] = (due - today).days
        else:
            continue
        g = groups.setdefault(
            r["tutor_id"], {"name": r["tutor_name"], "email": r["tutor_email"], "overdue": [], "soon": []}
        )
        g[bucket].append(item)
    return groups


def build_message(info: dict):
    n = len(info["overdue"]) + len(info["soon"])
    lines = [f"Halo {info['name']},", "", "Ringkasan tagihan les yang perlu diingatkan hari ini:", ""]
    if info["overdue"]:
        lines.append(f"TERLAMBAT ({len(info['overdue'])}):")
        for i in info["overdue"]:
            late = f", terlambat {i['days']} hari" if i["days"] else ""
            lines.append(f"  - {i['student']}: {i['month']}, {rupiah(i['amount'])}{late}")
        lines.append("")
    if info["soon"]:
        lines.append(f"SEGERA JATUH TEMPO ({len(info['soon'])}):")
        for i in info["soon"]:
            lines.append(f"  - {i['student']}: {i['month']}, {rupiah(i['amount'])}, {i['days']} hari lagi")
        lines.append("")
    lines += [
        "Buka ourTutorify, lalu pakai tombol \"Ingatkan via WhatsApp\" di daftar tagihan untuk mengingatkan orang tua.",
        "",
        "ourTutorify",
    ]
    return f"[ourTutorify] {n} tagihan perlu diingatkan", "\n".join(lines)


def send_digests(only_tutor_id=None, force=False, today=None) -> list:
    today = today or today_wib()
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            groups = collect(cur, today, only_tutor_id)
            cur.execute("SELECT tutor_id FROM reminder_log WHERE sent_on = %s;", (today,))
            done = {r["tutor_id"] for r in cur.fetchall()}

    results = []
    for tutor_id, info in groups.items():
        entry = {"tutor_id": tutor_id, "overdue": len(info["overdue"]), "soon": len(info["soon"]), "channel": "skipped"}
        if not force and tutor_id in done:
            results.append(entry)
            continue
        subject, body = build_message(info)
        entry["channel"] = mailer.send_mail(info["email"], subject, body)
        if entry["channel"] in (mailer.SENT, mailer.CONSOLE):
            with get_db_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO reminder_log (tutor_id, sent_on) VALUES (%s, %s) ON CONFLICT DO NOTHING;",
                        (tutor_id, today),
                    )
        results.append(entry)
    return results


# ==========================================
# PENJADWAL (berjalan selama server menyala)
# ==========================================
async def _loop():
    await asyncio.sleep(30)  # beri waktu server selesai menyala
    while True:
        try:
            if datetime.now(WIB).hour >= SEND_AFTER_HOUR_WIB:
                await asyncio.to_thread(send_digests)
        except Exception:
            logger.exception("Penjadwal pengingat gagal")
        await asyncio.sleep(CHECK_EVERY_SECONDS)


@asynccontextmanager
async def lifespan(app):
    task = None
    if os.getenv("REMINDERS_ENABLED", "true").lower() != "false":
        task = asyncio.create_task(_loop())
    try:
        yield
    finally:
        if task:
            task.cancel()


@router.post("/run")
def run_now(user: dict = Depends(require_tutor)):
    """Kirim ringkasan pengingat ke email tutor yang sedang login, sekarang juga."""
    try:
        results = send_digests(only_tutor_id=user["id"], force=True)
    except Exception:
        logger.exception("Gagal mengirim pengingat")
        raise HTTPException(status_code=500, detail="Terjadi kesalahan pada server")
    if not results:
        return {"status": "success", "data": {"overdue": 0, "soon": 0, "channel": "none"}}
    r = results[0]
    return {"status": "success", "data": {"overdue": r["overdue"], "soon": r["soon"], "channel": r["channel"]}}
