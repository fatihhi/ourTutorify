from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
from supabase import create_client
from config import SUPABASE_URL, SUPABASE_KEY
from database import get_all_students, create_student, update_student, delete_student

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

app = FastAPI(title="ourTutorify Backend", version="1.0")

# Mengaktifkan CORS agar komunikasi dengan frontend berjalan lancar
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount folder frontend agar file index.html bisa diakses via server lokal
app.mount("/frontend", StaticFiles(directory="frontend"), name="frontend")

# Rute utama untuk mengarahkan root URL ke dokumentasi API / docs
@app.get("/")
def root():
    return RedirectResponse(url="/docs")


# ==========================================
# PYDANTIC MODELS
# ==========================================
class StudentCreate(BaseModel):
    id: str
    tutor_id: str
    subject_id: str
    full_name: str
    grade_level: str
    student_code: str

class AttendanceCreate(BaseModel):
    student_id: str
    date: str  # Format: 'YYYY-MM-DD'
    topic: str
    notes: Optional[str] = "-"


# ==========================================
# API ENDPOINTS: STUDENTS (Untuk Frontend)
# ==========================================

@app.get("/api/students")
def api_get_students():
    try:
        response = supabase.table("students").select("*, subjects(subject_name)").execute()
        return response.data
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/api/students")
def api_create_student(student: StudentCreate):
    try:
        response = supabase.table("students").insert({
            "id": student.id,
            "tutor_id": student.tutor_id,
            "subject_id": student.subject_id,
            "full_name": student.full_name,
            "grade_level": student.grade_level,
            "student_code": student.student_code
        }).execute()
        return {"status": "success", "message": "Murid berhasil ditambahkan", "data": response.data}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.delete("/api/students/{student_id}")
def api_delete_student(student_id: str):
    try:
        response = supabase.table("students").delete().eq("id", student_id).execute()
        return {"status": "success", "message": "Murid berhasil dihapus", "data": response.data}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==========================================
# API ENDPOINTS: ATTENDANCES & REPORTS
# ==========================================

@app.post("/api/attendances")
def api_create_attendance(attendance: AttendanceCreate):
    try:
        response = supabase.table("attendances").insert({
            "student_id": attendance.student_id,
            "date": attendance.date,
            "topic": attendance.topic,
            "notes": attendance.notes
        }).execute()
        return {"status": "success", "message": "Absensi berhasil dicatat", "data": response.data}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.get("/api/attendances/{student_id}")
def api_get_student_attendances(student_id: str):
    try:
        response = supabase.table("attendances").select("*").eq("student_id", student_id).order("date", desc=True).execute()
        return {"status": "success", "data": response.data}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.get("/api/reports/summary")
def api_get_attendance_summary():
    try:
        response = supabase.table("attendances").select("id, date, topic, students(full_name, grade_level)").execute()
        return {"status": "success", "data": response.data}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))