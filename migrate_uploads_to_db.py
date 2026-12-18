"""Salin file yang SUDAH ada di folder uploads/ ke database (sekali jalan, aman diulang).

Jalankan dari folder proyek:
    .\\venv\\Scripts\\python.exe migrate_uploads_to_db.py

File yang diunggah SETELAH storage.py baru terpasang otomatis tersimpan di database; skrip ini hanya
untuk file lama (materi, foto absensi, bukti transfer) agar ikut terlindungi.
"""
import storage

SOURCES = [
    (storage.KIND_MATERIAL, storage.UPLOAD_DIR, {"pdf", "docx"}),
    (storage.KIND_PHOTO, storage.PHOTO_DIR, set(storage.PHOTO_MEDIA_TYPES)),
    (storage.KIND_PROOF, storage.PROOF_DIR, set(storage.PHOTO_MEDIA_TYPES)),
]


def main():
    total = 0
    for kind, directory, allowed in SOURCES:
        count = 0
        for f in sorted(directory.iterdir()):
            if not f.is_file() or "." not in f.name:
                continue
            file_id, ext = f.name.rsplit(".", 1)
            if ext.lower() not in allowed:
                continue
            storage.store_in_db(kind, file_id, ext.lower(), f.read_bytes())
            count += 1
        print(f"{kind:<11}: {count} file disalin ke database")
        total += count
    print(f"Selesai. Total {total} file sudah tercadangkan.")


if __name__ == "__main__":
    main()
