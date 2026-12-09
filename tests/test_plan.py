"""整份行程規劃：用假的 Google 回應，檢查分類、最快、來不來得及、美食、住宿、額度。"""

from datetime import timedelta

from conftest import NOW
from errors import NotConfigured
from maps_utils import places
from plan_utils.clock import parse_rfc3339, rfc3339

# 各站座標（都在台南的範圍框裡，除了台北那一個）。
SPOTS = {
    "台南車站": (22.997, 120.212),
    "台南市中西區A路1號": (22.990, 120.200),
    "台南市東區B路2號": (22.980, 120.220),
    "台北市中正區北平西路3號": (25.047, 121.517),
}


def latlng(point):
    lat, lng = SPOTS[point.get("address")]
    return {"latLng": {"latitude": lat, "longitude": lng}}


def road(seconds, origin, destination, distance=5000):
    return {"duration": f"{seconds}s", "staticDuration": f"{seconds - 60}s", "distanceMeters": distance,
            "polyline": {"encodedPolyline": "_p~iF~ps|U"},
            "legs": [{"startLocation": latlng(origin), "endLocation": latlng(destination)}]}


def transit_route(departure, wait, ride, vehicle, short, walk_before=3, walk_after=4):
    board = departure + timedelta(minutes=wait)
    return {
        "duration": f"{(wait + ride + walk_after) * 60}s",
        "distanceMeters": 6000,
        "polyline": {"encodedPolyline": "transit"},
        "legs": [{"steps": [
            {"staticDuration": f"{walk_before * 60}s"},
            {"staticDuration": f"{ride * 60}s", "transitDetails": {
                "stopDetails": {"departureTime": rfc3339(board), "arrivalTime": rfc3339(board + timedelta(minutes=ride)),
                                "departureStop": {"name": "上車站"}, "arrivalStop": {"name": "下車站"}},
                "transitLine": {"nameShort": short, "vehicle": {"type": vehicle}}}},
            {"staticDuration": f"{walk_after * 60}s"},
        ]}],
    }


def food_place(pid, rating, count, lat=22.985, lng=120.21):
    return {"id": pid, "displayName": {"text": f"店{pid}"}, "formattedAddress": "台南市",
            "location": {"latitude": lat, "longitude": lng}, "rating": rating, "userRatingCount": count,
            "types": ["restaurant"], "regularOpeningHours": {"periods": [{"open": {"day": 0, "hour": 0, "minute": 0}}]}}


def handler(method, url, body, mask):
    if "computeRoutes" in url:
        origin, destination = body["origin"], body["destination"]
        mode = body["travelMode"]
        if mode == "DRIVE":
            return {"routes": [road(900, origin, destination)]}
        if mode == "TWO_WHEELER":
            return {"routes": [road(600, origin, destination)]}
        if mode == "WALK":
            return {"routes": [road(3600, origin, destination)]}
        departure = parse_rfc3339(body["departureTime"])
        allowed = (body.get("transitPreferences") or {}).get("allowedTravelModes")
        if allowed == ["SUBWAY", "LIGHT_RAIL"]:
            return {}
        if allowed == ["TRAIN"]:
            return {"routes": [transit_route(departure, 20, 10, "HEAVY_RAIL", "區間車", walk_before=5, walk_after=6)]}
        return {"routes": [transit_route(departure, 5, 25, "BUS", "2")]}

    assert url == places.SEARCH_URL
    if "searchAlongRouteParameters" in body:
        assert body["routingParameters"]["travelMode"] == "DRIVE"
        found = [food_place("f1", 4.6, 2000), food_place("f2", 4.4, 800), food_place("f3", 4.9, 600),
                 food_place("f4", 4.0, 9000)]
        legs = {"legs": [{"duration": "300s"}, {"duration": "700s"}]}
        return {"places": found, "routingSummaries": [legs] * len(found)}
    if body.get("includedType") == "lodging":
        center = body["locationBias"]["circle"]["center"]
        hotel = {"id": f"hotel-{center['latitude']}", "displayName": {"text": "旅館"},
                 "location": {"latitude": center["latitude"] + 0.002, "longitude": center["longitude"]},
                 "rating": 4.5, "userRatingCount": 900}
        return {"places": [hotel], "routingSummaries": [{"legs": [{"duration": "300s"}]}]}
    if mask == places.LOOKUP_FIELDS:
        return {"places": [{"id": "station", "displayName": {"text": "台南車站"},
                            "location": {"latitude": 22.997, "longitude": 120.212}}]}
    center = body["locationBias"]["circle"]["center"]
    return {"places": [food_place("near", 4.5, 3000, lat=center["latitude"] + 0.001, lng=center["longitude"])]}


TRIP = {
    "title": "台南刷兩間",
    "date": "2026-12-20",
    "county": "tainan",
    "origin": {"address": "台南車站", "departAt": "09:00"},
    "bookings": [
        {"address": "台南市中西區A路1號", "label": "A館", "start": "10:00", "durationMin": 90},
        {"address": "台南市東區B路2號", "label": "B館", "start": "13:00", "durationMin": 60},
    ],
}


def _plan(client, auth, maps, trip=TRIP):
    maps.handler = handler
    response = client.post("/api/plan", json=trip, headers=auth)
    assert response.status_code == 200, response.get_json()
    return response.get_json()


def test_plan_classifies_modes_and_picks_fastest(client, auth, maps, store):
    plan = _plan(client, auth, maps)
    first, second = plan["legs"]
    assert (first["earliestDepart"], first["deadline"], first["windowMin"]) == ("09:00", "09:45", 45)
    assert first["fastest"] == "scooter" and first["feasible"] is True

    options = {o["mode"]: o for o in first["options"]}
    assert list(options) == ["scooter", "drive", "shared-scooter", "mrt", "bus", "tra", "hsr", "walk"]
    assert (options["scooter"]["travelMin"], options["scooter"]["arriveAt"], options["scooter"]["slackMin"]) == (13, "09:13", 32)
    assert options["scooter"]["fastest"] is True and "travelmode=two-wheeler" in options["scooter"]["mapsUrl"]
    assert options["drive"]["travelMin"] == 23
    assert options["shared-scooter"]["available"] and options["shared-scooter"]["operators"] == ["GoShare"]
    assert options["shared-scooter"]["travelMin"] == 18
    assert options["mrt"]["available"] is False and "捷運" in options["mrt"]["reason"]
    bus = options["bus"]
    assert (bus["leaveAt"], bus["arriveAt"], bus["travelMin"], bus["lines"]) == ("09:02", "09:34", 32, ["2"])
    assert options["tra"]["arriveAt"] == "09:36" and options["tra"]["slackMin"] == 9
    assert options["hsr"]["available"] is False
    assert options["walk"]["available"] is False and "25" in options["walk"]["reason"]

    assert (second["earliestDepart"], second["deadline"]) == ("11:30", "12:45")
    assert [f["placeId"] for f in first["food"]] == ["f1", "f3", "f2"]
    assert first["food"][0]["detourMin"] == 3
    assert first["gapFood"] == [] and [f["placeId"] for f in second["gapFood"]] == ["near"]

    assert plan["stay"]["near"]["label"] == "B館" and len(plan["stay"]["near"]["hotels"]) == 1
    assert plan["stay"]["station"] is None
    assert [s["kind"] for s in plan["stops"]] == ["origin", "room", "room"]
    assert plan["stops"][0]["county"] == "tainan" and plan["stops"][2]["location"] == {"lat": 22.98, "lng": 120.22}
    assert plan["warnings"] == []

    # 2 段 × 7 次路線 ＋ 4 次沿路美食 ＋ 1 次空檔美食 ＋ 1 次住宿
    assert len(maps.calls) == 20 and sum(store.usage.values()) == 20


def test_far_origin_adds_station_hotels_and_no_shared_scooter(client, auth, maps):
    trip = {**TRIP, "origin": {"address": "台北市中正區北平西路3號", "departAt": "07:00"}}
    plan = _plan(client, auth, maps, trip)
    first = plan["legs"][0]
    shared = next(o for o in first["options"] if o["mode"] == "shared-scooter")
    assert shared["available"] is False
    assert plan["stay"]["station"]["label"] == "台南車站" and plan["stay"]["station"]["hotels"]


def test_overlapping_bookings_are_flagged(client, auth, maps):
    trip = {**TRIP, "bookings": [TRIP["bookings"][0], {**TRIP["bookings"][1], "start": "11:20"}]}
    plan = _plan(client, auth, maps, trip)
    assert plan["legs"][1]["feasible"] is False
    assert any("對不上" in w for w in plan["warnings"])


def test_transit_skipped_when_date_too_far(client, auth, maps, store):
    plan = _plan(client, auth, maps, {**TRIP, "date": "2027-06-01"})
    bus = next(o for o in plan["legs"][0]["options"] if o["mode"] == "bus")
    assert bus["available"] is False and "100 天" in bus["reason"]
    assert all(call[2]["travelMode"] != "TRANSIT" for call in maps.calls if "computeRoutes" in call[1])
    assert any("100 天" in w for w in plan["warnings"])


def test_plan_saved_trip_with_room_from_catalog(client, auth, maps):
    room = client.post("/api/rooms", headers=auth, json={
        "county": "tainan", "studioName": "範例工作室", "name": "範例主題",
        "durationMin": 75, "address": "台南市中西區A路1號",
    }).get_json()
    trip = {**TRIP, "bookings": [{"roomId": room["id"], "start": "10:00"}]}
    saved = client.post("/api/trips", json=trip, headers=auth).get_json()
    maps.handler = handler
    plan = client.post(f"/api/trips/{saved['id']}/plan", headers=auth).get_json()
    assert plan["stops"][1]["label"] == "範例工作室・範例主題" and plan["stops"][1]["end"] == "11:15"


def test_deleted_room_and_missing_key(client, auth, maps):
    trip = {**TRIP, "bookings": [{"roomId": 999, "start": "10:00"}]}
    response = client.post("/api/plan", json=trip, headers=auth)
    assert response.status_code == 400 and "刪除" in response.get_json()["error"]

    def no_key(*_):
        raise NotConfigured("後端還沒設定 GOOGLE_MAPS_SERVER_KEY")
    maps.handler = no_key
    assert client.post("/api/plan", json=TRIP, headers=auth).status_code == 503


def test_quota_is_reserved_before_calling_google(client, auth, maps, store):
    user_id = next(iter(store.users))
    store.usage[(user_id, NOW.date())] = 90
    maps.handler = handler
    response = client.post("/api/plan", json=TRIP, headers=auth)
    assert response.status_code == 429 and maps.calls == []
