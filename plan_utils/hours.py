"""
Google 營業時間（regularOpeningHours.periods）的兩個用途：

1. 日曆：工作室公休的星期幾變成不能點（closed_weekdays）。
2. 美食：只推薦「經過的時候有開」的店（is_open_at）。

Google 的星期是 0＝星期日 … 6＝星期六；Python 的 weekday() 是 0＝星期一，
換算集中在 google_weekday()，其他地方不要自己算。
"""

from __future__ import annotations

from datetime import datetime

from plan_utils.clock import TW

_DAY = 24 * 60
_WEEK = 7 * _DAY


def google_weekday(moment: datetime) -> int:
    return (moment.astimezone(TW).weekday() + 1) % 7


def _minute_of_week(point: dict | None) -> int | None:
    if not isinstance(point, dict):
        return None
    day, hour, minute = point.get("day"), point.get("hour", 0), point.get("minute", 0)
    if not isinstance(day, int) or not 0 <= day <= 6:
        return None
    return day * _DAY + int(hour or 0) * 60 + int(minute or 0)


def _ranges(periods: list | None) -> list[tuple[int, int]] | None:
    if not periods:
        return None
    ranges = []
    for period in periods:
        start = _minute_of_week(period.get("open"))
        if start is None:
            continue
        close = period.get("close")
        if close is None:
            # 只有開門、沒有關門時間：Google 用這種寫法表示 24 小時營業。
            ranges.append((0, _WEEK))
            continue
        end = _minute_of_week(close)
        if end is None:
            continue
        if end <= start:
            end += _WEEK  # 跨過星期六晚上到星期日
        ranges.append((start, end))
    return ranges or None


def is_open_at(periods: list | None, moment: datetime) -> bool | None:
    """有開回 True、沒開回 False、Google 沒給營業時間回 None（不知道）。"""
    ranges = _ranges(periods)
    if ranges is None:
        return None
    local = moment.astimezone(TW)
    t = google_weekday(local) * _DAY + local.hour * 60 + local.minute
    return any(start <= t < end or start <= t + _WEEK < end for start, end in ranges)


def closed_weekdays(periods: list | None) -> list[int] | None:
    """一整天都沒有開門時段的星期幾（0＝星期日）。不知道回 None。"""
    ranges = _ranges(periods)
    if ranges is None:
        return None
    if any(end - start >= _WEEK for start, end in ranges):
        return []
    open_days = {start // _DAY for start, _ in ranges}
    return [day for day in range(7) if day not in open_days]
