import pytest

from errors import BadRequest
from plan_utils.room_input import clean_room
from plan_utils.trip_input import clean_trip

ROOM = {
    "county": "taipei",
    "studioName": "範例工作室",
    "name": "範例主題",
    "category": "密室逃脫",
    "tags": ["劇情", "機關", "劇情"],
    "playersMin": 2,
    "playersMax": "6",
    "durationMin": 90,
    "difficulty": "expert",
    "officialUrl": "https://example.com/rooms/1",
    "escapeBarUrl": "https://escape.bar/game/123",
    "checkedOn": "2026-12-08",
}


def test_clean_room_ok():
    fields = clean_room(ROOM)
    assert fields["tags"] == ["劇情", "機關"]
    assert fields["players_max"] == 6
    assert fields["checked_on"] == "2026-12-08"
    assert fields["place_id"] is None


@pytest.mark.parametrize("change, message", [
    ({"name": ""}, "密室名稱"),
    ({"county": "atlantis"}, "縣市"),
    ({"tags": ["不存在的標籤"]}, "標籤"),
    ({"playersMin": 8, "playersMax": 4}, "最少人數"),
    ({"durationMin": 5}, "時數"),
    ({"officialUrl": "javascript:alert(1)"}, "網址"),
    ({"escapeBarUrl": "https://escape.bar/games?city=101"}, "逃脫吧網址"),
    ({"checkedOn": "08/12/2026"}, "YYYY-MM-DD"),
    ({"difficulty": "god"}, "難度"),
    ({"playersMin": True}, "數字"),
])
def test_clean_room_rejects(change, message):
    with pytest.raises(BadRequest, match=message):
        clean_room({**ROOM, **change})


TRIP = {
    "title": "台南刷兩間",
    "date": "2026-12-20",
    "county": "tainan",
    "origin": {"address": "台南車站", "departAt": "09:00"},
    "bookings": [
        {"address": "台南市中西區某路 2 號", "label": "第二間", "start": "13:00", "durationMin": 60},
        {"roomId": 3, "start": "10:00"},
    ],
}


def test_clean_trip_ok_and_sorted():
    trip = clean_trip(TRIP)
    data = trip["data"]
    assert [b["start"] for b in data["bookings"]] == ["10:00", "13:00"]
    assert data["arriveEarlyMin"] == 15
    assert data["origin"] == {"label": "", "address": "台南車站", "placeId": None, "departAt": "09:00"}
    assert data["end"] is None
    assert data["modes"][0] == "scooter" and len(data["modes"]) == 8


@pytest.mark.parametrize("change, message", [
    ({"date": "2026-13-01"}, "日期"),
    ({"county": "nowhere"}, "縣市"),
    ({"bookings": []}, "至少"),
    ({"bookings": [{"start": "10:00"}]}, "選密室"),
    ({"bookings": [{"roomId": 1, "start": "25:00"}]}, "HH:MM"),
    ({"bookings": [{"roomId": 1, "start": "10:00"}] * 9}, "最多"),
    ({"origin": {"address": "台南車站"}}, "出發時間"),
    ({"modes": ["teleport"]}, "交通方式"),
    ({"modes": []}, "至少要選"),
    ({"arriveEarlyMin": 90}, "提早"),
])
def test_clean_trip_rejects(change, message):
    with pytest.raises(BadRequest, match=message):
        clean_trip({**TRIP, **change})


def test_empty_origin_means_none():
    trip = clean_trip({**TRIP, "origin": {"address": "", "departAt": ""}})
    assert trip["data"]["origin"] is None
