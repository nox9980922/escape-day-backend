"""
大眾運輸路線的分類：一條 Google 的 TRANSIT 路線算捷運、公車、火車還是高鐵。

★ 先看車種（transitLine.vehicle.type）：
    SUBWAY、METRO_RAIL、TRAM、MONORAIL → 捷運（含輕軌）
    BUS、INTERCITY_BUS、TROLLEYBUS、SHARE_TAXI → 公車
    HEAVY_RAIL、COMMUTER_TRAIN、RAIL → 火車
    HIGH_SPEED_TRAIN → 高鐵
★ 鐵道類再用名稱校正：Google 對台灣的資料不一定照上面標，例如桃園機場捷運可能
  被標成 RAIL。所以線名、車種名、營運單位名稱裡有「高鐵」→ 高鐵，「捷運、輕軌」
  → 捷運，「台鐵、自強、區間…」→ 火車。公車不套用名稱規則：有些公車路線名稱裡
  就有「捷運」（例如捷運接駁公車），那仍然是公車。
★ 一條路線常常混搭（高鐵＋接駁公車）。整條歸到「搭最久」的那一種，並標「含轉乘」。
★ 抵達時間＝最後一段車的到站時間＋之後走路的時間；出門時間＝第一班車的發車時間
  －之前走路的時間。Google 給的是時刻表上的時間，比「出發時間＋總時長」準。
★ 顯示的路線名稱：公車用短名，也就是大家認得的路線號碼（「42」「中山幹線」）。
  軌道類的短名常常是英文：台北捷運的 nameShort 是「Tamsui-Xinyi Line」，name 才是
  「淡水信義線」（2026-12-09 實測，languageCode 已經是 zh-TW）。見 line_name()。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from plan_utils import clock

CATEGORY_BY_VEHICLE: dict[str, str] = {
    "SUBWAY": "mrt", "METRO_RAIL": "mrt", "TRAM": "mrt", "MONORAIL": "mrt",
    "BUS": "bus", "INTERCITY_BUS": "bus", "TROLLEYBUS": "bus", "SHARE_TAXI": "bus",
    "HEAVY_RAIL": "tra", "COMMUTER_TRAIN": "tra", "RAIL": "tra",
    "HIGH_SPEED_TRAIN": "hsr",
}

_NAME_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("hsr", ("高鐵", "高速鐵路", "high speed rail", "thsr")),
    ("mrt", ("捷運", "輕軌", "metro", "mrt", "light rail")),
    ("tra", ("臺鐵", "台鐵", "臺灣鐵路", "台灣鐵路", "自強", "莒光", "區間", "普悠瑪", "太魯閣",
             "復興號", "taiwan railway")),
)

# 搭乘時間一樣長時，歸類的優先順序（數字大的優先）。
_PRIORITY = {"hsr": 4, "tra": 3, "mrt": 2, "bus": 1}

_CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
_LATIN = re.compile(r"[A-Za-z]")


def line_name(line: dict, category: str | None) -> str:
    """要顯示的路線名稱。軌道類的短名只有英文、全名有中文時，改用全名。

    公車不換：公車的英文短名（例如「R10」）就是路線號碼，全名反而是「起站-迄站」。
    """
    short = (line.get("nameShort") or "").strip()
    full = (line.get("name") or "").strip()
    if category != "bus" and _LATIN.search(short) and not _CJK.search(short) and _CJK.search(full):
        return full
    return short or full


def classify(details: dict) -> str | None:
    line = details.get("transitLine") or {}
    vehicle = line.get("vehicle") or {}
    base = CATEGORY_BY_VEHICLE.get(vehicle.get("type") or "")
    if base == "bus":
        return "bus"
    names = " ".join(filter(None, (
        line.get("name"),
        line.get("nameShort"),
        (vehicle.get("name") or {}).get("text"),
        *[(agency or {}).get("name") for agency in line.get("agencies") or []],
    ))).lower()
    for category, words in _NAME_RULES:
        if any(word in names for word in words):
            return category
    return base


@dataclass(frozen=True)
class TransitRoute:
    category: str
    leave_at: datetime
    arrive_at: datetime
    transfers: int
    mixed: bool
    lines: tuple[str, ...]
    board: str
    alight: str
    distance_m: int | None
    polyline: str

    @property
    def travel_min(self) -> int:
        return clock.ceil_minutes((self.arrive_at - self.leave_at).total_seconds())


def _steps(route: dict) -> list[dict]:
    return [step for leg in route.get("legs") or [] for step in leg.get("steps") or []]


def _step_seconds(step: dict) -> int:
    return clock.seconds(step.get("staticDuration")) or 0


def summarize(route: dict, earliest: datetime) -> TransitRoute | None:
    """整理一條 TRANSIT 路線。純走路（沒有搭任何車）的回 None，步行另外算。"""
    steps = _steps(route)
    rides = [i for i, step in enumerate(steps) if step.get("transitDetails")]
    if not rides:
        return None
    first, last = rides[0], rides[-1]

    minutes_by_category: dict[str, float] = {}
    lines: list[str] = []
    for i in rides:
        details = steps[i]["transitDetails"]
        category = classify(details)
        stops = details.get("stopDetails") or {}
        depart = clock.parse_rfc3339(stops.get("departureTime"))
        arrive = clock.parse_rfc3339(stops.get("arrivalTime"))
        if depart and arrive:
            minutes = max(0.0, (arrive - depart).total_seconds() / 60)
        else:
            minutes = _step_seconds(steps[i]) / 60
        if category:
            minutes_by_category[category] = minutes_by_category.get(category, 0.0) + minutes
        name = line_name(details.get("transitLine") or {}, category)
        if name and name not in lines:
            lines.append(name)
    if not minutes_by_category:
        return None
    category = max(minutes_by_category, key=lambda c: (minutes_by_category[c], _PRIORITY[c]))

    first_stops = steps[first]["transitDetails"].get("stopDetails") or {}
    last_stops = steps[last]["transitDetails"].get("stopDetails") or {}
    first_depart = clock.parse_rfc3339(first_stops.get("departureTime"))
    last_arrive = clock.parse_rfc3339(last_stops.get("arrivalTime"))
    if first_depart and last_arrive:
        walk_before = sum(_step_seconds(s) for s in steps[:first])
        walk_after = sum(_step_seconds(s) for s in steps[last + 1:])
        leave_at = first_depart - timedelta(seconds=walk_before)
        arrive_at = last_arrive + timedelta(seconds=walk_after)
    else:
        total = clock.seconds(route.get("duration"))
        if total is None:
            return None
        leave_at = earliest
        arrive_at = earliest + timedelta(seconds=total)
    if leave_at < earliest - timedelta(minutes=1):
        return None  # 要比你能出發的時間更早出門，這班趕不上

    return TransitRoute(
        category=category,
        leave_at=max(leave_at, earliest),
        arrive_at=arrive_at,
        transfers=len(rides) - 1,
        mixed=len(minutes_by_category) > 1,
        lines=tuple(lines),
        board=((first_stops.get("departureStop") or {}).get("name") or ""),
        alight=((last_stops.get("arrivalStop") or {}).get("name") or ""),
        distance_m=route.get("distanceMeters"),
        polyline=((route.get("polyline") or {}).get("encodedPolyline") or ""),
    )


def best_by_category(routes: list[dict], earliest: datetime) -> dict[str, TransitRoute]:
    """每一類留下最早到的那條；一樣早到的，轉乘少的優先，再來是坐車時間短的。"""
    best: dict[str, TransitRoute] = {}
    for route in routes:
        summary = summarize(route, earliest)
        if summary is None:
            continue
        current = best.get(summary.category)
        key = (summary.arrive_at, summary.transfers, summary.travel_min)
        if current is None or key < (current.arrive_at, current.transfers, current.travel_min):
            best[summary.category] = summary
    return best
