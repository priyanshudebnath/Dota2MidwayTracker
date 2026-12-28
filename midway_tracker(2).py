#!/usr/bin/env python3
"""
Midway Tracker
-------------
Discovers qualifying Midway of Madness matches for a Steam32 account,
imports individual match IDs, resolves item/hero names, and downloads
Valve's compressed replay metadata (.meta.bz2).

Important:
- A match is counted only when all configured Midway criteria pass.
- The metadata protobuf is preserved and wire-decoded for inspection.
- Dark Carnival's exact souvenir payload is not guessed from inventory.
  The custom payload decoder is deliberately marked exploratory until its
  actual wire schema is confirmed against a downloaded .meta file.

Install:
    python -m pip install requests

Examples:
    python midway_tracker.py --sync
    python midway_tracker.py --match 9174544221
    python midway_tracker.py --match 9174567463 --no-metadata
    python midway_tracker.py --sync --limit 100
"""

from __future__ import annotations

import argparse
import bz2
import json
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

import requests

ACCOUNT_ID_DEFAULT = 488013461
BASE = "https://api.opendota.com/api"
GAME_TRACKING_RAW = (
    "https://raw.githubusercontent.com/SteamTracking/GameTracking-Dota2/"
    "master/game/dota_addons/dark_carnival/scripts/npc/"
)
CUSTOM_IDS_URL = GAME_TRACKING_RAW + "npc_ability_ids_custom.txt"
RELICS_URL = GAME_TRACKING_RAW + "npc_items_relics.txt"
ITEMS_URL = (
    "https://raw.githubusercontent.com/odota/dotaconstants/master/build/items.json"
)
HEROES_URL = (
    "https://raw.githubusercontent.com/odota/dotaconstants/master/build/heroes.json"
)

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "MidwayTracker/0.1 (personal research tool)"})


def get_json(url: str, params: dict | None = None) -> Any:
    response = SESSION.get(url, params=params, timeout=35)
    response.raise_for_status()
    return response.json()


def get_text(url: str) -> str:
    response = SESSION.get(url, timeout=35)
    response.raise_for_status()
    return response.text


def nice_name(internal: str) -> str:
    name = internal.removeprefix("item_")
    name = name.replace("dark_carnival_", "").replace("dc_", "")
    return " ".join(part.capitalize() for part in name.split("_"))


def load_game_constants(cache_dir: Path) -> tuple[dict[int, str], dict[int, str], dict[int, str]]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    custom_file = cache_dir / "npc_ability_ids_custom.txt"
    relic_file = cache_dir / "npc_items_relics.txt"
    items_file = cache_dir / "items.json"
    heroes_file = cache_dir / "heroes.json"

    def cached_text(path: Path, url: str) -> str:
        if not path.exists():
            path.write_text(get_text(url), encoding="utf-8")
        return path.read_text(encoding="utf-8")

    custom_text = cached_text(custom_file, CUSTOM_IDS_URL)
    relic_text = cached_text(relic_file, RELICS_URL)

    if not items_file.exists():
        items_file.write_text(json.dumps(get_json(ITEMS_URL)), encoding="utf-8")
    if not heroes_file.exists():
        heroes_file.write_text(json.dumps(get_json(HEROES_URL)), encoding="utf-8")

    # GameTracking ItemAbilities section: "internal_name" "numeric_id"
    custom_items: dict[int, str] = {}
    in_items = False
    for line in custom_text.splitlines():
        if re.search(r'^\s*"ItemAbilities"\s*$', line):
            in_items = True
            continue
        if in_items and line.strip() == "}":
            break
        if in_items:
            m = re.search(r'"([^"]+)"\s+"?(-?\d+)"?', line)
            if m:
                custom_items[int(m.group(2))] = m.group(1)

    # Standard Dota item constants are keyed by internal name and contain id.
    item_data = json.loads(items_file.read_text(encoding="utf-8"))
    standard_items = {
        int(v["id"]): k
        for k, v in item_data.items()
        if isinstance(v, dict) and "id" in v
    }

    hero_data = json.loads(heroes_file.read_text(encoding="utf-8"))
    heroes = {
        int(v["id"]): v.get("localized_name", k)
        for k, v in hero_data.items()
        if isinstance(v, dict) and "id" in v
    }

    # Keep relic definition names available even if the ID mapping is missing.
    relic_names = set(re.findall(r'"(item_dark_carnival_relic_[^"]+)"', relic_text))
    for item_id, internal in custom_items.items():
        if internal in relic_names:
            pass

    return custom_items, standard_items, heroes


def resolve_item(item_id: int, custom: dict[int, str], standard: dict[int, str]) -> dict:
    if item_id == 0:
        return {"id": 0, "internal_name": None, "name": "Empty", "kind": "empty"}
    if item_id in custom:
        internal = custom[item_id]
        return {
            "id": item_id,
            "internal_name": internal,
            "name": nice_name(internal),
            "kind": "dark_carnival_custom",
        }
    if item_id in standard:
        internal = standard[item_id]
        return {
            "id": item_id,
            "internal_name": internal,
            "name": nice_name(internal),
            "kind": "standard_dota_item",
        }
    return {"id": item_id, "internal_name": None, "name": f"Unknown item ({item_id})", "kind": "unknown"}


def qualifies(match: dict) -> tuple[bool, list[str]]:
    reasons = []
    players = match.get("players") or []
    if match.get("game_mode") != 19:
        reasons.append("game_mode is not 19")
    if match.get("lobby_type") != 12:
        reasons.append("lobby_type is not 12")
    if match.get("human_players") != 4 or len(players) != 4:
        reasons.append("does not contain exactly four human players")
    if len(players) == 4 and not all(p.get("isRadiant", p.get("player_slot", 128) < 128) for p in players):
        reasons.append("not all four players are Radiant")
    if len(players) == 4 and not all(
        p.get("item_neutral") == 12422 for p in players
    ):
        reasons.append("Souvenir Activator (12422) is not present for every player")
    return not reasons, reasons


def protobuf_wire_dump(data: bytes, depth: int = 0, max_depth: int = 5) -> list[dict]:
    """Decode protobuf wire framing without assuming unknown custom message schemas."""
    fields = []
    i = 0
    while i < len(data):
        start = i
        # Read varint tag.
        tag = 0
        shift = 0
        while True:
            if i >= len(data) or shift > 63:
                raise ValueError("Invalid protobuf tag")
            b = data[i]
            i += 1
            tag |= (b & 0x7F) << shift
            if not (b & 0x80):
                break
            shift += 7

        number, wire = tag >> 3, tag & 7
        entry: dict[str, Any] = {"field": number, "wire": wire, "offset": start}

        if wire == 0:
            value = 0
            shift = 0
            while True:
                if i >= len(data) or shift > 70:
                    raise ValueError("Invalid protobuf varint")
                b = data[i]
                i += 1
                value |= (b & 0x7F) << shift
                if not (b & 0x80):
                    break
                shift += 7
            entry["value"] = value
        elif wire == 1:
            if i + 8 > len(data):
                raise ValueError("Truncated fixed64")
            entry["hex"] = data[i:i+8].hex()
            i += 8
        elif wire == 2:
            length = 0
            shift = 0
            while True:
                if i >= len(data) or shift > 70:
                    raise ValueError("Invalid length varint")
                b = data[i]
                i += 1
                length |= (b & 0x7F) << shift
                if not (b & 0x80):
                    break
                shift += 7
            if length < 0 or i + length > len(data):
                raise ValueError("Truncated length-delimited field")
            blob = data[i:i+length]
            i += length
            entry["length"] = length
            entry["hex_preview"] = blob[:96].hex()
            try:
                decoded = blob.decode("utf-8")
                if decoded and all(ch.isprintable() or ch in "\r\n\t" for ch in decoded):
                    entry["text_preview"] = decoded[:240]
            except UnicodeDecodeError:
                pass
            if depth < max_depth and blob:
                try:
                    nested = protobuf_wire_dump(blob, depth + 1, max_depth)
                    # Only retain a nested parse if it consumes as plausible fields.
                    if nested:
                        entry["nested"] = nested
                except (ValueError, RecursionError):
                    pass
        elif wire == 5:
            if i + 4 > len(data):
                raise ValueError("Truncated fixed32")
            entry["hex"] = data[i:i+4].hex()
            i += 4
        else:
            raise ValueError(f"Unsupported protobuf wire type {wire}")
        fields.append(entry)
    return fields


def fetch_metadata(match_id: int, match: dict, out_dir: Path) -> dict:
    # OpenDota's replay endpoint returns the cluster/salt needed for Valve's URL.
    replay_info = get_json(f"{BASE}/replays/{match_id}")
    cluster = replay_info.get("cluster", match.get("cluster"))
    salt = replay_info.get("replay_salt")
    if cluster is None or salt is None:
        raise RuntimeError(
            f"OpenDota replay response did not contain cluster and replay_salt: {replay_info}"
        )

    base = f"https://replay{cluster}.valve.net/570/{match_id}_{salt}.meta.bz2"
    errors = []
    compressed = None
    used_url = None
    for url in (base, base.replace("https://", "http://", 1)):
        try:
            response = SESSION.get(url, timeout=60)
            response.raise_for_status()
            compressed = response.content
            used_url = url
            break
        except requests.RequestException as exc:
            errors.append(f"{url}: {exc}")
    if compressed is None:
        raise RuntimeError("Could not download Valve metadata: " + " | ".join(errors))

    try:
        raw = bz2.decompress(compressed)
    except OSError as exc:
        raise RuntimeError(f"Downloaded metadata was not valid bzip2: {exc}") from exc

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{match_id}.meta.bz2").write_bytes(compressed)
    raw_path = out_dir / f"{match_id}.meta"
    raw_path.write_bytes(raw)

    try:
        wire = protobuf_wire_dump(raw)
        parse_error = None
    except Exception as exc:
        wire = []
        parse_error = str(exc)

    wire_path = out_dir / f"{match_id}.wire.json"
    wire_path.write_text(json.dumps(wire, indent=2), encoding="utf-8")
    return {
        "metadata_url": used_url,
        "compressed_bytes": len(compressed),
        "decompressed_bytes": len(raw),
        "raw_file": str(raw_path),
        "wire_dump_file": str(wire_path),
        "wire_parse_error": parse_error,
        "wire_dump": wire,
    }


def save_match(db_path: Path, match: dict, qualifying: bool, metadata: dict | None):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS matches (
                match_id INTEGER PRIMARY KEY,
                start_time INTEGER,
                duration INTEGER,
                game_mode INTEGER,
                lobby_type INTEGER,
                radiant_win INTEGER,
                qualifies INTEGER,
                raw_json TEXT,
                metadata_json TEXT
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS players (
                match_id INTEGER,
                account_id INTEGER,
                player_slot INTEGER,
                hero_id INTEGER,
                items_json TEXT,
                PRIMARY KEY (match_id, player_slot)
            )
        """)
        con.execute("""
            INSERT OR REPLACE INTO matches VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            match.get("match_id"), match.get("start_time"), match.get("duration"),
            match.get("game_mode"), match.get("lobby_type"),
            int(bool(match.get("radiant_win"))), int(qualifying),
            json.dumps(match), json.dumps(metadata) if metadata else None
        ))
        for p in match.get("players", []):
            items = []
            for slot in [f"item_{i}" for i in range(6)] + ["item_neutral"]:
                if p.get(slot):
                    items.append({"field": slot, "id": p[slot]})
            con.execute("""
                INSERT OR REPLACE INTO players VALUES (?, ?, ?, ?, ?)
            """, (
                match.get("match_id"), p.get("account_id"), p.get("player_slot"),
                p.get("hero_id"), json.dumps(items)
            ))


def import_one(match_id: int, args, constants):
    custom, standard, heroes = constants
    print(f"\n=== Match {match_id} ===")
    match = get_json(f"{BASE}/matches/{match_id}")
    ok, reasons = qualifies(match)
    print("Midway of Madness:", "YES" if ok else "NO")
    if reasons:
        for reason in reasons:
            print("  -", reason)
    print("Result:", "CLEAR" if ok and match.get("radiant_win") else ("LOSS" if ok else "not classified"))
    print("Duration:", f"{match.get('duration', 0)//60}:{match.get('duration', 0)%60:02d}")
    print("Players:")
    for p in match.get("players", []):
        hero = heroes.get(p.get("hero_id"), f"Hero ID {p.get('hero_id')}")
        print(f"  {p.get('personaname') or p.get('account_id') or 'Anonymous'} - {hero}")
        for field in [f"item_{i}" for i in range(6)] + ["item_neutral"]:
            item_id = p.get(field, 0)
            if item_id:
                item = resolve_item(item_id, custom, standard)
                print(f"    {field}: {item_id} | {item['internal_name'] or '?'} | {item['name']}")

    metadata = None
    if not args.no_metadata:
        try:
            metadata = fetch_metadata(match_id, match, args.output / "metadata")
            print("Valve metadata downloaded:")
            print(" ", metadata["metadata_url"])
            print(" ", metadata["decompressed_bytes"], "decompressed bytes")
            print(" ", "wire dump:", metadata["wire_dump_file"])
            print("  NOTE: souvenir fields are not yet auto-labelled; inspect the wire dump.")
        except Exception as exc:
            print("Valve metadata unavailable:", exc)
            print("This can happen when the replay has expired or OpenDota has no replay salt.")

    save_match(args.output / "midway_tracker.sqlite3", match, ok, metadata)
    report = {
        "match": match,
        "qualifies_as_midway": ok,
        "qualification_reasons": reasons,
        "metadata": {k: v for k, v in (metadata or {}).items() if k != "wire_dump"},
    }
    report_path = args.output / f"{match_id}.report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Saved:", report_path)


def discover_matches(account_id: int, limit: int) -> list[int]:
    found = []
    offset = 0
    page_size = min(100, max(1, limit))
    while len(found) < limit:
        batch = get_json(
            f"{BASE}/players/{account_id}/matches",
            params={"limit": page_size, "offset": offset}
        )
        if not batch:
            break
        found.extend(int(m["match_id"]) for m in batch if m.get("match_id"))
        offset += len(batch)
        if len(batch) < page_size:
            break
        time.sleep(0.25)
    return found[:limit]


def main():
    parser = argparse.ArgumentParser(description="Midway of Madness match and souvenir research tool")
    parser.add_argument("--account", type=int, default=ACCOUNT_ID_DEFAULT, help="Steam32 account ID")
    parser.add_argument("--match", type=int, action="append", help="Import a match ID; may be repeated")
    parser.add_argument("--sync", action="store_true", help="Discover recent matches for the account")
    parser.add_argument("--limit", type=int, default=100, help="Maximum match IDs to scan during --sync")
    parser.add_argument("--no-metadata", action="store_true", help="Skip Valve replay metadata download")
    parser.add_argument("--output", type=Path, default=Path("midway_data"), help="Output directory")
    args = parser.parse_args()

    cache = args.output / "game_data"
    constants = load_game_constants(cache)

    match_ids = list(args.match or [])
    if args.sync:
        print(f"Discovering up to {args.limit} matches for Steam32 account {args.account}...")
        match_ids.extend(discover_matches(args.account, args.limit))

    # Preserve order while removing duplicates.
    match_ids = list(dict.fromkeys(match_ids))
    if not match_ids:
        parser.error("Use --sync and/or --match MATCH_ID")

    for match_id in match_ids:
        try:
            import_one(match_id, args, constants)
        except requests.RequestException as exc:
            print(f"Match {match_id}: API/network error: {exc}", file=sys.stderr)
        except Exception as exc:
            print(f"Match {match_id}: import error: {exc}", file=sys.stderr)


if __name__ == "__main__":
    main()
