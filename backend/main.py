
from fastapi import FastAPI

app = FastAPI(
    title="Midway Tracker API",
    description="Dota 2 Midway of Madness tracker",
    version="0.1.0"
)

@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "message": "Midway Tracker API is running!"
    }

@app.get("/")
def home():
    return {"message": "Welcome to Midway Tracker"}
  
