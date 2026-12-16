"""Pecah sesi bersama (kelas barengan) menjadi sesi terpisah untuk tiap murid.

Dipakai jika data sudah terlanjur diimpor dengan cara lama, yaitu satu sesi "dimiliki" satu murid
(misalnya Gilbi) sementara absensi murid lain (Adrian) menempel pada sesi itu.

Jalankan dari folder proyek dengan venv aktif:
    python split_group_sessions.py                    # PRATINJAU: tidak mengubah database
    python split_group_sessions.py --apply            # lakukan perubahan
    python split_group_sessions.py --tutor-id <id>    # jika akun tutor bukan tutor-001

Hasil: tiap murid punya sesi sendiri (tanggal dan topik sama), dan sesi-sesi kembar itu diberi group_id
yang sama sehingga rekap tetap menghitungnya SATU pertemuan. Aman dijalankan berulang
(jika tidak ada lagi sesi bersama, tidak ada yang berubah). Seluruhnya satu transaksi.
"""
import argparse
import uuid
from collections import Counter

from database import get_db_connection


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="simpan perubahan (tanpa ini hanya pratinjau)")
    parser.add_argument("--tutor-id", default="tutor-001")
    args = parser.parse_args()

    stats = Counter()
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("ALTER TABLE sessions ADD COLUMN IF NOT EXISTS group_id VARCHAR(36);")

            # Absensi milik murid yang BUKAN pemilik sesinya
            cur.execute(
                """
                SELECT a.id AS attendance_id, a.student_id, a.session_id,
                       s.session_date, s.topic, s.status, s.group_id,
                       st.full_name
                FROM attendances a
                JOIN sessions s ON a.session_id = s.id
                JOIN students st ON a.student_id = st.id
                WHERE a.student_id <> s.student_id AND st.tutor_id = %s
                ORDER BY s.session_date, a.id;
                """,
                (args.tutor_id,),
            )
            shared = cur.fetchall()

            for row in shared:
                group_id = row["group_id"] or row["session_id"]
                if not row["group_id"]:
                    # sesi asli ikut diberi group_id (sekali per sesi)
                    cur.execute(
                        "UPDATE sessions SET group_id = %s WHERE id = %s AND group_id IS NULL;",
                        (group_id, row["session_id"]),
                    )
                    row["group_id"] = group_id

                new_session = str(uuid.uuid4())
                cur.execute(
                    """
                    INSERT INTO sessions (id, student_id, session_date, topic, status, group_id)
                    VALUES (%s, %s, %s, %s, %s, %s);
                    """,
                    (new_session, row["student_id"], row["session_date"], row["topic"], row["status"], group_id),
                )
                cur.execute(
                    "UPDATE attendances SET session_id = %s WHERE id = %s;",
                    (new_session, row["attendance_id"]),
                )
                stats["sesi baru untuk murid lain"] += 1
                stats[f"murid: {row['full_name']}"] += 1

        print("Ringkasan:", dict(stats) if stats else "tidak ada sesi bersama; tidak ada yang perlu diubah")
        if args.apply:
            print("SELESAI: perubahan tersimpan.")
        else:
            conn.rollback()
            print("PRATINJAU saja: tidak ada yang disimpan. Jalankan lagi dengan --apply untuk menyimpan.")


if __name__ == "__main__":
    main()
