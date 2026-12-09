"""
台灣時間的小工具。

★ 台灣沒有日光節約時間，固定 UTC+8，所以直接用固定時差，不用 zoneinfo：
  Windows 上 zoneinfo 還得另外裝 tzdata 才有時區資料，多一個會壞的地方。
★ 行程裡的時間都是「那一天的幾點幾分」。進來時用 at() 組成帶時區的 datetime，
  送 Google 時用 rfc3339() 轉成 UTC，回給前端時用 hhmm() 轉回台灣時間。
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime, time, timedelta, timezone

TW = timezone(timedelta(hours=8), "Asia/Taipei")

_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_DURATION = re.compile(r"^(\d+(?:\.\d+)?)s$")
# Google 的時間可能帶到奈秒（9 位小數），Python 只吃到微秒（6 位）。
_FRACTION = re.compile(r"(\.\d{1,6})\d*")


def now() -> datetime:
    return datetime.now(TW)


def today() -> date:
    return now().date()


def is_hhmm(text: str) -> bool:
    return bool(_HHMM.match(text or ""))


def at(day: date, hhmm_text: str) -> datetime:
    match = _HHMM.match(hhmm_text or "")
    if not match:
        raise ValueError(f"時間要是 HH:MM：{hhmm_text!r}")
    return datetime.combine(day, time(int(match.group(1)), int(match.group(2))), TW)


def hhmm(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    return moment.astimezone(TW).strftime("%H:%M")


def iso(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    return moment.astimezone(TW).isoformat(timespec="minutes")


def rfc3339(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_rfc3339(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        cleaned = _FRACTION.sub(r"\1", text.replace("Z", "+00:00"), count=1)
        value = datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(TW)


def seconds(duration: str | None) -> int | None:
    """Google 的時長字串（"754s"、"12.5s"）換成秒數。"""
    match = _DURATION.match(duration or "")
    if not match:
        return None
    return int(math.ceil(float(match.group(1))))


def ceil_minutes(total_seconds: float) -> int:
    """交通時間一律無條件進位：寧可估長一分鐘，不要讓人趕不上。"""
    return int(math.ceil(total_seconds / 60))


def floor_minutes(delta: timedelta) -> int:
    """餘裕一律無條件捨去，理由同上。"""
    return int(math.floor(delta.total_seconds() / 60))


def minutes_text(total: int) -> str:
    """給人看的時長：45 分、1 小時 5 分、2 小時（跟前端 js/format.js 的 minutesText 一樣）。"""
    total = max(0, int(total))
    if total < 60:
        return f"{total} 分"
    hours, rest = divmod(total, 60)
    return f"{hours} 小時 {rest} 分" if rest else f"{hours} 小時"
