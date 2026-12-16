"""Patch Tahap 3: tagihan terlambat otomatis + konfirmasi transfer dari orang tua.
Jalankan SEKALI dari folder proyek (yang berisi main.py dan folder frontend/):

    python patch_stage3.py

Mengubah main.py, frontend/manage.js, dan frontend/index.html. Cadangan: *.bak3.
Semua perubahan diperiksa dulu; kalau ada satu saja yang tidak cocok, tidak ada file yang diubah.
"""
import re
import shutil
import sys
from pathlib import Path

FILES = {
    "main": Path("main.py"),
    "manage": Path("frontend/manage.js"),
    "index": Path("frontend/index.html"),
}
for key, path in FILES.items():
    if not path.exists():
        sys.exit(f"{path} tidak ditemukan. Jalankan dari folder proyek.")

raw, text, crlf = {}, {}, {}
for key, path in FILES.items():
    raw[key] = path.read_bytes().decode("utf-8")
    crlf[key] = "\r\n" in raw[key]
    text[key] = raw[key].replace("\r\n", "\n")

if "effective_status" in text["main"]:
    sys.exit("Sudah dipatch sebelumnya. Tidak ada yang diubah.")


def once(key: str, old: str, new: str, label: str) -> None:
    n = text[key].count(old)
    if n != 1:
        sys.exit(f"GAGAL di '{label}': teks yang dicari ditemukan {n} kali (seharusnya 1). Tidak ada file yang diubah.")
    text[key] = text[key].replace(old, new)


# ---------- main.py ----------
once("main",
     "from database import create_student_record, get_db_connection\n",
     "from database import create_student_record, get_db_connection\nfrom payment_rules import effective_status\n",
     "main: import")

once("main",
     "            p.payment_status,\n            p.payment_date\n        FROM payments p\n",
     "            p.payment_status,\n            p.payment_date,\n            p.parent_claimed_at\n        FROM payments p\n",
     "main: kolom klaim")

once("main",
     '    sql += " ORDER BY p.created_at DESC;"\n    return run_list_query(sql, params)\n',
     '    sql += " ORDER BY p.created_at DESC;"\n'
     '    result = run_list_query(sql, params)\n'
     '    for p in result["data"]:  # PENDING yang lewat jatuh tempo tampil sebagai OVERDUE (lihat payment_rules.py)\n'
     '        p["payment_status"] = effective_status(p["payment_status"], p["billing_month"])\n'
     '    return result\n',
     "main: status terlambat")

once("main",
     "                    SET payment_status = %s, payment_date = %s\n",
     "                    SET payment_status = %s, payment_date = %s, parent_claimed_at = NULL\n",
     "main: reset klaim saat status berubah")

# ---------- manage.js ----------
once("manage",
     'summary.textContent = visible.length ? `Belum dibayar: ${rupiah(unpaid)} (dari ${visible.length} tagihan)` : "";',
     'summary.textContent = visible.length\n'
     '      ? `Belum dibayar: ${rupiah(unpaid)} (dari ${visible.length} tagihan)` +\n'
     '        (visible.some((p) => p.payment_status === "OVERDUE")\n'
     '          ? ` • ${visible.filter((p) => p.payment_status === "OVERDUE").length} terlambat` : "")\n'
     '      : "";',
     "manage: ringkasan terlambat")

once("manage",
     '<div class="small">${esc(rupiah(p.amount))} • <span class="${info.cls} fw-medium">${info.text}</span>${paidOn}</div>',
     '<div class="small">${esc(rupiah(p.amount))} • <span class="${info.cls} fw-medium">${info.text}</span>${paidOn}</div>\n'
     '            ${p.payment_status !== "PAID" && p.parent_claimed_at\n'
     '              ? `<div class="small text-primary mt-1">Orang tua mengabari sudah transfer (${esc(String(p.parent_claimed_at).slice(0, 10))}). Cek rekening, lalu tandai lunas.</div>` : ""}',
     "manage: penanda klaim")

once("manage",
     "Tutor mencatat tagihan dan menandai lunas setelah pembayaran diterima. Orang tua melihat tagihan dan rekening tujuan.",
     "Tutor mencatat tagihan dan menandai lunas setelah pembayaran diterima. Orang tua melihat tagihan dan rekening tujuan, "
     "lalu bisa memberi tahu bahwa mereka sudah transfer. Anda tetap yang memastikan dan menandai lunas.",
     "manage: teks penjelasan")

# ---------- index.html: banner yang tadinya menjanjikan hal yang belum ada ----------
new_banner = ("<strong>Tagihan terlambat:</strong> tagihan yang belum lunas otomatis berstatus "
              "<strong>terlambat</strong> mulai awal bulan berikutnya setelah bulan tagihan. "
              "Orang tua melihat peringatannya di halaman mereka.")
text["index"], n = re.subn(r"<strong>Pengingat Jatuh Tempo.*?untuk orang tua\.", new_banner, text["index"], count=1, flags=re.S)
if n != 1:
    sys.exit("GAGAL di 'index: banner'. Tidak ada file yang diubah.")

# ---------- tulis ----------
for key, path in FILES.items():
    shutil.copyfile(path, str(path) + ".bak3")
    out = text[key].replace("\n", "\r\n") if crlf[key] else text[key]
    path.write_bytes(out.encode("utf-8"))
print("Selesai. Cadangan: main.py.bak3, frontend/manage.js.bak3, frontend/index.html.bak3")
