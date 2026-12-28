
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

ITEMS_URL = (
    "https://raw.githubusercontent.com/"
    "odota/dotaconstants/master/build/items.json"
)

def import_items():
    response = requests.get(
        ITEMS_URL,
        timeout=60
    )
    response.raise_for_status()

    items = response.json()
    db = get_database()

    rows = []

    for internal_name, item in items.items():
        if not isinstance(item, dict):
            continue

        item_id = item.get("id")

        if item_id is None:
            continue

        image_path = item.get("img", "")

        image_url = (
            STEAM_IMAGE_BASE + image_path
            if image_path else None
        )

        rows.append({
            "item_id": item_id,
            "internal_name": internal_name,
            "display_name": item.get(
                "dname", internal_name
            ),
            "category": item.get("qual", "other"),
            "description": item.get("lore", ""),
            "image_url": image_url,
            "is_custom": False,
            "source": "OpenDota dotaconstants",
            "raw_data": item
        })

    if not rows:
        raise ValueError("No item records found")

    db.table("item_catalog").upsert(
        rows,
        on_conflict="item_id"
    ).execute()

    return {
        "status": "success",
        "items_imported": len(rows)
    }
