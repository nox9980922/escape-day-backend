"""
行程的輸入檢查。存行程（POST/PATCH /api/trips）與直接規劃（POST /api/plan）共用。

行程的形狀（前端送來、後端回去都一樣）：

    {
      "title": "台南刷三間",
      "date": "2026-12-20",
      "county": "tainan",
      "party": 5,                      # 人數，可省略
      "arriveEarlyMin": 15,            # 每場提早幾分鐘到，預設 15
      "origin": {"label": "", "address": "台南車站", "placeId": null, "departAt": "09:00"},
      "end":    {"label": "", "address": "", "placeId": null},           # 可省略
      "bookings": [
        {"roomId": 12, "start": "10:00", "durationMin": 90},             # 從清單選的
        {"label": "朋友推薦的", "address": "台南市中西區…", "start": "13:30", "durationMin": 75}
      ],
      "modes": ["scooter", "drive", ...]   # 要比較哪幾種，可省略＝全部
    }

★ 行程只存使用者自己打的字（地址、名稱）和密室編號、place_id，不存 Google 回來
  的地名與地址：Google 的內容除了 place_id 都不能存（見 db/schema.py）。
★ 時間只檢查格式，不檢查場次之間來不來得及：存草稿時不該被擋，來不及的地方
  規劃結果會標出「差幾分」。
"""

from __future__ import annotations

import re
from datetime import date

from errors import BadRequest
from plan_utils import clock, counties, modes

MAX_BOOKINGS = 8
DEFAULT_ARRIVE_EARLY = 15

_PLACE_ID = re.compile(r"^[A-Za-z0-9_-]{10,300}$")


def _text(value, label: str, max_len: int) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise BadRequest(f"{label}要是文字。")
    value = value.strip()
    if len(value) > max_len:
        raise BadRequest(f"{label}最多 {max_len} 個字。")
    return value


def _place_id(value, label: str) -> str | None:
    value = _text(value, label, 300)
    if value and not _PLACE_ID.match(value):
        raise BadRequest(f"{label}的 Google 地點編號格式不對。")
    return value or None


def _time(value, label: str) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not clock.is_hhmm(text):
        raise BadRequest(f"{label}要寫成 24 小時制的 HH:MM，例如 09:30。")
    return text


def _int(value, label: str, lo: int, hi: int, default: int | None = None) -> int | None:
    if value is None or value == "":
        return default
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if isinstance(value, bool) or not isinstance(value, int):
        raise BadRequest(f"{label}要是整數。")
    if not lo <= value <= hi:
        raise BadRequest(f"{label}要介於 {lo} 和 {hi} 之間。")
    return value


def _endpoint(raw, label: str, *, with_time: bool) -> dict | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise BadRequest(f"{label}格式不對。")
    address = _text(raw.get("address"), f"{label}地址", 200)
    place_id = _place_id(raw.get("placeId"), label)
    if not address and not place_id:
        return None  # 沒填＝沒有這一站
    name = _text(raw.get("label"), f"{label}名稱", 80)
    if not address and not name:
        raise BadRequest(f"{label}請填地址或名稱。")
    out = {"label": name, "address": address, "placeId": place_id}
    if with_time:
        out["departAt"] = _time(raw.get("departAt"), f"{label}的出發時間")
    return out


def _booking(raw, index: int) -> dict:
    tag = f"第 {index + 1} 場"
    if not isinstance(raw, dict):
        raise BadRequest(f"{tag}格式不對。")
    room_id = raw.get("roomId")
    if room_id is not None and (isinstance(room_id, bool) or not isinstance(room_id, int) or room_id <= 0):
        raise BadRequest(f"{tag}的密室編號不對。")
    address = _text(raw.get("address"), f"{tag}地址", 200)
    place_id = _place_id(raw.get("placeId"), tag)
    name = _text(raw.get("label"), f"{tag}名稱", 80)
    if room_id is None and not address and not place_id:
        raise BadRequest(f"{tag}：請從清單選密室，或輸入地址。")
    if room_id is None and not address and not name:
        raise BadRequest(f"{tag}：請填名稱或地址。")
    return {
        "roomId": room_id,
        "label": name,
        "address": address,
        "placeId": place_id,
        "start": _time(raw.get("start"), f"{tag}的開始時間"),
        "durationMin": _int(raw.get("durationMin"), f"{tag}的時數（分鐘）", 20, 300),
    }


def _modes(raw) -> list[str]:
    if raw is None:
        return list(modes.KEYS)
    if not isinstance(raw, list) or not all(isinstance(k, str) for k in raw):
        raise BadRequest("交通方式格式不對。")
    unknown = [k for k in raw if k not in modes.BY_KEY]
    if unknown:
        raise BadRequest(f"沒有「{unknown[0]}」這種交通方式。")
    chosen = [k for k in modes.KEYS if k in raw]
    if not chosen:
        raise BadRequest("至少要選一種交通方式。")
    return chosen


def clean_trip(raw) -> dict:
    """回傳 {"title", "date", "county", "data"}；data 是存進 trips.data 的 JSON。"""
    if not isinstance(raw, dict):
        raise BadRequest("資料格式不對。")

    day = raw.get("date")
    try:
        trip_date = date.fromisoformat(day) if isinstance(day, str) else None
    except ValueError:
        trip_date = None
    if trip_date is None:
        raise BadRequest("請選日期。")
    if not 2020 <= trip_date.year <= 2100:
        raise BadRequest("日期不合理。")

    county = raw.get("county")
    if not isinstance(county, str) or counties.get(county) is None:
        raise BadRequest("請選擇縣市。")

    bookings_raw = raw.get("bookings")
    if bookings_raw is None:
        bookings_raw = []
    if not isinstance(bookings_raw, list):
        raise BadRequest("場次格式不對。")
    if not bookings_raw:
        raise BadRequest("至少要排一場密室。")
    if len(bookings_raw) > MAX_BOOKINGS:
        raise BadRequest(f"一天最多排 {MAX_BOOKINGS} 場。")
    bookings = [_booking(b, i) for i, b in enumerate(bookings_raw)]
    bookings.sort(key=lambda b: b["start"])  # 穩定排序：同時間的維持輸入順序

    return {
        "title": _text(raw.get("title"), "行程名稱", 60),
        "date": trip_date.isoformat(),
        "county": county,
        "data": {
            "party": _int(raw.get("party"), "人數", 1, 30),
            "arriveEarlyMin": _int(raw.get("arriveEarlyMin"), "提早到的分鐘數", 0, 60, DEFAULT_ARRIVE_EARLY),
            "origin": _endpoint(raw.get("origin"), "出發地", with_time=True),
            "end": _endpoint(raw.get("end"), "終點", with_time=False),
            "bookings": bookings,
            "modes": _modes(raw.get("modes")),
        },
    }
