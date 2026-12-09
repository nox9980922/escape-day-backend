"""
沿路美食：每段路沿著開車路線搜「美食」「小吃」，挑出知名、順路、經過時有開的店。

規則：
  知名   ＝ Google 評分 ≥ 4.3 而且評論數 ≥ 500。
  順路   ＝ 繞過去再回到路線上，多花的時間 ≤ 10 分（以開車計）。
  有開   ＝ 經過的時候在營業時間內；Google 沒給營業時間的照列，標「營業時間未知」。
  每段最多 3 家，依「評分 × log10(評論數)」排序：評論多代表有名，評分高代表好吃，
  兩個一起看，才不會被「5.0 分、12 則評論」或「3.9 分、兩萬則評論」帶走。
另外，到了下一場還要等 45 分鐘以上的，再找那間密室附近 500 公尺內的店。

★ 沿路搜尋用的是開車路線：Google 的沿路搜尋只接受開車、機車、走路、腳踏車的
  路線，大眾運輸的路線不行。所以「繞路幾分」一律是開車的估計。
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta

from plan_utils import clock, geo, hours

QUERIES: tuple[str, ...] = ("美食", "小吃")
MIN_RATING = 4.3
MIN_COUNT = 500
# 送給 Google 的 minRating 只接受 0.5 的倍數，先用 4.0 粗篩，4.3 由 is_famous 細篩。
SEARCH_MIN_RATING = 4.0
MAX_DETOUR_MIN = 10
PER_LEG = 3
NEARBY_RADIUS_M = 500
GAP_FOR_NEARBY_MIN = 45
MIN_LEG_MIN = 5  # 太短的路段（同一棟、隔壁條）不搜沿路

_FOOD_TYPES = {
    "restaurant", "food", "meal_takeaway", "meal_delivery", "cafe", "coffee_shop", "bakery",
    "dessert_shop", "food_court", "ice_cream_shop", "juice_shop", "tea_house", "confectionery",
    "bagel_shop", "donut_shop", "sandwich_shop", "snack_bar", "deli", "bar_and_grill",
}


def is_food(place: dict) -> bool:
    types = set(place.get("types") or [])
    if place.get("primaryType"):
        types.add(place["primaryType"])
    if not types:
        return True
    return bool(types & _FOOD_TYPES) or any(t.endswith("_restaurant") for t in types)


def is_famous(place: dict) -> bool:
    return (place.get("rating") or 0) >= MIN_RATING and (place.get("ratingCount") or 0) >= MIN_COUNT


def score(place: dict) -> float:
    return (place.get("rating") or 0) * math.log10(max(place.get("ratingCount") or 0, 1))


def _usable(place: dict) -> bool:
    return (
        bool(place.get("id"))
        and place.get("status") not in ("CLOSED_PERMANENTLY", "CLOSED_TEMPORARILY")
        and is_food(place)
        and is_famous(place)
    )


def public(place: dict) -> dict:
    """回給前端的欄位。"""
    return {
        "placeId": place["id"],
        "name": place.get("name") or "",
        "rating": place.get("rating"),
        "ratingCount": place.get("ratingCount") or 0,
        "address": place.get("address") or "",
        "location": place.get("location"),
        "mapsUrl": place.get("mapsUrl") or "",
    }


def along_route(results: list[dict], *, direct_seconds: int | None, leave_at: datetime,
                exclude: set[str] = frozenset()) -> list[dict]:
    """results 是 maps_utils.places.with_routing() 的輸出：[{"place", "legs"}]。

    沿路搜尋的 legs 有兩段：起點 → 店、店 → 終點。繞路＝兩段相加－原路線的時間。
    """
    picked: dict[str, dict] = {}
    for item in results:
        place = item["place"]
        if not _usable(place) or place["id"] in exclude or place["id"] in picked:
            continue
        legs = item.get("legs") or []
        to_place = legs[0].get("seconds") if legs else None
        to_end = legs[1].get("seconds") if len(legs) > 1 else None
        if to_place is None or to_end is None or direct_seconds is None:
            continue
        detour_min = max(0, clock.ceil_minutes(to_place + to_end - direct_seconds))
        if detour_min > MAX_DETOUR_MIN:
            continue
        pass_at = leave_at + timedelta(seconds=to_place)
        open_now = hours.is_open_at(place.get("periods"), pass_at)
        if open_now is False:
            continue
        picked[place["id"]] = {
            **public(place),
            "detourMin": detour_min,
            "passAt": clock.hhmm(pass_at),
            "openKnown": open_now is not None,
            "_score": score(place),
        }
    return _top(picked.values())


def nearby(places: list[dict], *, center: geo.LatLng, at: datetime,
           exclude: set[str] = frozenset()) -> list[dict]:
    """空檔時，下一場密室附近 500 公尺內、那時有開的店。"""
    picked: dict[str, dict] = {}
    for place in places:
        if not _usable(place) or place["id"] in exclude or place["id"] in picked:
            continue
        loc = place.get("location")
        if not loc:
            continue
        distance = geo.distance_m(center, (loc["lat"], loc["lng"]))
        if distance > NEARBY_RADIUS_M:
            continue
        open_now = hours.is_open_at(place.get("periods"), at)
        if open_now is False:
            continue
        picked[place["id"]] = {
            **public(place),
            "distanceM": int(round(distance, -1)),
            "openKnown": open_now is not None,
            "_score": score(place),
        }
    return _top(picked.values())


def _top(items) -> list[dict]:
    ranked = sorted(items, key=lambda p: (-p["_score"], p["placeId"]))[:PER_LEG]
    for item in ranked:
        item.pop("_score", None)
    return ranked
