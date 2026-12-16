import json
import urllib.request
import urllib.error
from config import SUPABASE_URL, get_headers

# ==========================================
# FUNGSI READ (GET)
# ==========================================
def get_all_students():
    endpoint = f"{SUPABASE_URL}/rest/v1/students?select=id,full_name,grade_level,student_code,subjects(subject_name)&order=id.asc"
    
    try:
        req = urllib.request.Request(endpoint, headers=get_headers(), method="GET")
        with urllib.request.urlopen(req) as response:
            data = json.loads(response.read().decode("utf-8"))
            
            print("\n=================== DAFTAR MURID AKTIF OURTUTORIFY ===================")
            print(f"{'ID':<10} | {'Nama Murid':<22} | {'Jenjang':<15} | {'Program Kursus':<25} | {'PIN Ortu'}")
            print("-" * 85)
            
            if not data:
                print("Data murid masih kosong.")
            else:
                for item in data:
                    student_id = item.get("id", "")
                    nama = item.get("full_name", "")
                    jenjang = item.get("grade_level", "")
                    pin = item.get("student_code", "")
                    
                    sub_data = item.get("subjects")
                    subject = sub_data.get("subject_name", "-") if isinstance(sub_data, dict) else "-"
                    
                    print(f"{student_id:<10} | {nama:<22} | {jenjang:<15} | {subject:<25} | {pin}")
            print("======================================================================\n")
            
    except Exception as e:
        print(f"❌ Gagal mengambil data: {e}\n")

# ==========================================
# FUNGSI CREATE (POST)
# ==========================================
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

    endpoint = f"{SUPABASE_URL}/rest/v1/students"
    payload = {
        "id": student_id,
        "full_name": full_name,
        "grade_level": grade_level,
        "student_code": student_code,
        "subject_id": subject_id,
        "tutor_id": "tutor-001"
    }
    
    try:
        data_json = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(endpoint, data=data_json, headers=get_headers(), method="POST")
        with urllib.request.urlopen(req):
            print(f"✅ Murid baru '{full_name}' ({student_id}) berhasil ditambahkan!\n")
    except urllib.error.HTTPError as e:
        print(f"❌ [GAGAL] HTTP Error {e.code}: {e.read().decode('utf-8')}\n")
    except Exception as e:
        print(f"❌ Error: {e}\n")

# ==========================================
# FUNGSI UPDATE (PATCH)
# ==========================================
def update_student():
    print("\n--- EDIT DATA MURID ---")
    student_id = input("Masukkan ID Murid yang ingin diubah (misal: std-010): ").strip()
    
    print("\nPilih kolom yang ingin diubah:")
    print("1. Nama Lengkap")
    print("2. Jenjang Education")
    print("3. PIN Orang Tua")
    pilihan_edit = input("Pilihan (1-3): ").strip()
    
    updated_fields = {}
    if pilihan_edit == "1":
        updated_fields["full_name"] = input("Masukkan Nama Baru: ").strip()
    elif pilihan_edit == "2":
        updated_fields["grade_level"] = input("Masukkan Jenjang Baru: ").strip()
    elif pilihan_edit == "3":
        updated_fields["student_code"] = input("Masukkan PIN Baru: ").strip()
    else:
        print("Pilihan tidak valid!")
        return

    endpoint = f"{SUPABASE_URL}/rest/v1/students?id=eq.{student_id}"
    try:
        data_json = json.dumps(updated_fields).encode("utf-8")
        req = urllib.request.Request(endpoint, data=data_json, headers=get_headers(), method="PATCH")
        with urllib.request.urlopen(req):
            print(f"✅ Data murid ID '{student_id}' berhasil diperbarui!\n")
    except urllib.error.HTTPError as e:
        print(f"❌ [GAGAL] HTTP Error {e.code}: {e.read().decode('utf-8')}\n")
    except Exception as e:
        print(f"❌ Error: {e}\n")

# ==========================================
# FUNGSI DELETE (DELETE)
# ==========================================
def delete_student():
    print("\n--- HAPUS DATA MURID ---")
    student_id = input("Masukkan ID Murid yang ingin dihapus (misal: std-010): ").strip()
    konfirmasi = input(f"Apakah Anda yakin ingin menghapus '{student_id}'? (y/n): ").strip().lower()
    
    if konfirmasi != 'y':
        print("Batal menghapus data.\n")
        return

    endpoint = f"{SUPABASE_URL}/rest/v1/students?id=eq.{student_id}"
    try:
        req = urllib.request.Request(endpoint, headers=get_headers(), method="DELETE")
        with urllib.request.urlopen(req):
            print(f"🗑️ Data murid ID '{student_id}' berhasil dihapus dari database!\n")
    except urllib.error.HTTPError as e:
        print(f"❌ [GAGAL] HTTP Error {e.code}: {e.read().decode('utf-8')}\n")
    except Exception as e:
        print(f"❌ Error: {e}\n")