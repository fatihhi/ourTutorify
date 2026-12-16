import json

# ==========================================
# KONFIGURASI SUPABASE & CREDENTIALS
# ==========================================
SUPABASE_URL = "https://cjclxwwfkeahjkqjabur.supabase.co"
SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImNqY2x4d3dma2VhaGprcWphYnVyIiwicm9sZSI6InNlcnZpY2Vfcm9sZSIsImlhdCI6MTc5MjAzOTQyNiwiZXhwIjoyMTA3NjE1NDI2fQ.t9mtaNFAF3yb28lOnaofGtwEfzLNkI9KtNN6MRAJtXo"

def get_headers():
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=representation"
    }