from contextlib import contextmanager
import psycopg2
from psycopg2.extras import RealDictCursor

from config import DATABASE_URL


@contextmanager
def get_db_connection():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL belum diatur. Periksa file .env atau environment variable.")
    conn = psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==========================================
# FUNGSI CLI / HELPER STUDENTS
# ==========================================
def get_all_students():
    query = """
        SELECT
            s.id,
            s.full_name,
            s.grade_level,
            s.student_code,
            subj.subject_name
        FROM students s
        LEFT JOIN subjects subj ON s.subject_id = subj.id
        ORDER BY s.id ASC;
    """
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query)
                rows = cur.fetchall()

        print("\n=================== DAFTAR MURID AKTIF OURTUTORIFY ===================")
        print(f"{'ID':<10} | {'Nama Murid':<22} | {'Jenjang':<18} | {'Program Kursus':<32} | {'PIN Ortu'}")
        print("-" * 100)

        if not rows:
            print("Data murid masih kosong.")
        else:
            for item in rows:
                print(
                    f"{item.get('id') or '-':<10} | "
                    f"{item.get('full_name') or '-':<22} | "
                    f"{item.get('grade_level') or '-':<18} | "
                    f"{item.get('subject_name') or '-':<32} | "
                    f"{item.get('student_code') or '-'}"
                )
        print("=" * 100 + "\n")
    except Exception as e:
        print(f"❌ Gagal mengambil data: {e}\n")


def create_student_record(
    student_id: str,
    full_name: str,
    grade_level: str,
    student_code: str,
    subject_id: str,
    tutor_id: str = "tutor-001",
):
    query = """
        INSERT INTO students (id, tutor_id, parent_id, subject_id, full_name, grade_level, student_code)
        VALUES (%s, %s, NULL, %s, %s, %s, %s)
        RETURNING *;
    """
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (student_id, tutor_id, subject_id, full_name, grade_level, student_code))
            created = cur.fetchone()
    return dict(created) if created else None


def delete_student_record(student_id: str):
    query = "DELETE FROM students WHERE id = %s RETURNING id;"
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (student_id,))
            deleted = cur.fetchone()
    return dict(deleted) if deleted else None


def create_student():
    print("\n--- TAMBAH MURID BARU ---")
    student_id = input("Masukkan ID Murid (misal: std-010): ").strip()
    full_name = input("Masukkan Nama Lengkap: ").strip()
    grade_level = input("Masukkan Jenjang (misal: SMA/SMP/SD): ").strip()
    student_code = input("Masukkan PIN Orang Tua (misal: BS1024): ").strip()

    print("\nPilihan ID Program Kursus:")
    print("1. subj-eng-sd    (English for Young Learners)")
    print("2. subj-eng-smp   (General English)")
    print("3. subj-eng-sma   (Academic English)")
    print("4. subj-eng-toefl (TOEFL Preparation)")
    print("5. subj-eng-ielts (IELTS Preparation)")
    subject_id = input("Masukkan Subject ID (misal: subj-eng-sma): ").strip()

    try:
        create_student_record(student_id, full_name, grade_level, student_code, subject_id)
        print(f"✅ Murid baru '{full_name}' ({student_id}) berhasil ditambahkan!\n")
    except Exception as e:
        print(f"❌ Gagal menambah murid: {e}\n")


def update_student():
    print("\n--- EDIT DATA MURID ---")
    student_id = input("Masukkan ID Murid yang ingin diubah (misal: std-010): ").strip()

    print("\nPilih kolom yang ingin diubah:")
    print("1. Nama Lengkap")
    print("2. Jenjang Pendidikan")
    print("3. PIN Orang Tua")
    pilihan_edit = input("Pilihan (1-3): ").strip()

    column_map = {
        "1": ("full_name", "Masukkan Nama Baru: "),
        "2": ("grade_level", "Masukkan Jenjang Baru: "),
        "3": ("student_code", "Masukkan PIN Baru: "),
    }
    if pilihan_edit not in column_map:
        print("Pilihan tidak valid!\n")
        return

    col_name, prompt_text = column_map[pilihan_edit]
    new_val = input(prompt_text).strip()

    query = f"UPDATE students SET {col_name} = %s WHERE id = %s RETURNING id;"
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query, (new_val, student_id))
                updated = cur.fetchone()
        if updated:
            print(f"✅ Data murid ID '{student_id}' berhasil diperbarui!\n")
        else:
            print(f"⚠️ Murid ID '{student_id}' tidak ditemukan.\n")
    except Exception as e:
        print(f"❌ Gagal memperbarui data: {e}\n")


def delete_student():
    print("\n--- HAPUS DATA MURID ---")
    student_id = input("Masukkan ID Murid yang ingin dihapus (misal: std-010): ").strip()
    konfirmasi = input(f"Apakah Anda yakin ingin menghapus '{student_id}'? (y/n): ").strip().lower()

    if konfirmasi != "y":
        print("Batal menghapus data.\n")
        return

    try:
        deleted = delete_student_record(student_id)
        if deleted:
            print(f"🗑️ Data murid ID '{student_id}' berhasil dihapus dari database!\n")
        else:
            print(f"⚠️ Murid ID '{student_id}' tidak ditemukan.\n")
    except Exception as e:
        print(f"❌ Gagal menghapus data: {e}\n")