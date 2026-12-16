"""Patch main.py untuk Tahap 2 (tampilan orang tua). Jalankan SEKALI dari folder proyek:

    python patch_main_stage2.py

Yang dilakukan:
  1. Memasang router orang tua (parent.py) dan jalan pintas /orangtua.
  2. Menutup jalur PIN lama tanpa login (?student_code=...) di endpoint nilai, materi, file materi,
     tagihan, rekening, dan foto absensi. Semuanya kini khusus tutor yang login.
Cadangan disimpan sebagai main.py.bak. Aman dijalankan ulang: jika sudah dipatch, tidak berbuat apa-apa.
"""
import re
import shutil
import sys
from pathlib import Path

TARGET = Path("main.py")
if not TARGET.exists():
    sys.exit("main.py tidak ditemukan. Jalankan dari folder proyek.")

raw = TARGET.read_bytes().decode("utf-8")
crlf = "\r\n" in raw
text = raw.replace("\r\n", "\n")

if "parent_router" in text:
    sys.exit("main.py sudah dipatch sebelumnya. Tidak ada yang diubah.")


def replace_once(src: str, old: str, new: str, label: str) -> str:
    if src.count(old) != 1:
        sys.exit(f"GAGAL pada langkah '{label}': teks yang dicari ditemukan {src.count(old)} kali (seharusnya 1). "
                 "main.py Anda mungkin sudah berbeda; tidak ada yang diubah.")
    return src.replace(old, new)


def replace_n(src: str, old: str, new: str, n: int, label: str) -> str:
    if src.count(old) != n:
        sys.exit(f"GAGAL pada langkah '{label}': ditemukan {src.count(old)} kali (seharusnya {n}). Tidak ada yang diubah.")
    return src.replace(old, new)


# 1) Router orang tua + jalan pintas
text = replace_once(
    text,
    "from auth import router as auth_router\n",
    "from auth import router as auth_router\nfrom parent import router as parent_router\n",
    "import parent",
)
text = replace_once(
    text,
    "app.include_router(auth_router)\n",
    "app.include_router(auth_router)\napp.include_router(parent_router)\n",
    "include parent",
)
text = replace_once(
    text,
    '''@app.get("/")
def root():
    return RedirectResponse(url="/frontend/index.html")
''',
    '''@app.get("/")
def root():
    return RedirectResponse(url="/frontend/index.html")


@app.get("/orangtua")
def parent_page():
    return RedirectResponse(url="/frontend/parent.html")
''',
    "jalan pintas /orangtua",
)

# 2) scope_clause: hanya tutor
text = re.sub(
    r"def scope_clause\(.*?\n    return clause\n",
    '''def scope_clause(user: dict, student_id: Optional[str], params: list) -> str:
    """Batasi data ke murid milik tutor yang login. Orang tua memakai /api/parent/* (parent.py)."""
    clause = " AND s.tutor_id = %s"
    params.append(user["id"])
    if student_id:
        clause += " AND s.id = %s"
        params.append(student_id)
    return clause
''',
    text,
    count=1,
    flags=re.S,
)
if "def scope_clause(user: dict" not in text:
    sys.exit("GAGAL pada langkah 'scope_clause'. Tidak ada yang diubah.")

# 3) nilai, materi, tagihan: tanpa student_code
text = replace_n(
    text,
    '''    student_id: Optional[str] = Query(default=None),
    student_code: Optional[str] = Query(default=None),
    user: Optional[dict] = Depends(get_optional_user),
''',
    '''    student_id: Optional[str] = Query(default=None),
    user: dict = Depends(require_tutor),
''',
    3,
    "nilai/materi/tagihan",
)
text = replace_n(
    text,
    "scope_clause(user, student_id, student_code, params)",
    "scope_clause(user, student_id, params)",
    3,
    "pemanggilan scope_clause",
)

# 4) file materi dan foto absensi: hanya tutor pemilik
TUTOR_OR_PIN = '''    if user and user["role"] == "TUTOR":
        sql += " AND s.tutor_id = %s"
        params.append(user["id"])
    elif student_code:
        sql += " AND UPPER(s.student_code) = UPPER(%s)"
        params.append(student_code.strip())
    else:
        raise HTTPException(status_code=401, detail="Belum login")
'''
TUTOR_ONLY = '''    sql += " AND s.tutor_id = %s"
    params.append(user["id"])
'''
text = replace_n(text, TUTOR_OR_PIN, TUTOR_ONLY, 2, "file materi + foto absensi (isi)")
text = replace_once(
    text,
    '''    material_id: str,
    student_code: Optional[str] = Query(default=None),
    user: Optional[dict] = Depends(get_optional_user),
''',
    '''    material_id: str,
    user: dict = Depends(require_tutor),
''',
    "file materi (tanda tangan)",
)
text = replace_once(
    text,
    '''    attendance_id: str,
    student_code: Optional[str] = Query(default=None),
    user: Optional[dict] = Depends(get_optional_user),
''',
    '''    attendance_id: str,
    user: dict = Depends(require_tutor),
''',
    "foto absensi (tanda tangan)",
)
text = text.replace("# Aturan akses sama seperti daftar materi: tutor pemilik, atau PIN murid (sementara)",
                    "# Hanya tutor pemilik. Orang tua memakai /api/parent/materials/{id}/file")
text = text.replace("# Aturan akses sama seperti materi: tutor pemilik, atau PIN murid (sementara)",
                    "# Hanya tutor pemilik. Orang tua memakai /api/parent/attendances/{id}/photo")

# 5) rekening: hanya tutor sendiri
text = replace_once(
    text,
    '''    student_code: Optional[str] = Query(default=None),
    user: Optional[dict] = Depends(get_optional_user),
):
    # Tutor melihat rekeningnya sendiri; orang tua (via PIN murid) melihat rekening tutor anaknya
''',
    '''    user: dict = Depends(require_tutor),
):
    # Tutor melihat rekeningnya sendiri. Orang tua mendapat rekening tutor anaknya lewat /api/parent/*
''',
    "rekening (tanda tangan)",
)
text, n = re.subn(
    r'''    if user and user\["role"\] == "TUTOR":
        sql = f"SELECT \{cols\} FROM users WHERE id = %s;"
        params = \(user\["id"\],\)
    elif student_code:.*?    else:
        raise HTTPException\(status_code=401, detail="Belum login"\)
''',
    '''    sql = f"SELECT {cols} FROM users WHERE id = %s;"
    params = (user["id"],)
''',
    text,
    count=1,
    flags=re.S,
)
if n != 1:
    sys.exit("GAGAL pada langkah 'rekening (isi)'. Tidak ada yang diubah.")

if "student_code: Optional[str] = Query" in text or "UPPER(s.student_code) = UPPER(%s)" in text:
    sys.exit("GAGAL: masih ada sisa jalur PIN lama setelah patch. Tidak ada yang diubah.")

shutil.copyfile(TARGET, "main.py.bak")
out = text.replace("\n", "\r\n") if crlf else text
TARGET.write_bytes(out.encode("utf-8"))
print("Selesai. Cadangan: main.py.bak")
print("- Router orang tua terpasang, /orangtua aktif")
print("- Jalur PIN lama (?student_code=) sudah ditutup")
