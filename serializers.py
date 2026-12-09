"""
資料庫的列 → 回給前端的 JSON（小駝峰命名、日期用 ISO 格式）。

★ Flask 預設會把 date 轉成「Sun, 20 Dec 2026 00:00:00 GMT」這種格式，前端很難用，
  所以日期一律在這裡自己轉成 ISO 字串，不交給 Flask。
★ 輸出的欄位名稱與 room_input / trip_input 收的一樣：前端拿到什麼就能原樣送回來改。
"""

from __future__ import annotations

from datetime import date, datetime

from plan_utils import vocab


def _iso(value) -> str | None:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def user_json(user: dict) -> dict:
    return {"id": user["id"], "email": user["email"], "name": user.get("name") or ""}


def room_json(row: dict) -> dict:
    return {
        "id": row["id"],
        "county": row["county"],
        "studioName": row["studio_name"],
        "name": row["name"],
        "category": row["category"],
        "tags": list(row.get("tags") or []),
        "playersMin": row.get("players_min"),
        "playersMax": row.get("players_max"),
        "durationMin": row.get("duration_min"),
        "difficulty": row.get("difficulty") or "unknown",
        "difficultyLabel": vocab.DIFFICULTIES.get(row.get("difficulty") or "unknown", "未標示"),
        "difficultyRaw": row.get("difficulty_raw") or "",
        "priceFrom": row.get("price_from"),
        "address": row.get("address") or "",
        "placeId": row.get("place_id"),
        "officialUrl": row.get("official_url") or "",
        "escapeBarUrl": row.get("escape_bar_url") or "",
        "sourceUrl": row.get("source_url") or "",
        "checkedOn": _iso(row.get("checked_on")),
        "notes": row.get("notes") or "",
        "seeded": bool(row.get("seed_key")),
        "updatedAt": _iso(row.get("updated_at")),
    }


def trip_json(row: dict) -> dict:
    data = row.get("data") or {}
    return {
        "id": row["id"],
        "title": row.get("title") or "",
        "date": _iso(row["trip_date"]),
        "county": row["county"],
        "party": data.get("party"),
        "arriveEarlyMin": data.get("arriveEarlyMin"),
        "origin": data.get("origin"),
        "end": data.get("end"),
        "bookings": data.get("bookings") or [],
        "modes": data.get("modes"),
        "updatedAt": _iso(row.get("updated_at")),
    }
