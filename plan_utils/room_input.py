"""
密室資料的輸入檢查。API（POST/PATCH /api/rooms）與種子資料匯入共用這一份，
所以網站上手動補的、和我從官網整理的，遵守同一套規則。

回傳的是資料庫欄位（snake_case）；錯誤一律丟 BadRequest，訊息直接給使用者看。
"""

from __future__ import annotations

import re
from datetime import date

from errors import BadRequest
from plan_utils import counties, vocab

_PLACE_ID = re.compile(r"^[A-Za-z0-9_-]{10,300}$")
_URL = re.compile(r"^https?://[^\s]+$")
_ESCAPE_BAR = re.compile(r"^https://escape\.bar/game/\d+$")

MAX_TAGS = 6


def _text(data: dict, key: str, label: str, max_len: int, *, required: bool = False) -> str:
    value = data.get(key, "")
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise BadRequest(f"{label}要是文字。")
    value = value.strip()
    if required and not value:
        raise BadRequest(f"請填{label}。")
    if len(value) > max_len:
        raise BadRequest(f"{label}最多 {max_len} 個字。")
    return value


def _int(data: dict, key: str, label: str, lo: int, hi: int) -> int | None:
    value = data.get(key)
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise BadRequest(f"{label}要是數字。")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise BadRequest(f"{label}要是數字。") from None
    if isinstance(value, float) and value != number:
        raise BadRequest(f"{label}要是整數。")
    if not lo <= number <= hi:
        raise BadRequest(f"{label}要介於 {lo} 和 {hi} 之間。")
    return number


def _url(data: dict, key: str, label: str) -> str:
    value = _text(data, key, label, 300)
    if value and not _URL.match(value):
        raise BadRequest(f"{label}要是 http:// 或 https:// 開頭的網址。")
    return value


def clean_room(data: dict) -> dict:
    if not isinstance(data, dict):
        raise BadRequest("資料格式不對。")

    county = data.get("county")
    if not isinstance(county, str) or counties.get(county) is None:
        raise BadRequest("請選擇縣市。")

    category = data.get("category") or "密室逃脫"
    if category not in vocab.CATEGORIES:
        raise BadRequest(f"類別只能是：{'、'.join(vocab.CATEGORIES)}。")

    raw_tags = data.get("tags") or []
    if not isinstance(raw_tags, list) or not all(isinstance(t, str) for t in raw_tags):
        raise BadRequest("類型標籤格式不對。")
    tags: list[str] = []
    for tag in raw_tags:
        tag = tag.strip()
        if tag not in vocab.TAGS:
            raise BadRequest(f"沒有「{tag}」這個類型標籤。")
        if tag not in tags:
            tags.append(tag)
    if len(tags) > MAX_TAGS:
        raise BadRequest(f"類型標籤最多 {MAX_TAGS} 個。")

    players_min = _int(data, "playersMin", "最少人數", 1, 30)
    players_max = _int(data, "playersMax", "最多人數", 1, 30)
    if players_min is not None and players_max is not None and players_min > players_max:
        raise BadRequest("最少人數不能大於最多人數。")

    difficulty = data.get("difficulty") or "unknown"
    if difficulty not in vocab.DIFFICULTIES:
        raise BadRequest("難度只能是新手、中手、高手或未標示。")

    place_id = _text(data, "placeId", "Google 地點", 300)
    if place_id and not _PLACE_ID.match(place_id):
        raise BadRequest("Google 地點的編號格式不對。")

    escape_bar_url = _text(data, "escapeBarUrl", "逃脫吧網址", 300)
    if escape_bar_url and not _ESCAPE_BAR.match(escape_bar_url):
        raise BadRequest("逃脫吧網址要像 https://escape.bar/game/12345。")

    checked_on = data.get("checkedOn") or None
    if checked_on is not None:
        if not isinstance(checked_on, str):
            raise BadRequest("查詢日期格式不對。")
        try:
            checked_on = date.fromisoformat(checked_on).isoformat()
        except ValueError:
            raise BadRequest("查詢日期要寫成 YYYY-MM-DD。") from None

    return {
        "county": county,
        "studio_name": _text(data, "studioName", "工作室名稱", 60, required=True),
        "name": _text(data, "name", "密室名稱", 80, required=True),
        "category": category,
        "tags": tags,
        "players_min": players_min,
        "players_max": players_max,
        "duration_min": _int(data, "durationMin", "時數（分鐘）", 20, 300),
        "difficulty": difficulty,
        "difficulty_raw": _text(data, "difficultyRaw", "工作室標的難度", 40),
        "price_from": _int(data, "priceFrom", "最低價格", 0, 20000),
        "address": _text(data, "address", "地址", 120),
        "place_id": place_id or None,
        "official_url": _url(data, "officialUrl", "官網"),
        "escape_bar_url": escape_bar_url,
        "source_url": _url(data, "sourceUrl", "資料來源"),
        "checked_on": checked_on,
        "notes": _text(data, "notes", "備註", 500),
    }
