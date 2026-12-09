"""
住宿推薦：最後一場密室附近 2 公里內、評分 ≥ 4.0 的住宿，列 3 家。

排序用「評分 ＋ 0.25 × log10(評論數) － 每公里 0.2」。跟美食不同，住宿以評分為主：
4.5 分和 4.2 分的旅館差很多，評論數只是加分（評論多代表比較不會踩雷）；
同樣好的，近的優先。評論少於 30 則的不列，避免新開幕或灌評分的。

如果出發地在別的縣市（代表你是坐車來的），另外列「主要車站附近」一組，
隔天回程方便。車站清單在 counties.MAIN_STATIONS。
"""

from __future__ import annotations

import math

from plan_utils import geo

MIN_RATING = 4.0
MIN_COUNT = 30
RADIUS_M = 2000
TOP = 3
QUERY = "住宿"
INCLUDED_TYPE = "lodging"


def rank(results: list[dict], center: geo.LatLng) -> list[dict]:
    """results 是 maps_utils.places.with_routing() 的輸出；routing 是從 center 走路過去。"""
    picked: dict[str, dict] = {}
    for item in results:
        place = item["place"]
        if not place.get("id") or place["id"] in picked:
            continue
        if place.get("status") in ("CLOSED_PERMANENTLY", "CLOSED_TEMPORARILY"):
            continue
        rating, count = place.get("rating") or 0, place.get("ratingCount") or 0
        if rating < MIN_RATING or count < MIN_COUNT:
            continue
        loc = place.get("location")
        if not loc:
            continue
        distance = geo.distance_m(center, (loc["lat"], loc["lng"]))
        if distance > RADIUS_M:
            continue
        legs = item.get("legs") or []
        walk_seconds = legs[0].get("seconds") if legs else None
        picked[place["id"]] = {
            "placeId": place["id"],
            "name": place.get("name") or "",
            "rating": place.get("rating"),
            "ratingCount": count,
            "address": place.get("address") or "",
            "location": loc,
            "mapsUrl": place.get("mapsUrl") or "",
            "website": place.get("website") or "",
            "distanceM": int(round(distance, -1)),
            "walkMin": None if walk_seconds is None else math.ceil(walk_seconds / 60),
            "_score": rating + 0.25 * math.log10(count) - 0.2 * distance / 1000,
        }
    ranked = sorted(picked.values(), key=lambda p: (-p["_score"], p["placeId"]))[:TOP]
    for item in ranked:
        item.pop("_score", None)
    return ranked
