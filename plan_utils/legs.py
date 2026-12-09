"""
一段路（上一站 → 下一站）的各種交通方式：多久、幾點到、來不來得及、哪個最快。

★ 「最快」＝最早到。大眾運輸要等班次，坐車時間短但要等很久的班次並不比較快；
  拿「從你可以出發的那一刻起，幾點能到」來比，各種方式才放在同一把尺上。
  一樣早到的，轉乘少的贏，再來是路上時間短的。
★ 餘裕＝必須到達的時間（下一場開始－提早幾分鐘）－抵達時間，無條件捨去到分鐘。
  正的是「可晚 N 分出發／提早 N 分到」，負的是「差 N 分」，前端依交通方式決定措辭。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from plan_utils import clock, modes
from plan_utils.transit import TransitRoute


@dataclass
class Option:
    mode: str
    available: bool
    reason: str = ""
    leave_at: datetime | None = None
    arrive_at: datetime | None = None
    travel_min: int | None = None
    distance_m: int | None = None
    transfers: int = 0
    mixed: bool = False
    lines: tuple[str, ...] = ()
    board: str = ""
    alight: str = ""
    polyline: str = ""
    operators: tuple[str, ...] = ()


def unavailable(mode: str, reason: str) -> Option:
    return Option(mode=mode, available=False, reason=reason)


def road(mode: str, route: dict | None, earliest: datetime) -> Option:
    """開車、機車、共享機車、步行：出發時間就是最早能出發的時間。"""
    if not route:
        return unavailable(mode, "Google 找不到這段的路線。")
    total = clock.seconds(route.get("duration"))
    if total is None:
        return unavailable(mode, "Google 沒有回這段的時間。")
    travel = clock.ceil_minutes(total) + modes.BY_KEY[mode].overhead_min
    return Option(
        mode=mode,
        available=True,
        leave_at=earliest,
        arrive_at=earliest + timedelta(minutes=travel),
        travel_min=travel,
        distance_m=route.get("distanceMeters"),
        polyline=((route.get("polyline") or {}).get("encodedPolyline") or ""),
    )


def transit(mode: str, route: TransitRoute) -> Option:
    return Option(
        mode=mode,
        available=True,
        leave_at=route.leave_at,
        arrive_at=route.arrive_at,
        travel_min=route.travel_min,
        distance_m=route.distance_m,
        transfers=route.transfers,
        mixed=route.mixed,
        lines=route.lines,
        board=route.board,
        alight=route.alight,
        polyline=route.polyline,
    )


def fastest(options: list[Option]) -> Option | None:
    usable = [o for o in options if o.available and o.arrive_at is not None]
    if not usable:
        return None
    return min(usable, key=lambda o: (o.arrive_at, o.transfers, o.travel_min or 0, modes.ORDER[o.mode]))


def slack_min(option: Option, deadline: datetime | None) -> int | None:
    if deadline is None or not option.available or option.arrive_at is None:
        return None
    return clock.floor_minutes(deadline - option.arrive_at)


def option_json(option: Option, *, deadline: datetime | None, is_fastest: bool, maps_url: str) -> dict:
    meta = modes.BY_KEY[option.mode]
    out = {
        "mode": option.mode,
        "label": meta.label,
        "group": meta.group,
        "available": option.available,
    }
    if not option.available:
        out["reason"] = option.reason
        return out
    slack = slack_min(option, deadline)
    out.update({
        "travelMin": option.travel_min,
        "leaveAt": clock.hhmm(option.leave_at),
        "arriveAt": clock.hhmm(option.arrive_at),
        "slackMin": slack,
        "feasible": None if slack is None else slack >= 0,
        "fastest": is_fastest,
        "distanceKm": None if option.distance_m is None else round(option.distance_m / 1000, 1),
        "overheadMin": meta.overhead_min,
        "overheadNote": meta.overhead_note,
        "mapsUrl": maps_url,
    })
    if meta.group == "transit":
        out.update({
            "transfers": option.transfers,
            "mixed": option.mixed,
            "lines": list(option.lines),
            "board": option.board,
            "alight": option.alight,
        })
    if option.operators:
        out["operators"] = list(option.operators)
    return out
