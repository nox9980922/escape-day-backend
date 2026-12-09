"""
Routes API（computeRoutes）的包裝。

★ 開車、機車用 TRAFFIC_AWARE（依出發時間估車流）。Google 不接受「過去的出發時間」
  配 TRAFFIC_AWARE，所以出發時間已經過了（或就是現在）就不帶時間，讓 Google 用現在。
★ 大眾運輸要帶出發時間才會照時刻表排；Google 只查得到 7 天前到 100 天後的班次，
  超出範圍的由 itinerary.py 事先擋掉，不浪費一次呼叫。
★ 步行不帶時間也不帶 routingPreference：帶了會被 Google 拒絕。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from plan_utils import clock

ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"

ROAD_FIELDS = ",".join((
    "routes.duration", "routes.staticDuration", "routes.distanceMeters",
    "routes.polyline.encodedPolyline", "routes.legs.startLocation", "routes.legs.endLocation",
))
TRANSIT_FIELDS = ",".join((
    "routes.duration", "routes.distanceMeters", "routes.polyline.encodedPolyline",
    "routes.legs.startLocation", "routes.legs.endLocation",
    "routes.legs.steps.staticDuration", "routes.legs.steps.transitDetails",
))

TRANSIT_DAYS_AHEAD = 100
TRANSIT_DAYS_BEHIND = 7


def waypoint(point: dict) -> dict:
    """point 是 {"query": 地址或名稱, "placeId": 可省略}。有 place_id 就用，比地址準。"""
    if point.get("placeId"):
        return {"placeId": point["placeId"]}
    return {"address": point["query"]}


def request_body(origin: dict, destination: dict, *, travel_mode: str, departure: datetime | None,
                 now: datetime, transit_modes: tuple[str, ...] = (), alternatives: bool = False) -> dict:
    body: dict = {
        "origin": waypoint(origin),
        "destination": waypoint(destination),
        "travelMode": travel_mode,
        "languageCode": "zh-TW",
        "regionCode": "TW",
        "units": "METRIC",
    }
    if travel_mode in ("DRIVE", "TWO_WHEELER"):
        body["routingPreference"] = "TRAFFIC_AWARE"
        if departure is not None and departure > now + timedelta(minutes=1):
            body["departureTime"] = clock.rfc3339(departure)
    elif travel_mode == "TRANSIT":
        if departure is not None and departure >= now - timedelta(days=TRANSIT_DAYS_BEHIND):
            body["departureTime"] = clock.rfc3339(departure)
        if transit_modes:
            body["transitPreferences"] = {"allowedTravelModes": list(transit_modes)}
    if alternatives:
        body["computeAlternativeRoutes"] = True
    return body


def compute(client, origin: dict, destination: dict, *, travel_mode: str, departure: datetime | None,
            now: datetime, transit_modes: tuple[str, ...] = (), alternatives: bool = False) -> list[dict]:
    body = request_body(origin, destination, travel_mode=travel_mode, departure=departure, now=now,
                        transit_modes=transit_modes, alternatives=alternatives)
    fields = TRANSIT_FIELDS if travel_mode == "TRANSIT" else ROAD_FIELDS
    return client.post(ROUTES_URL, body, fields).get("routes") or []
