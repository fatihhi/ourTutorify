# ourTutorify

Ruang kerja tutor privat untuk mencatat murid, absensi, nilai, materi, dan tagihan, dengan halaman baca-saja
bagi orang tua untuk memantau perkembangan anaknya. Tugas mata kuliah Pemrograman Web Lanjut.

## Fitur

**Tutor (login email + password)**
- Kelola murid, catat absensi (hadir/izin/tidak hadir) beserta foto bukti les
- Rekap absensi bulanan per murid dengan grafik 12 bulan
- Input nilai berbobot dan grafik perkembangan
- Bagikan materi (unggah PDF/DOCX atau tautan)
- Catat tagihan, rekening tujuan, tandai lunas; tagihan yang lewat jatuh tempo otomatis berstatus *terlambat*
- Lihat bukti transfer yang dikirim orang tua

**Orang tua (masuk dengan PIN murid, hanya baca)** di `/orangtua`
- Kehadiran, riwayat les, grafik nilai, materi, tagihan
- Tombol "Saya sudah transfer" dengan foto bukti opsional
- Sesi terpisah dari tutor, batas percobaan PIN salah, dan hanya bisa melihat anaknya sendiri

## Teknologi
FastAPI (Python), PostgreSQL (psycopg2), JWT di cookie httponly + bcrypt, Bootstrap 5, Chart.js.

## Menjalankan di komputer sendiri

1. Clone repo lalu masuk ke foldernya.
2. Buat dan aktifkan virtual environment:
   ```
   python -m venv venv
   venv\Scripts\activate
   ```
3. Pasang dependensi:
   ```
   pip install -r requirements.txt
   ```
4. Salin `.env.example` menjadi `.env`, lalu isi `DATABASE_URL` dan `JWT_SECRET`.
5. Jalankan server dari folder proyek:
   ```
   uvicorn main:app --reload
   ```
6. Buka:
   - Tutor: http://127.0.0.1:8000/frontend/index.html (daftar akun tutor lewat tombol Login / Signup)
   - Orang tua: http://127.0.0.1:8000/orangtua

Tabel database yang dibutuhkan: `users`, `students`, `subjects`, `grades`, `sessions`, `attendances`,
`materials`, `payments` (beberapa kolom tambahan dibuat otomatis saat server pertama kali menyala).
Skrip SQL pembuat tabel belum disertakan di repo ini.

## Data contoh
`python seed_dummy_data.py` (pratinjau) dan `python seed_dummy_data.py --apply` mengisi nilai dan tagihan contoh
untuk semua murid. Hapus dengan `python seed_dummy_data.py --remove --apply`.

## Keamanan
- Rahasia ada di `.env` (tidak ikut repo). Foto dan berkas unggahan disimpan di `uploads/` (tidak ikut repo).
- Password di-hash dengan bcrypt; sesi memakai cookie httponly.
