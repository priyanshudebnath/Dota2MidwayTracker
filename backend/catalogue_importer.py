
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

import vdf

GAME_DATA_BASE = (
    "https://raw.githubusercontent.com/"
    "SteamTracking/GameTracking-Dota2/master/"
    "game/dota_addons/dark_carnival/"
)

RELICS_URL = (
    GAME_DATA_BASE +
    "scripts/npc/npc_items_relics.txt"
)

ABILITY_IDS_URL = (
    GAME_DATA_BASE +
    "scripts/npc/npc_ability_ids_custom.txt"
)

LOCALIZATION_URL = (
    GAME_DATA_BASE +
    "resource/addon_english.txt"
)


def fetch_vdf(url):
    response = requests.get(url, timeout=60)
    response.raise_for_status()

    return vdf.loads(response.text)


def import_dark_carnival_souvenirs():

    relic_data = fetch_vdf(RELICS_URL)
    ability_data = fetch_vdf(ABILITY_IDS_URL)
    localization_data = fetch_vdf(LOCALIZATION_URL)

    relics = relic_data.get("DOTAAbilities", {})

    ability_root = ability_data.get(
        "DOTAAbilityIDs", {}
    )

    item_ids = (
        ability_root
        .get("ItemAbilities", {})
        .get("Locked", {})
    )

    tokens = (
        localization_data
        .get("lang", {})
        .get("Tokens", {})
    )

    db = get_database()

    item_rows = []
    souvenir_rows = []
    missing_ids = []

    for internal_name, definition in relics.items():

        if not internal_name.startswith(
            "item_dark_carnival_relic_"
        ):
            continue

        item_id = item_ids.get(internal_name)

        if item_id is None:
            missing_ids.append(internal_name)
            continue

        item_id = int(item_id)

        name_key = (
            "DOTA_Tooltip_Ability_" + internal_name
        )

        description_key = name_key + "_Description"

        display_name = tokens.get(
            name_key,
            internal_name
        )

        description = tokens.get(
            description_key,
            ""
        )

        texture_name = definition.get(
            "AbilityTextureName"
        )

        item_rows.append({
            "item_id": item_id,
            "internal_name": internal_name,
            "display_name": display_name,
            "category": "dark_carnival_souvenir",
            "description": description,
            "is_custom": True,
            "source": "Valve GameTracking-Dota2",
            "raw_data": {
                "definition": definition,
                "texture_name": texture_name
            }
        })

        souvenir_rows.append({
            "item_id": item_id,
            "souvenir_type": "relic",
            "description": description
        })

    if not item_rows:
        raise ValueError(
            "No Dark Carnival souvenirs found"
        )

    # Insert parent records first because souvenir_catalog
    # references item_catalog.
    db.table("item_catalog").upsert(
        item_rows,
        on_conflict="item_id"
    ).execute()

    db.table("souvenir_catalog").upsert(
        souvenir_rows,
        on_conflict="item_id"
    ).execute()

    return {
        "status": "success",
        "souvenirs_imported": len(souvenir_rows),
        "missing_item_ids": len(missing_ids),
        "missing_id_names": missing_ids
    }
