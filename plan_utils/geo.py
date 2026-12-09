"""座標的小工具：Google 回的座標格式換成 (lat, lng)、兩點的直線距離。"""

from __future__ import annotations

import math

LatLng = tuple[float, float]

_EARTH_RADIUS_M = 6_371_000


def latlng(raw: dict | None) -> LatLng | None:
    """接受 {"latitude", "longitude"} 或 Routes 的 {"latLng": {...}}。"""
    if not isinstance(raw, dict):
        return None
    if "latLng" in raw:
        raw = raw["latLng"] or {}
    lat, lng = raw.get("latitude"), raw.get("longitude")
    if not isinstance(lat, (int, float)) or not isinstance(lng, (int, float)):
        return None
    return (float(lat), float(lng))


def distance_m(a: LatLng, b: LatLng) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * _EARTH_RADIUS_M * math.asin(math.sqrt(h))


def inside(point: LatLng, bbox: tuple[float, float, float, float]) -> bool:
    south, west, north, east = bbox
    return south <= point[0] <= north and west <= point[1] <= east


def as_json(point: LatLng | None) -> dict | None:
    if point is None:
        return None
    return {"lat": round(point[0], 6), "lng": round(point[1], 6)}
