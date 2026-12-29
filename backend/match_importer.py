
import os
import time
import requests

from database import get_database


STEAM_API = "https://api.steampowered.com/IDOTA2Match_570"
ACTIVATOR_ID = 12422
PAGE_SIZE = 100
MAX_PAGES = 10


def has_activator(player):
    inventory_slots = [
        "item_0", "item_1", "item_2",
        "item_3", "item_4", "item_5",
        "backpack_0", "backpack_1",
        "backpack_2", "item_neutral"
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

    if len(players) != 4:
        return False

    # All four players must be on Radiant.
    if any(
        player.get("player_slot") is None
        or player["player_slot"] >= 128
        for player in players
    ):
        return False

    # Every player must carry the activator.
    if not all(has_activator(player) for player in players):
        return False

    return True


def steam_get(session, endpoint, params):
    url = f"{STEAM_API}/{endpoint}/v1/"

    for attempt in range(3):
        response = session.get(
            url,
            params=params,
            timeout=30
        )

        if response.status_code in (429, 500, 502, 503, 504):
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue

        response.raise_for_status()

        return response.json().get("result", {})

    raise RuntimeError("Steam API request failed after retries")


def fetch_player_history(session, api_key, account_id):
    all_matches = []
    cursor = None
    pages = 0

    while pages < MAX_PAGES:
        params = {
            "key": api_key,
            "account_id": account_id,
            "matches_requested": PAGE_SIZE
        }

        if cursor is not None:
            params["start_at_match_id"] = cursor

        result = steam_get(
            session,
            "GetMatchHistory",
            params
        )

        matches = result.get("matches") or []

        if not matches:
            break

        all_matches.extend(matches)
        pages += 1

        if len(matches) < PAGE_SIZE:
            break

        remaining = result.get("results_remaining")

        if remaining is not None and remaining <= 0:
            break

        last_match_id = matches[-1].get("match_id")

        if not last_match_id:
            break

        cursor = int(last_match_id) - 1

        time.sleep(0.2)

    return all_matches, pages


def fetch_sequence_match(
    session,
    api_key,
    sequence_number,
    expected_match_id
):
    result = steam_get(
        session,
        "GetMatchHistoryBySequenceNum",
        {
            "key": api_key,
            "start_at_match_seq_num": sequence_number,
            "matches_requested": 1
        }
    )

    matches = result.get("matches") or []

    for match in matches:
        if int(match.get("match_id") or 0) == int(expected_match_id):
            return match

    return None


def import_midway_matches():
    db = get_database()

    api_key = os.getenv("STEAM_API_KEY")
    account_id = os.getenv("STEAM32_ID")

    if not api_key:
        raise RuntimeError("STEAM_API_KEY is not configured")

    if not account_id:
        raise RuntimeError("STEAM32_ID is not configured")

    account_id = int(account_id)

    session = requests.Session()
    session.headers.update({
        "Accept": "application/json"
    })

    # Fetch the available pages from Steam.
    history, pages = fetch_player_history(
        session,
        api_key,
        account_id
    )

    # Only lobby 12 records need detailed inspection.
    candidates = [
        match for match in history
        if match.get("lobby_type") == 12
        and match.get("match_seq_num") is not None
    ]

    # Check which candidates are already in Supabase.
    candidate_ids = [
        int(match["match_id"])
        for match in candidates
    ]

    existing_ids = set()

    if candidate_ids:
        existing_rows = (
            db.table("matches")
            .select("match_id")
            .in_("match_id", candidate_ids)
            .execute()
            .data or []
        )

        existing_ids = {
            int(row["match_id"])
            for row in existing_rows
        }

    new_candidates = [
        match for match in candidates
        if int(match["match_id"]) not in existing_ids
    ]

    processed = 0
    qualifying = 0
    clears = 0
    skipped_not_yours = 0
    skipped_not_qualifying = 0
    missing_details = 0
    failed_matches = []

    for candidate in new_candidates:
        match_id = int(candidate["match_id"])
        sequence_number = int(candidate["match_seq_num"])

        try:
            match = fetch_sequence_match(
                session,
                api_key,
                sequence_number,
                match_id
            )

            if not match:
                missing_details += 1
                continue

            processed += 1

            players = match.get("players") or []

            # Confirm that this match really belongs to the account.
            belongs_to_account = any(
                int(player.get("account_id") or 0) == account_id
                for player in players
            )

            if not belongs_to_account:
                skipped_not_yours += 1
                continue

            if not qualifies_as_midway(match):
                skipped_not_qualifying += 1
                continue

            radiant_win = match.get("radiant_win")

            match_row = {
                "match_id": match_id,
                "start_time": match.get("start_time"),
                "duration": match.get("duration"),
                "game_mode": match.get("game_mode"),
                "lobby_type": match.get("lobby_type"),
                "human_players": len(players),
                "radiant_win": radiant_win,
                "qualifies_as_midway": True,
                "is_clear": bool(radiant_win),
                "raw_data": match
            }

            # Save the match.
            db.table("matches").upsert(
                match_row,
                on_conflict="match_id"
            ).execute()

            player_rows = []

            for player in players:
                player_slot = int(player["player_slot"])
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
                        bool(radiant_win)
                        if team_number == 0
                        else not bool(radiant_win)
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

        except Exception as error:
            failed_matches.append({
                "match_id": match_id,
                "error": str(error)[:300]
            })

        time.sleep(0.25)

    return {
        "status": "success",
        "history_pages": pages,
        "history_matches_found": len(history),
        "lobby_12_candidates": len(candidates),
        "already_imported": len(existing_ids),
        "new_candidates": len(new_candidates),
        "details_processed": processed,
        "qualifying_runs_imported": qualifying,
        "successful_clears_imported": clears,
        "skipped_not_yours": skipped_not_yours,
        "skipped_not_qualifying": skipped_not_qualifying,
        "missing_details": missing_details,
        "failed_count": len(failed_matches),
        "failed_matches": failed_matches[:10]
    }
