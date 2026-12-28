
import requests
from database import get_database

HEROES_URL = (
    "https://raw.githubusercontent.com/"
    "odota/dotaconstants/master/build/heroes.json"
)

STEAM_IMAGE_BASE = (
    "https://cdn.cloudflare.steamstatic.com"
)


def import_heroes():
    response = requests.get(
        HEROES_URL,
        timeout=30
    )
    response.raise_for_status()

    heroes = response.json()

    # Support both dictionary and list formats
    if isinstance(heroes, dict):
        hero_records = heroes.values()
    elif isinstance(heroes, list):
        hero_records = heroes
    else:
        raise ValueError("Unexpected hero data format")

    db = get_database()
    rows = []

    for hero in hero_records:
        if not isinstance(hero, dict):
            continue

        image_path = hero.get("img", "")

        image_url = (
            STEAM_IMAGE_BASE + image_path
            if image_path else None
        )

        rows.append({
            "hero_id": hero["id"],
            "internal_name": hero["name"],
            "display_name": hero["localized_name"],
            "image_url": image_url
        })

    if not rows:
        raise ValueError("No hero records found")

    db.table("hero_catalog").upsert(
        rows,
        on_conflict="hero_id"
    ).execute()

    return {
        "status": "success",
        "heroes_imported": len(rows)
    }
