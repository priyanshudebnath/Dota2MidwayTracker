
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

def import_souvenir_hero_pools():
    import re

    url = (
        "https://raw.githubusercontent.com/"
        "SteamTracking/GameTracking-Dota2/master/"
        "game/dota/pak01_dir/scripts/"
        "dark_carnival_game_mode_item_pool.vdata"
    )

    response = requests.get(url, timeout=30)
    response.raise_for_status()
    content = response.text

    db = get_database()

    # Find every hero definition and its complete block.
    hero_blocks = []

    for match in re.finditer(
        r'm_sHeroName\s*=\s*"(npc_dota_hero_[^"]+)"',
        content
    ):
        hero_name = match.group(1)
        start = content.rfind("{", 0, match.start())

        depth = 0
        end = None

        for i in range(start, len(content)):
            if content[i] == "{":
                depth += 1
            elif content[i] == "}":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break

        if end is not None:
            hero_blocks.append(
                (hero_name, content[start:end])
            )

    # Load existing heroes and souvenirs from Supabase.
    heroes_result = (
        db.table("hero_catalog")
        .select("hero_id, internal_name")
        .execute()
    )

    items_result = (
        db.table("souvenir_catalog")
        .select("item_id")
        .execute()
    )

    hero_ids = {
        row["internal_name"]: row["hero_id"]
        for row in heroes_result.data
    }

    # Resolve souvenir internal names through item_catalog.
    item_result = (
        db.table("item_catalog")
        .select("item_id, internal_name")
        .execute()
    )

    souvenir_ids = {
        row["internal_name"]: row["item_id"]
        for row in item_result.data
        if row["item_id"] in {
            item["item_id"] for item in items_result.data
        }
    }

    associations = []
    missing_heroes = set()
    missing_items = set()

    pool_patterns = {
        "souvenir": r'm_Souvenirs\s*=\s*\{\s*m_vecItemNames\s*=\s*\[(.*?)\]',
        "flex": r'm_FlexSouvenirPool\s*=\s*\{\s*m_vecItemNames\s*=\s*\[(.*?)\]'
    }

    for hero_name, block in hero_blocks:
        hero_id = hero_ids.get(hero_name)

        if hero_id is None:
            missing_heroes.add(hero_name)
            continue

        for pool_type, pattern in pool_patterns.items():
            pool = re.search(pattern, block, re.DOTALL)

            if not pool:
                continue

            item_names = re.findall(
                r'"(item_dark_carnival_relic_[^"]+)"',
                pool.group(1)
            )

            for item_name in item_names:
                item_id = souvenir_ids.get(item_name)

                if item_id is None:
                    missing_items.add(item_name)
                    continue

                associations.append({
                    "item_id": item_id,
                    "hero_id": hero_id,
                    "pool_type": pool_type,
                    "source": "Valve GameTracking-Dota2"
                })

    # Remove previous imports from this same source.
    db.table("souvenir_heroes").delete().eq(
        "source", "Valve GameTracking-Dota2"
    ).execute()

    # Insert in batches.
    imported = 0

    for start in range(0, len(associations), 500):
        batch = associations[start:start + 500]

        db.table("souvenir_heroes").upsert(
            batch,
            on_conflict="item_id,hero_id"
        ).execute()

        imported += len(batch)

    return {
        "status": "success",
        "heroes_processed": len(hero_blocks),
        "associations_imported": imported,
        "missing_heroes": sorted(missing_heroes),
        "missing_souvenirs": sorted(missing_items)
    }

def check_souvenir_image_urls(limit=10):
    db = get_database()

    souvenirs = (
        db.table("souvenir_catalog")
        .select("item_id")
        .execute()
    )

    souvenir_ids = {
        row["item_id"] for row in souvenirs.data
    }

    items = (
        db.table("item_catalog")
        .select("item_id, display_name, raw_data")
        .execute()
    )

    results = []
    checked = 0

    for item in items.data:
        if item["item_id"] not in souvenir_ids:
            continue

        raw_data = item.get("raw_data") or {}
        texture = raw_data.get("texture_name", "")

        if not texture:
            continue

        slug = texture.split("/")[-1]

        if not slug.startswith("dark_carnival_relic_"):
            continue

        slug = slug.replace(
            "dark_carnival_relic_", "", 1
        )

        image_url = (
            f"https://dotatrack.com/dc/s-{slug}.webp?v=1"
        )

        checked += 1

        try:
            response = requests.get(
                image_url,
                timeout=15,
                stream=True
            )

            content_type = response.headers.get(
                "Content-Type", ""
            )

            success = (
                response.status_code == 200
                and "image" in content_type.lower()
            )

            results.append({
                "item_id": item["item_id"],
                "name": item["display_name"],
                "status": "ok" if success else "failed",
                "http_status": response.status_code,
                "image_url": image_url
            })

            response.close()

        except requests.RequestException as error:
            results.append({
                "item_id": item["item_id"],
                "name": item["display_name"],
                "status": "error",
                "error": str(error),
                "image_url": image_url
            })

        if checked >= limit:
            break

    return {
        "status": "success",
        "checked": checked,
        "working": sum(
            1 for item in results
            if item["status"] == "ok"
        ),
        "failed": sum(
            1 for item in results
            if item["status"] != "ok"
        ),
        "results": results
    }
