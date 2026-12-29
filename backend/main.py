
import os
import secrets
import logging

from pathlib import Path
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi import Body

from fastapi import FastAPI, Header, HTTPException
from database import get_database
import requests
import bz2

from catalogue_importer import (
    import_heroes,
    import_items,
    import_dark_carnival_souvenirs,
    import_souvenir_hero_pools,
    import_souvenir_image_urls
)
from match_importer import import_midway_matches
from datetime import datetime, timezone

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
    return FileResponse(BASE_DIR / "static" / "team.html")

@app.get("/api/heroes")
def get_heroes():
    db = get_database()

    heroes = db.table("hero_catalog").select(
        "hero_id, internal_name, display_name, image_url"
    ).order(
        "display_name"
    ).execute()

    return {
        "total": len(heroes.data or []),
        "heroes": heroes.data or []
    }
    
@app.get("/api/items")
def get_items():
    db = get_database()

    items = db.table("item_catalog").select(
        "item_id, internal_name, display_name, category, image_url"
    ).order(
        "display_name"
    ).execute()

    return {
        "total": len(items.data or []),
        "items": items.data or []
    }

@app.get("/api/souvenirs")
def get_souvenirs():
    db = get_database()

    souvenirs = db.table("souvenir_catalog").select(
        "item_id,souvenir_type,rarity,description,unlock_information"
    ).execute().data

    items = db.table("item_catalog").select(
        "item_id,internal_name,display_name,image_url"
    ).execute().data

    associations = db.table("souvenir_heroes").select(
        "item_id,hero_id,pool_type"
    ).execute().data

    heroes = db.table("hero_catalog").select(
        "hero_id,display_name,image_url"
    ).execute().data

    item_map = {item["item_id"]: item for item in items}
    hero_map = {hero["hero_id"]: hero for hero in heroes}

    result = []

    for souvenir in souvenirs:
        item = item_map.get(souvenir["item_id"], {})

        related_heroes = []

        for association in associations:
            if association["item_id"] == souvenir["item_id"]:
                hero = hero_map.get(association["hero_id"])

                if hero:
                    related_heroes.append({
                        **hero,
                        "pool_type": association["pool_type"]
                    })

        result.append({
            **souvenir,
            "internal_name": item.get("internal_name"),
            "display_name": item.get("display_name"),
            "image_url": item.get("image_url"),
            "heroes": related_heroes
        })

    return {
        "total": len(result),
        "souvenirs": result
    }

@app.get("/api/collection")
def get_collection():
    db = get_database()

    records = db.table("souvenir_collection").select(
        "item_id,collected,collected_at"
    ).execute().data

    collected_ids = [
        record["item_id"]
        for record in records
        if record["collected"]
    ]

    return {
        "total": len(records),
        "collected": len(collected_ids),
        "missing": len(records) - len(collected_ids),
        "collected_ids": collected_ids
 
    }

@app.post("/api/collection/{item_id}")
def update_collection(item_id: int, collected: bool = Body(..., embed=True)):
    db = get_database()

    existing = db.table("souvenir_collection").select(
        "item_id"
    ).eq("item_id", item_id).execute().data

    if not existing:
        raise HTTPException(status_code=404, detail="Souvenir not found")

    db.table("souvenir_collection").update({
        "collected": collected,
        "collected_at": datetime.now(timezone.utc).isoformat() if collected else None,
        "updated_at": datetime.now(timezone.utc).isoformat()
    }).eq("item_id", item_id).execute()

    return {
        "status": "success",
        "item_id": item_id,
        "collected": collected
    }

@app.get("/api/dashboard")
def get_dashboard():
    db = get_database()

    matches = db.table("matches").select(
        "match_id,is_clear"
    ).eq("qualifies_as_midway", True).execute().data

    total_runs = len(matches)
    clears = sum(1 for match in matches if match["is_clear"])

    return {
        "total_runs": total_runs,
        "clears": clears
 
    }

@app.get("/api/matches")
def get_midway_matches():
    db = get_database()

    matches = db.table("matches").select(
        "*"
    ).eq(
        "qualifies_as_midway", True
    ).order(
        "start_time", desc=True
    ).execute().data or []

    if not matches:
        return {
            "total": 0,
            "matches": []
        }

    match_ids = [
        match["match_id"]
        for match in matches
    ]

    players = db.table("match_players").select(
        "*"
    ).in_(
        "match_id", match_ids
    ).execute().data or []

    players_by_match = {}

    for player in players:
        match_id = player["match_id"]

        if match_id not in players_by_match:
            players_by_match[match_id] = []

        players_by_match[match_id].append(player)

    for match in matches:
        match["players"] = players_by_match.get(
            match["match_id"], []
        )

    return {
        "total": len(matches),
        "matches": matches
    }

@app.post("/api/admin/sync-matches")
def sync_midway_matches(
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
        return import_midway_matches()

    except Exception:
        logging.exception("Midway match sync failed")

        raise HTTPException(
            status_code=500,
            detail="Match sync failed. Check Render logs."
        )
@app.get("/api/admin/test-steam-history")
def test_steam_history(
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

    response = requests.get(
        "https://api.steampowered.com/IDOTA2Match_570/GetMatchHistory/v1/",
        params={
            "key": os.getenv("STEAM_API_KEY"),
            "account_id": os.getenv("STEAM32_ID"),
            "matches_requested": 500
        },
        timeout=30
    )

    response.raise_for_status()

    result = response.json().get("result", {})
    matches = result.get("matches", [])

    return {
        "status": "success",
        "total_results": result.get("total_results"),
        "matches_returned": len(matches),
        "midway_candidates": sum(
            1 for m in matches
            if m.get("lobby_type") == 12
        ),
        "matches": [
            {
                "match_id": m.get("match_id"),
                "match_seq_num": m.get("match_seq_num"),
                "lobby_type": m.get("lobby_type")
            }
            for m in matches
        ]
    }

@app.get("/api/admin/test-steam-sequence")
def test_steam_sequence(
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

    response = requests.get(
        "https://api.steampowered.com/IDOTA2Match_570/GetMatchHistoryBySequenceNum/v1/",
        params={
            "key": os.getenv("STEAM_API_KEY"),
            "start_at_match_seq_num": 7590875933,
            "matches_requested": 10
        },
        timeout=30
    )

    response.raise_for_status()

    result = response.json().get("result", {})
    matches = result.get("matches", [])

    if not matches:
        return {
            "status": "success",
            "matches_returned": 0
        }

    account_id = int(os.getenv("STEAM32_ID"))

    return {
        "status": "success",
        "matches_returned": len(matches),
        "matches": [
            {
                "match_id": match.get("match_id"),
                "match_seq_num": match.get("match_seq_num"),
                "game_mode": match.get("game_mode"),
                "lobby_type": match.get("lobby_type"),
                "player_count": len(match.get("players", [])),
                "contains_your_account": any(
                    p.get("account_id") == account_id
                    for p in match.get("players", [])
                ),
                "all_players_have_activator": all(
                    p.get("item_neutral") == 12422
                    for p in match.get("players", [])
                )
            }
            for match in matches
        ]
    }
@app.get("/api/admin/test-steam-details")
def test_steam_details(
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

    response = requests.get(
        "https://api.steampowered.com/IDOTA2Match_570/GetMatchDetails/v1/",
        params={
            "key": os.getenv("STEAM_API_KEY"),
            "match_id": 9174567463
        },
        timeout=30
    )

    response.raise_for_status()

    data = response.json().get("result", {})
    players = data.get("players", [])

    return {
        "status": "success",
        "match_id": data.get("match_id"),
        "game_mode": data.get("game_mode"),
        "lobby_type": data.get("lobby_type"),
        "radiant_win": data.get("radiant_win"),
        "player_count": len(players),
        "players": [
            {
                "account_id": p.get("account_id"),
                "player_slot": p.get("player_slot"),
                "hero_id": p.get("hero_id"),
                "item_neutral": p.get("item_neutral")
            }
            for p in players
        ]
    }
@app.get("/api/admin/test-steam-history-page")
def test_steam_history_page(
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

    response = requests.get(
        "https://api.steampowered.com/IDOTA2Match_570/GetMatchHistory/v1/",
        params={
            "key": os.getenv("STEAM_API_KEY"),
            "account_id": os.getenv("STEAM32_ID"),
            "start_at_match_id": 9040166741,
            "matches_requested": 100
        },
        timeout=30
    )

    response.raise_for_status()

    result = response.json().get("result", {})
    matches = result.get("matches", [])

    return {
        "status": "success",
        "total_results": result.get("total_results"),
        "results_remaining": result.get("results_remaining"),
        "matches_returned": len(matches),
        "first_match": (
            matches[0].get("match_id") if matches else None
        ),
        "last_match": (
            matches[-1].get("match_id") if matches else None
        ),
        "matches": [
            {
                "match_id": m.get("match_id"),
                "match_seq_num": m.get("match_seq_num"),
                "lobby_type": m.get("lobby_type")
            }
            for m in matches[:10]
        ]
    }


@app.get("/api/admin/test-replay-metadata")
def test_replay_metadata(
    match_id: int,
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
        db = get_database()

        match_result = db.table("matches").select(
            "match_id, raw_data"
        ).eq(
            "match_id", match_id
        ).execute()

        if not match_result.data:
            raise ValueError("Match not found in database")

        replay_response = requests.get(
            "https://api.opendota.com/api/replays",
            params={"match_id": match_id},
            timeout=30
        )

        replay_response.raise_for_status()
        replay_data = replay_response.json()

        if not replay_data:
            raise ValueError(
                "OpenDota returned no replay information"
            )

        replay_info = (
            replay_data[0]
            if isinstance(replay_data, list)
            else replay_data
        )

        cluster = replay_info.get("cluster")
        salt = replay_info.get("replay_salt")

        if cluster is None or salt is None:
            return {
                "status": "failed",
                "stage": "replay_information",
                "replay_response": replay_info
            }

        url = (
            f"https://replay{cluster}.valve.net/570/"
            f"{match_id}_{salt}.meta.bz2"
        )

        response = requests.get(url, timeout=60)

        if not response.ok:
            return {
                "status": "failed",
                "stage": "metadata_download",
                "http_status": response.status_code,
                "metadata_url": url
            }

        raw = bz2.decompress(response.content)

        return {
            "status": "success",
            "match_id": match_id,
            "cluster": cluster,
            "compressed_bytes": len(response.content),
            "decompressed_bytes": len(raw),
            "metadata_hex_preview": raw[:128].hex()
        }

    except Exception as exc:
        logging.exception("Replay metadata test failed")

        return {
            "status": "failed",
            "error_type": type(exc).__name__,
            "error": str(exc)
        }
