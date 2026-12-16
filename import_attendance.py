"""Impor murid baru dan riwayat absensi 2026 dari attendance_2026.json.

Jalankan dari folder proyek dengan venv aktif:
    python import_attendance.py                    # PRATINJAU: tidak mengubah database
    python import_attendance.py --apply            # memasukkan data sungguhan
    python import_attendance.py --tutor-id <id>    # jika akun tutor bukan tutor-001

Aman dijalankan berulang: catatan yang sudah ada dilewati, tidak digandakan.
Seluruh proses berjalan dalam satu transaksi; jika ada error, tidak ada yang tersimpan.

Kelas barengan (misalnya "Gilbi & Adrian"): tiap murid mendapat sesi dan absensinya SENDIRI dengan isi yang
sama, jadi menghapus satu murid tidak memengaruhi yang lain. Sesi-sesi kembar itu diberi group_id yang sama
agar rekap tetap menghitungnya sebagai SATU pertemuan.
"""
import argparse
import json
import secrets
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path

from database import get_db_connection

DATA_FILE = Path(__file__).resolve().parent / "attendance_2026.json"
PIN_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

# ------------------------------------------------------------------
# 1) Nama di Excel -> nama murid yang SUDAH ADA di database.
#    Satu nama Excel boleh mewakili beberapa murid (kelas barengan):
#    tiap murid mendapat sesi + absensinya sendiri (isi sama, saling ditautkan lewat group_id).
# ------------------------------------------------------------------
EXISTING = {
    "El": ["Raden Moreli (El)"],
    "Irgi Galih Nugraha": ["Irgi"],
    "M. Anbiya": ["Anbiya"],
    "Athar": ["Athar"],
    "Raihan": ["Raihan"],
    "Nejad": ["Nejad"],
    "Gilbi & Adrian": ["Gilbi", "Adrian"],
}

# ------------------------------------------------------------------
# 2) Murid BARU: nama -> (jenjang, subject_id).
#    Dikonfirmasi pengguna: Haykal (Fotografi), Isri (BIPA), Wandy (SMA).
#    Masih tebakan dari isi materi: Kian, Arsa, Xavier. Jenjang "Umum" dipakai
#    karena Excel tidak memuatnya; bisa diubah nanti lewat tombol Ubah di website.
# ------------------------------------------------------------------
NEW_STUDENTS = {
    "Haykal": ("Umum", "subj-photo"),                    # Fotografi
    "Isri": ("Umum", "subj-bipa"),                       # BIPA
    "Kian": ("SMP", "subj-eng-smp"),                     # materi: les english SMP
    "Muhammad Arsa Rahman": ("SMP", "subj-eng-smp"),     # tebakan: lahir 2012
    "Wandy Pajar Pratama": ("SMA", "subj-eng-sma"),      # SMA -> Academic English (SMA)
    "Xavier": ("SD", "subj-eng-sd"),                     # materi: les english sd
}

# Program kursus baru (hanya dibuat jika belum ada)
EXTRA_SUBJECTS = {
    "subj-photo": ("Fotografi", "Kelas fotografi privat"),
    "subj-bipa": ("BIPA (Bahasa Indonesia untuk Penutur Asing)", "Bahasa Indonesia untuk penutur asing"),
}


def generate_pin(cur) -> str:
    while True:
        pin = "".join(secrets.choice(PIN_ALPHABET) for _ in range(6))
        cur.execute("SELECT 1 FROM students WHERE student_code = %s;", (pin,))
        if not cur.fetchone():
            return pin


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="simpan ke database (tanpa ini hanya pratinjau)")
    parser.add_argument("--tutor-id", default="tutor-001")
    args = parser.parse_args()

    records = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    unknown = sorted({r["name"] for r in records} - set(EXISTING) - set(NEW_STUDENTS))
    if unknown:
        print("Nama di JSON belum dipetakan:", unknown)
        return

    stats = Counter()
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT role FROM users WHERE id = %s;", (args.tutor_id,))
            tutor = cur.fetchone()
            if not tutor or tutor["role"] != "TUTOR":
                print(f"Akun tutor '{args.tutor_id}' tidak ditemukan.")
                return

            cur.execute("ALTER TABLE sessions ADD COLUMN IF NOT EXISTS group_id VARCHAR(36);")
            cur.execute("SELECT id, full_name FROM students WHERE tutor_id = %s;", (args.tutor_id,))
            by_name = {r["full_name"].strip().lower(): r["id"] for r in cur.fetchall()}

            # Pastikan semua murid yang sudah ada benar-benar ditemukan
            missing = [n for names in EXISTING.values() for n in names if n.lower() not in by_name]
            if missing:
                print("Murid ini tidak ditemukan di database (cek ejaan di EXISTING):", missing)
                print("Nama murid yang ada:", sorted(by_name))
                return

            # Program kursus tambahan
            for sid, (sname, sdesc) in EXTRA_SUBJECTS.items():
                cur.execute(
                    "INSERT INTO subjects (id, subject_name, description) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING;",
                    (sid, sname, sdesc),
                )

            # Murid baru
            for name, (grade, subject_id) in NEW_STUDENTS.items():
                if name.lower() in by_name:
                    continue
                student_id = str(uuid.uuid4())
                pin = generate_pin(cur)
                cur.execute(
                    """
                    INSERT INTO students (id, tutor_id, parent_id, subject_id, full_name, grade_level, student_code)
                    VALUES (%s, %s, NULL, %s, %s, %s, %s);
                    """,
                    (student_id, args.tutor_id, subject_id, name, grade, pin),
                )
                by_name[name.lower()] = student_id
                stats["murid baru"] += 1
                print(f"  + murid baru: {name} ({grade}, {subject_id}) PIN {pin}")

            # Absensi
            for rec in records:
                names = EXISTING.get(rec["name"], [rec["name"]])
                student_ids = [by_name[n.lower()] for n in names]
                topic = (rec["topic"] or "-")[:150]
                note = rec["comment"] or "-"
                if rec["extra"]:
                    note = f"{note} ({rec['extra']})"
                note = note[:500]
                when = datetime.strptime(rec["date"], "%Y-%m-%d")

                # Kelas barengan: satu group_id tetap (diturunkan dari isi data) untuk semua sesi kembarnya
                group_id = None
                if len(student_ids) > 1:
                    group_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"ourtutorify|{rec['name']}|{rec['date']}|{topic}"))

                for sid in student_ids:
                    cur.execute(
                        """
                        SELECT 1 FROM attendances a JOIN sessions s ON a.session_id = s.id
                        WHERE a.student_id = %s AND s.session_date = %s AND s.topic = %s;
                        """,
                        (sid, when, topic),
                    )
                    if cur.fetchone():
                        stats["absensi sudah ada (dilewati)"] += 1
                        continue

                    session_id = str(uuid.uuid4())
                    cur.execute(
                        """
                        INSERT INTO sessions (id, student_id, session_date, topic, status, group_id)
                        VALUES (%s, %s, %s, %s, 'COMPLETED', %s);
                        """,
                        (session_id, sid, when, topic, group_id),
                    )
                    stats["sesi baru"] += 1
                    cur.execute(
                        """
                        INSERT INTO attendances (id, session_id, student_id, status, notes)
                        VALUES (%s, %s, %s, 'PRESENT', %s);
                        """,
                        (str(uuid.uuid4()), session_id, sid, note),
                    )
                    stats["absensi baru"] += 1

        print("\nRingkasan:", dict(stats))
        if args.apply:
            print("SELESAI: data tersimpan ke database.")
        else:
            conn.rollback()
            print("PRATINJAU saja: tidak ada yang disimpan. Jalankan lagi dengan --apply untuk menyimpan.")


if __name__ == "__main__":
    main()