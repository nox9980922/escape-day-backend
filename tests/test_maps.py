from datetime import datetime, timedelta

import pytest

from errors import NotConfigured, QuotaExceeded, UpstreamError
from maps_utils import client as maps_client
from maps_utils import places, routes
from plan_utils.clock import TW

NOW = datetime(2026, 12, 8, 10, 0, tzinfo=TW)
A = {"query": "台南車站", "placeId": None}
B = {"query": "某地", "placeId": "ChIJexamplePlaceId123"}


def test_drive_body_future_and_past():
    future = routes.request_body(A, B, travel_mode="DRIVE", departure=NOW + timedelta(days=3), now=NOW)
    assert future["origin"] == {"address": "台南車站"}
    assert future["destination"] == {"placeId": "ChIJexamplePlaceId123"}
    assert future["routingPreference"] == "TRAFFIC_AWARE"
    assert future["departureTime"] == "2026-12-11T02:00:00Z"
    past = routes.request_body(A, B, travel_mode="TWO_WHEELER", departure=NOW - timedelta(hours=1), now=NOW)
    assert "departureTime" not in past and past["routingPreference"] == "TRAFFIC_AWARE"


def test_walk_and_transit_bodies():
    walk = routes.request_body(A, B, travel_mode="WALK", departure=NOW + timedelta(hours=1), now=NOW)
    assert "routingPreference" not in walk and "departureTime" not in walk
    transit = routes.request_body(A, B, travel_mode="TRANSIT", departure=NOW + timedelta(hours=1), now=NOW,
                                  transit_modes=("BUS",), alternatives=True)
    assert transit["transitPreferences"] == {"allowedTravelModes": ["BUS"]}
    assert transit["computeAlternativeRoutes"] is True
    old = routes.request_body(A, B, travel_mode="TRANSIT", departure=NOW - timedelta(days=30), now=NOW)
    assert "departureTime" not in old


def test_parse_place_and_routing():
    data = {
        "places": [{
            "id": "p1", "displayName": {"text": "某店"}, "formattedAddress": "台南市",
            "location": {"latitude": 23.0, "longitude": 120.2}, "rating": 4.5, "userRatingCount": 900,
            "regularOpeningHours": {"periods": [], "weekdayDescriptions": ["星期一: 休息"]},
        }],
        "routingSummaries": [{"legs": [{"duration": "300s", "distanceMeters": 900}, {"duration": "600s"}]}],
    }
    [item] = places.with_routing(data)
    assert item["place"]["name"] == "某店" and item["place"]["location"] == {"lat": 23.0, "lng": 120.2}
    assert item["legs"] == [{"seconds": 300, "meters": 900}, {"seconds": 600, "meters": None}]


def test_parse_reviews_keeps_original_text():
    raw = {"reviews": [
        {"text": {"text": "translated", "languageCode": "en"},
         "originalText": {"text": "原文評論", "languageCode": "zh-Hant"},
         "rating": 5, "relativePublishTimeDescription": "2 週前",
         "authorAttribution": {"displayName": "某人", "uri": "https://www.google.com/maps/contrib/1"},
         "googleMapsUri": "https://www.google.com/maps/reviews/1"},
        {"text": {"text": "only text"}},
    ]}
    first, second = places.parse_reviews(raw)
    assert first["text"] == "原文評論" and first["author"] == "某人" and first["language"] == "zh-Hant"
    assert second["text"] == "only text" and second["author"] == "Google 使用者"


def test_client_without_key():
    with pytest.raises(NotConfigured):
        maps_client.MapsClient("").post(routes.ROUTES_URL, {}, "routes.duration")


class _Response:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body

    def json(self):
        return self._body


@pytest.mark.parametrize("status, body, kind", [
    (403, {"error": {"status": "PERMISSION_DENIED", "message": "API not enabled"}}, NotConfigured),
    (429, {"error": {"status": "RESOURCE_EXHAUSTED"}}, QuotaExceeded),
    (400, {"error": {"status": "INVALID_ARGUMENT", "message": "Invalid departureTime"}}, UpstreamError),
    (500, {}, UpstreamError),
])
def test_error_mapping(status, body, kind):
    error = maps_client._error(_Response(status, body), routes.ROUTES_URL)
    assert isinstance(error, kind)
    assert "test-key" not in error.message
