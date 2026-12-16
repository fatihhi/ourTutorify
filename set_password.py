"""Atur password untuk akun yang sudah ada di tabel users.

Pemakaian:
    python set_password.py tutor-001
"""
import getpass
import sys

from auth import hash_password
from database import get_db_connection


def main():
    if len(sys.argv) != 2:
        print("Pemakaian: python set_password.py <user_id>")
        sys.exit(1)

    user_id = sys.argv[1]

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT name, email, role FROM users WHERE id = %s;", (user_id,))
            user = cur.fetchone()

    if not user:
        print(f"User '{user_id}' tidak ditemukan di tabel users.")
        sys.exit(1)

    print(f"Akun: {user['name']} | {user['email']} | {user['role']}")
    password = getpass.getpass("Password baru (min. 8 karakter): ")
    if len(password) < 8 or len(password.encode("utf-8")) > 72:
        print("Password harus 8 karakter atau lebih, dan maksimal 72 byte.")
        sys.exit(1)
    if password != getpass.getpass("Ulangi password: "):
        print("Password tidak sama.")
        sys.exit(1)

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE users SET password_hash = %s WHERE id = %s;",
                (hash_password(password), user_id),
            )
    print("Password berhasil diperbarui.")


if __name__ == "__main__":
    main()