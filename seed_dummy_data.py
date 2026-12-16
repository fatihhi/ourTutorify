"""Isi DATA DUMMY nilai (grafik perkembangan) dan tagihan (alur pembayaran + konfirmasi) untuk semua murid.

Jalankan dari folder proyek dengan venv aktif:
    python seed_dummy_data.py                    # PRATINJAU: tidak mengubah database maupun file
    python seed_dummy_data.py --apply            # simpan sungguhan
    python seed_dummy_data.py --remove           # pratinjau penghapusan semua data dummy
    python seed_dummy_data.py --remove --apply   # hapus semua data dummy (nilai, tagihan, dan foto buktinya)
    python seed_dummy_data.py --tutor-id <id>    # jika akun tutor bukan tutor-001

Aturan keamanan data:
- Semua baris dummy memakai id berawalan "dummy-g-" (nilai) atau "dummy-p-" (tagihan), jadi mudah dikenali
  dan bisa dihapus bersih. Data asli Anda tidak pernah disentuh oleh --remove.
- Murid yang SUDAH punya nilai dilewati (tidak ditambah nilai dummy).
- Murid yang SUDAH punya tagihan asli dilewati seluruhnya (data asli dan dummy tidak dicampur).
- Aman dijalankan berulang. Seluruh proses satu transaksi; jika error, tidak ada yang tersimpan.

Skenario tagihan dibagi bergantian antarmurid (urut nama) supaya semua tampilan bisa diuji:
  0  lunas semua, bukti transfer terlampir pada bulan terbaru
  1  bulan lalu lunas, bulan ini belum dibayar (belum jatuh tempo)
  2  bulan ini: orang tua sudah mengabari + foto bukti, menunggu konfirmasi tutor
  3  bulan lalu belum dibayar, sudah lewat jatuh tempo (TERLAMBAT)
  4  bulan lalu terlambat, orang tua sudah mengabari (tanpa foto), menunggu tutor
"""
import argparse
import random
import uuid
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

import storage
from database import get_db_connection
from payment_rules import MONTHS_ID, WIB, today_wib

GRADE_PREFIX = "dummy-g-"
PAY_PREFIX = "dummy-p-"
DEFAULT_PROOF = Path(__file__).resolve().parent / "Contoh_Bukti_Pembayaran.jpg"

# Judul nilai per program (id program -> 5 judul; yang terakhir = evaluasi berbobot 2)
GRADE_TITLES = {
    "subj-eng-sd": ["Kuis Vocabulary: Animals", "Kuis Colors & Shapes", "Latihan Reading Sederhana",
                    "Kuis Numbers & Time", "Evaluasi Tengah Bulan"],
    "subj-eng-smp": ["Kuis Grammar: Simple Tenses", "Latihan Menulis Paragraf", "Kuis Reading & Vocab",
                     "Latihan Speaking", "Evaluasi Tengah Bulan"],
    "subj-eng-sma": ["Kuis Tenses", "Latihan Essay Writing", "Kuis Reading Comprehension",
                     "Latihan Listening", "Evaluasi Tengah Bulan"],
    "subj-eng-adult": ["Kuis Business Vocabulary", "Latihan Email Writing", "Latihan Conversation",
                       "Kuis Grammar in Use", "Evaluasi Tengah Bulan"],
    "subj-eng-toefl": ["Simulasi TOEFL: Listening", "Simulasi TOEFL: Structure", "Simulasi TOEFL: Reading",
                       "Simulasi TOEFL Lengkap 1", "Simulasi TOEFL Lengkap 2"],
    "subj-eng-ielts": ["Latihan IELTS Listening", "Latihan IELTS Reading", "Latihan IELTS Writing Task 2",
                       "IELTS Speaking Mock", "Simulasi IELTS Lengkap"],
    "subj-photo": ["Latihan Komposisi", "Latihan Eksposur", "Tugas Foto Portrait",
                   "Tugas Foto Landscape", "Evaluasi Portofolio"],
    "subj-bipa": ["Kuis Kosakata Dasar", "Latihan Percakapan", "Kuis Imbuhan",
                  "Latihan Menulis Kalimat", "Evaluasi Tengah Bulan"],
}
GENERIC_TITLES = ["Kuis 1", "Latihan Mandiri", "Kuis 2", "Latihan Soal", "Evaluasi Tengah Bulan"]

# Tarif bulanan dummy per program (rupiah)
MONTHLY_FEE = {
    "subj-eng-sd": 400000, "subj-eng-smp": 450000, "subj-eng-sma": 500000, "subj-eng-adult": 550000,
    "subj-eng-toefl": 600000, "subj-eng-ielts": 650000, "subj-photo": 500000, "subj-bipa": 500000,
}
DEFAULT_FEE = 450000
PROOF_AMOUNT = 200000  # sama dengan contoh bukti transfer (Rp 200.000, paket 2 kali les)

SCENARIOS = {
    0: "lunas semua, bukti terlampir di bulan terbaru",
    1: "bulan ini belum dibayar (belum jatuh tempo)",
    2: "orang tua sudah mengabari + foto bukti, menunggu tutor",
    3: "bulan lalu belum dibayar -> TERLAMBAT",
    4: "terlambat, orang tua sudah mengabari (tanpa foto)",
}


def to_date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()


def label_of(year: int, month: int) -> str:
    return f"{MONTHS_ID[month - 1]} {year}"


def last_months(today: date, n: int = 4) -> list:
    out, y, m = [], today.year, today.month
    for _ in range(n):
        out.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out[::-1]


def pick_grade_dates(session_dates: list, today: date, count: int = 5) -> list:
    """Utamakan tanggal les asli murid (nilai diambil di hari les); jika kurang, buat jadwal mingguan."""
    past = sorted({d for d in session_dates if d <= today})
    if len(past) >= count:
        step = (len(past) - 1) / (count - 1)
        return [past[round(i * step)] for i in range(count)]
    end = today - timedelta(days=3)
    return [end - timedelta(days=7 * (count - 1 - i)) for i in range(count)]


def make_scores(rng: random.Random, count: int = 5) -> list:
    score = rng.uniform(64, 78)
    out = []
    for _ in range(count):
        out.append(round(min(98.0, max(50.0, score + rng.uniform(-3, 3))), 1))
        score += rng.uniform(2, 6)
    return out


def plan_payments(index: int, months: list, fee: int) -> list:
    """Kembalikan daftar (tahun, bulan, jumlah, status, diklaim, pakai_bukti) per bulan tagihan."""
    scenario = index % 5
    plan = []
    for pos, (y, m) in enumerate(months):
        is_cur, is_prev = pos == len(months) - 1, pos == len(months) - 2
        status, claimed, proof, amount = "PAID", False, False, fee
        if scenario == 0 and is_cur:
            proof = True
        elif scenario == 1 and is_cur:
            status = "PENDING"
        elif scenario == 2 and is_cur:
            status, claimed, proof, amount = "PENDING", True, True, PROOF_AMOUNT
        elif scenario == 3 and (is_prev or is_cur):
            status = "PENDING"
        elif scenario == 4 and (is_prev or is_cur):
            status = "PENDING"
            claimed = is_prev
        plan.append((y, m, amount, status, claimed, proof))
    return plan


def remove_dummy(cur, tutor_id: str):
    cur.execute(
        """
        SELECT p.id, p.proof_photo FROM payments p JOIN students s ON p.student_id = s.id
        WHERE p.id LIKE %s AND s.tutor_id = %s;
        """,
        (PAY_PREFIX + "%", tutor_id),
    )
    pays = cur.fetchall()
    cur.execute(
        "SELECT g.id FROM grades g JOIN students s ON g.student_id = s.id WHERE g.id LIKE %s AND s.tutor_id = %s;",
        (GRADE_PREFIX + "%", tutor_id),
    )
    grades = cur.fetchall()
    for p in pays:
        cur.execute("DELETE FROM payments WHERE id = %s;", (p["id"],))
    for g in grades:
        cur.execute("DELETE FROM grades WHERE id = %s;", (g["id"],))
    return pays, grades


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="simpan (tanpa ini hanya pratinjau)")
    parser.add_argument("--remove", action="store_true", help="hapus semua data dummy")
    parser.add_argument("--tutor-id", default="tutor-001")
    parser.add_argument("--proof-image", default=str(DEFAULT_PROOF), help="gambar contoh bukti transfer")
    args = parser.parse_args()

    today = today_wib()
    stats = Counter()
    written_proofs = []

    proof_bytes, proof_ext = None, None
    proof_file = Path(args.proof_image)
    if not args.remove:
        if proof_file.is_file():
            proof_bytes = proof_file.read_bytes()
            proof_ext = storage.detect_image_type(proof_bytes)
        if not proof_ext:
            print(f"(Gambar contoh bukti '{proof_file.name}' tidak ditemukan atau bukan JPG/PNG/WEBP: "
                  "tagihan dummy dibuat TANPA foto bukti.)")
            proof_bytes = None

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT role FROM users WHERE id = %s;", (args.tutor_id,))
            tutor = cur.fetchone()
            if not tutor or tutor["role"] != "TUTOR":
                print(f"Akun tutor '{args.tutor_id}' tidak ditemukan.")
                return

            # ---------------- HAPUS ----------------
            if args.remove:
                pays, grades = remove_dummy(cur, args.tutor_id)
                print(f"Data dummy ditemukan: {len(grades)} nilai, {len(pays)} tagihan.")
                if args.apply:
                    for p in pays:
                        if p["proof_photo"]:
                            storage.delete_proof(p["id"], p["proof_photo"])
                    print("SELESAI: data dummy dihapus.")
                else:
                    conn.rollback()
                    print("PRATINJAU saja. Jalankan lagi dengan --remove --apply untuk menghapus.")
                return

            # ---------------- ISI ----------------
            cur.execute("ALTER TABLE payments ADD COLUMN IF NOT EXISTS parent_claimed_at TIMESTAMP;")
            cur.execute("ALTER TABLE payments ADD COLUMN IF NOT EXISTS proof_photo VARCHAR(10);")

            cur.execute(
                "SELECT id, full_name, subject_id FROM students WHERE tutor_id = %s ORDER BY full_name;",
                (args.tutor_id,),
            )
            students = cur.fetchall()
            if not students:
                print("Belum ada murid. Tambahkan murid dulu.")
                return

            now_wib = datetime.now(WIB).replace(tzinfo=None)
            print(f"{len(students)} murid ditemukan. Tanggal acuan: {today.isoformat()}\n")

            for index, st in enumerate(students):
                sid, name, subject_id = st["id"], st["full_name"], st["subject_id"]
                rng = random.Random(sid)
                notes = []

                # ----- nilai -----
                cur.execute("SELECT COUNT(*) AS n FROM grades WHERE student_id = %s;", (sid,))
                existing_grades = int(cur.fetchone()["n"])
                if existing_grades:
                    stats["murid dilewati (sudah punya nilai)"] += 1
                    notes.append(f"nilai: dilewati (sudah ada {existing_grades})")
                else:
                    cur.execute("SELECT session_date FROM sessions WHERE student_id = %s;", (sid,))
                    dates = pick_grade_dates([to_date(r["session_date"]) for r in cur.fetchall()], today)
                    titles = GRADE_TITLES.get(subject_id, GENERIC_TITLES)
                    scores = make_scores(rng)
                    for pos, (d, title, score) in enumerate(zip(dates, titles, scores)):
                        gid = GRADE_PREFIX + uuid.uuid5(uuid.NAMESPACE_URL, f"dummy-grade|{sid}|{pos}").hex[:12]
                        weight = 2 if pos == len(titles) - 1 else 1
                        cur.execute(
                            """
                            INSERT INTO grades (id, student_id, title, score, weight, exam_date)
                            VALUES (%s, %s, %s, %s, %s, %s);
                            """,
                            (gid, sid, title, score, weight, d.isoformat()),
                        )
                        stats["nilai baru"] += 1
                    notes.append(f"nilai: 5 ({scores[0]:g} -> {scores[-1]:g})")

                # ----- tagihan -----
                cur.execute("SELECT COUNT(*) AS n FROM payments WHERE student_id = %s AND id NOT LIKE %s;",
                            (sid, PAY_PREFIX + "%"))
                real_payments = int(cur.fetchone()["n"])
                if real_payments:
                    stats["murid dilewati (sudah punya tagihan)"] += 1
                    notes.append(f"tagihan: dilewati (sudah ada {real_payments} tagihan asli)")
                    print(f"- {name}\n    " + "\n    ".join(notes))
                    continue

                cur.execute("SELECT MIN(session_date) AS first FROM sessions WHERE student_id = %s;", (sid,))
                first = cur.fetchone()["first"]
                months = last_months(today)
                if first:
                    first_d = to_date(first)
                    kept = [(y, m) for (y, m) in months if (y, m) >= (first_d.year, first_d.month)]
                    months = kept if len(kept) >= 2 else months[-2:]

                fee = MONTHLY_FEE.get(subject_id, DEFAULT_FEE)
                added, skipped = [], 0
                for (y, m, amount, status, claimed, with_proof) in plan_payments(index, months, fee):
                    label = label_of(y, m)
                    cur.execute(
                        "SELECT 1 FROM payments WHERE student_id = %s AND billing_month = %s;", (sid, label)
                    )
                    if cur.fetchone():
                        skipped += 1
                        continue
                    pid = PAY_PREFIX + uuid.uuid5(uuid.NAMESPACE_URL, f"dummy-pay|{sid}|{y}-{m}").hex[:12]
                    paid_on = None
                    if status == "PAID":
                        paid_on = min(date(y, m, rng.randint(2, 12)), today)
                    claimed_at = (now_wib - timedelta(hours=rng.randint(3, 30))) if claimed else None
                    ext = proof_ext if (with_proof and proof_bytes) else None
                    cur.execute(
                        """
                        INSERT INTO payments (id, student_id, amount, billing_month, payment_status, payment_date,
                                              created_at, parent_claimed_at, proof_photo)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
                        """,
                        (pid, sid, amount, label, status, paid_on, datetime(y, m, 1, 8, 0), claimed_at, ext),
                    )
                    if ext:
                        written_proofs.append((pid, ext))
                    stats["tagihan baru"] += 1
                    flag = {"PAID": "lunas", "PENDING": "belum"}[status] + (" +mengabari" if claimed else "") + (" +foto" if ext else "")
                    added.append(f"{MONTHS_ID[m - 1][:3]} {flag}")
                if skipped:
                    stats["bulan tagihan dilewati (sudah ada)"] += skipped
                notes.append(f"tagihan [{SCENARIOS[index % 5]}]: " + (", ".join(added) if added else "dilewati semua"))

                print(f"- {name}\n    " + "\n    ".join(notes))

            # foto bukti ditulis terakhir; jika gagal, transaksi dibatalkan dan file yang sudah ditulis dihapus
            if args.apply and written_proofs:
                try:
                    for pid, ext in written_proofs:
                        storage.save_proof(pid, ext, proof_bytes)
                        stats["foto bukti disalin"] += 1
                except Exception:
                    for pid, ext in written_proofs:
                        storage.delete_proof(pid, ext)
                    raise

        print("\nRingkasan:", dict(stats) if stats else "tidak ada yang ditambahkan")
        if args.apply:
            print("SELESAI: data dummy tersimpan.")
            print("Hapus kapan saja dengan: python seed_dummy_data.py --remove --apply")
        else:
            conn.rollback()
            print("PRATINJAU saja: tidak ada yang disimpan. Jalankan lagi dengan --apply untuk menyimpan.")


if __name__ == "__main__":
    main()
