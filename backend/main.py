from fastapi import FastAPI
from database import get_database

app = FastAPI(
    title="Midway Tracker API",
    description="Dota 2 Midway of Madness tracker",
    version="0.1.0"
)

@app.get("/")
def home():
    return {
        "message": "Welcome to Midway Tracker"
    }

@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "message": "Midway Tracker API is running!"
    }

@app.get("/api/database-check")
def database_check():
    try:
        db = get_database()

        result = (
            db.table("matches")
            .select("match_id")
            .limit(1)
            .execute()
        )

        return {
            "status": "connected",
            "message": "Supabase connection successful!",
            "database": "Supabase",
            "tables_tested": ["matches"]
        }

    except Exception as error:
        return {
            "status": "error",
            "message": "Database connection failed",
            "error": str(error)
        }
