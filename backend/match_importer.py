
import os
import time
import requests

from database import get_database


OPENDOTA_URL = "https://api.opendota.com/api"
ACTIVATOR_ID = 12422
MATCH_LIMIT = 100


def has_activator(player):
    inventory_slots = [
        "item_0", "item_1", "item_2",
        "item_3", "item_4", "item_5",
        "backpack_0", "backpack_1", "backpack_2",
        "stash_0", "stash_1", "stash_2",
        "stash_3", "stash_4", "stash_5",
        "item_neutral"
    ]

    for slot in inventory_slots:
        try:
            if int(player.get(slot) or 0) == ACTIVATOR_ID:
                return True
        except (TypeError, ValueError):
            continue

    return False


def qualifies_as_midway(match):
    players = match.get("players") or []

    if match.get("game_mode") != 19:
        return False

    if match.get("lobby_type") != 12:
        return False

    if match.get("human_players") != 4:
        return False

    # Exactly four players, all on Radiant.
    if len(players) != 4:
        return False

    if any(
        player.get("player_slot") is None
        or player["player_slot"] >= 128
        for player in players
    ):
        return False

    # Every player must carry the souvenir activator.
    if not all(has_activator(player) for player in players):
        return False

    return True


def import_midway_matches():
    db = get_database()

    account_id = os.getenv("STEAM32_ID")

    if not account_id:
        raise RuntimeError("STEAM32_ID is not configured")

    headers = {"Accept": "application/json"}

    params = {
    "limit": MATCH_LIMIT,
    "significant": 0 
    }

    api_key = os.getenv("OPENDOTA_API_KEY")

    if api_key:
        params["api_key"] = api_key

    # Fetch recent matches for the configured player.
    response = requests.get(
        f"{OPENDOTA_URL}/players/{account_id}/matches",
        params=params,
        headers=headers,
        timeout=30
    )
    response.raise_for_status()

    recent_matches = response.json()

    # Only inspect possible Midway matches.
    candidates = [
        match for match in recent_matches
        if match.get("game_mode") == 19
        and match.get("lobby_type") == 12
    ]

    processed = 0
    qualifying = 0
    clears = 0

    for candidate in candidates:
        match_id = candidate["match_id"]

        detail_response = requests.get(
            f"{OPENDOTA_URL}/matches/{match_id}",
            params={"api_key": api_key} if api_key else {},
            headers=headers,
            timeout=30
        )
        detail_response.raise_for_status()

        match = detail_response.json()
        processed += 1

        if not qualifies_as_midway(match):
            time.sleep(0.25)
            continue

        radiant_win = bool(match.get("radiant_win"))

        match_row = {
            "match_id": match_id,
            "start_time": match.get("start_time"),
            "duration": match.get("duration"),
            "game_mode": match.get("game_mode"),
            "lobby_type": match.get("lobby_type"),
            "human_players": match.get("human_players"),
            "radiant_win": radiant_win,
            "qualifies_as_midway": True,
            "is_clear": radiant_win,
            "raw_data": match
        }

        db.table("matches").upsert(
            match_row,
            on_conflict="match_id"
        ).execute()

        player_rows = []

        for player in match["players"]:
            player_slot = player["player_slot"]
            team_number = 0 if player_slot < 128 else 1

            inventory = {
                key: player.get(key)
                for key in [
                    "item_0", "item_1", "item_2",
                    "item_3", "item_4", "item_5",
                    "backpack_0", "backpack_1",
                    "backpack_2", "item_neutral"
                ]
            }

            player_rows.append({
                "match_id": match_id,
                "player_slot": player_slot,
                "account_id": player.get("account_id"),
                "hero_id": player.get("hero_id"),
                "team_number": team_number,
                "team_slot": player_slot % 128,
                "player_win": (
                    radiant_win if team_number == 0
                    else not radiant_win
                ),
                "has_activator": has_activator(player),
                "inventory": inventory
            })

        db.table("match_players").upsert(
            player_rows,
            on_conflict="match_id,player_slot"
        ).execute()

        qualifying += 1

        if radiant_win:
            clears += 1

        time.sleep(0.25)

    mode_lobby_counts = {}

    for row in recent_matches:
        key = f"{row.get('game_mode')}|{row.get('lobby_type')}"
        mode_lobby_counts[key] = mode_lobby_counts.get(key, 0) + 1

    return {
        "status": "success",
        "recent_matches_found": len(recent_matches),
        "mode_lobby_counts": mode_lobby_counts,
        "candidates_checked": processed,
        "qualifying_runs": qualifying,
        "clears": clears,
        "sample_matches": [
            {
                "match_id": row.get("match_id"),
                "game_mode": row.get("game_mode"),
                "lobby_type": row.get("lobby_type")
            }
            for row in recent_matches[:10]
        ]
    }
