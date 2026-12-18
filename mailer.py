"""Pengirim email sederhana (SMTP).

Pengaturan lewat file .env (lihat panduan):
    SMTP_HOST=smtp.gmail.com
    SMTP_PORT=587                      # 587 = STARTTLS, 465 = SSL
    SMTP_USER=emailanda@gmail.com
    SMTP_PASSWORD=sandi-aplikasi       # untuk Gmail: "App Password", bukan password login
    MAIL_FROM=ourTutorify <emailanda@gmail.com>   # opsional

Jika SMTP belum diatur, email TIDAK dikirim: isinya dicetak di terminal server (mode pengembangan),
sehingga tautan reset password tetap bisa diuji tanpa akun email.
"""
import logging
import os
import smtplib
import ssl
from email.message import EmailMessage

logger = logging.getLogger("ourtutorify")

SENT, CONSOLE, FAILED = "email", "console", "failed"


def mail_configured() -> bool:
    return bool(os.getenv("SMTP_HOST") and os.getenv("SMTP_USER") and os.getenv("SMTP_PASSWORD"))


def send_mail(to: str, subject: str, body: str) -> str:
    """Kembalikan 'email' (terkirim), 'console' (SMTP belum diatur, dicetak di terminal), atau 'failed'."""
    if not mail_configured():
        print(f"\n[EMAIL TIDAK DIKIRIM: SMTP belum diatur]\nKepada : {to}\nSubjek : {subject}\n\n{body}\n", flush=True)
        return CONSOLE

    host = os.getenv("SMTP_HOST")
    port = int(os.getenv("SMTP_PORT", "587"))
    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_PASSWORD")

    msg = EmailMessage()
    msg["From"] = os.getenv("MAIL_FROM") or user
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)

    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=20, context=ssl.create_default_context()) as smtp:
                smtp.login(user, password)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=20) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                smtp.login(user, password)
                smtp.send_message(msg)
        return SENT
    except Exception:
        logger.exception("Gagal mengirim email")
        return FAILED
