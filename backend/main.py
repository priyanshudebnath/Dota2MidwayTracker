
import os
import secrets
import logging

from pathlib import Path
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from fastapi import FastAPI, Header, HTTPException
from database import get_database
from catalogue_importer import (
    import_heroes,
    import_items,
    import_dark_carnival_souvenirs,
    import_souvenir_hero_pools,
    import_souvenir_image_urls
)

app = FastAPI(
    title="Midway Tracker API",
    description="Dota 2 Midway of Madness tracker",
    version="0.1.0"
)

BASE_DIR = Path(__file__).resolve().parent

app.mount(
    "/static",
    StaticFiles(directory=BASE_DIR / "static"),
    name="static"
)

@app.get("/")
def homepage():
    return FileResponse(BASE_DIR / "static" / "index.html")

@app.get("/")
def home():
    return {"message": "Welcome to Midway Tracker"}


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
        db.table("matches").select(
            "match_id"
        ).limit(1).execute()

        return {
            "status": "connected",
            "message": "Supabase connection successful!",
            "database": "Supabase",
            "tables_tested": ["matches"]
        }

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Database connection failed"
        )


@app.post("/api/admin/import/heroes")
def import_hero_catalogue(
    x_admin_key: str = Header(default="")
):
    expected_key = os.getenv("ADMIN_IMPORT_KEY", "")

    if not expected_key or not secrets.compare_digest(
        x_admin_key, expected_key
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid admin key"
        )
        
    try:
        result = import_heroes()
        return result

    except Exception:
        logging.exception("Hero catalogue import failed")

        raise HTTPException(
            status_code=500,
            detail="Hero catalogue import failed. Check Render logs."
        )

@app.post("/api/admin/import/items")
def import_item_catalogue(
    x_admin_key: str = Header(default="")
):
    expected_key = os.getenv("ADMIN_IMPORT_KEY", "")

    if not expected_key or not secrets.compare_digest(
        x_admin_key, expected_key
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid admin key"
        )

    try:
        return import_items()

    except Exception:
        logging.exception("Item catalogue import failed")

        raise HTTPException(
            status_code=500,
            detail="Item catalogue import failed. Check Render logs."
        )

@app.post("/api/admin/import/souvenirs")
def import_souvenir_catalogue(
    x_admin_key: str = Header(default="")
):
    expected_key = os.getenv("ADMIN_IMPORT_KEY", "")

    if not expected_key or not secrets.compare_digest(
        x_admin_key, expected_key
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid admin key"
        )

    try:
        return import_dark_carnival_souvenirs()

    except Exception:
        logging.exception(
            "Dark Carnival souvenir import failed"
        )

        raise HTTPException(
            status_code=500,
            detail="Souvenir import failed. Check Render logs."
        )

@app.post("/api/admin/import/souvenir-heroes")
def import_souvenir_hero_catalogue(
    x_admin_key: str = Header(default="")
):
    expected_key = os.getenv("ADMIN_IMPORT_KEY", "")

    if not expected_key or not secrets.compare_digest(
        x_admin_key, expected_key
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid admin key"
        )

    try:
        return import_souvenir_hero_pools()
    except Exception:
        logging.exception("Souvenir hero import failed")
        raise HTTPException(
            status_code=500,
            detail="Souvenir hero import failed. Check Render logs."
        )


@app.post("/api/admin/import/souvenir-images")
def import_souvenir_images(
    x_admin_key: str = Header(default="")
):
    expected_key = os.getenv("ADMIN_IMPORT_KEY", "")

    if not expected_key or not secrets.compare_digest(
        x_admin_key, expected_key
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid admin key"
        )

    try:
        return import_souvenir_image_urls()
    except Exception:
        logging.exception("Souvenir image import failed")
        raise HTTPException(
            status_code=500,
            detail="Souvenir image import failed. Check Render logs."
        )

@app.get("/matches")
def matches_page():
    return FileResponse(BASE_DIR / "static" / "matches.html"
                       )

@app.get("/souvenirs")
def souvenirs_page():
    return FileResponse(BASE_DIR / "static" / "souvenirs.html"
                       )

@app.get("/heroes")
def heroes_page():
    return FileResponse(BASE_DIR / "static" / "heroes.html")


@app.get("/team")
def team_page():
    return FileResponse(BASE_DIR / "static" / "team.htm
    l")
