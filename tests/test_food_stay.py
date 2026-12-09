from datetime import datetime

from plan_utils import food, stay
from plan_utils.clock import TW

LEAVE = datetime(2026, 12, 20, 11, 30, tzinfo=TW)  # 星期日
OPEN_ALL_DAY = [{"open": {"day": 0, "hour": 0, "minute": 0}}]
CLOSED_SUNDAY = [{"open": {"day": 1, "hour": 11, "minute": 0}, "close": {"day": 1, "hour": 20, "minute": 0}}]


def place(pid, rating=4.6, count=2000, types=("restaurant",), periods=OPEN_ALL_DAY, lat=23.0, lng=120.2,
          status="OPERATIONAL"):
    return {"id": pid, "name": f"店{pid}", "address": "台南市", "location": {"lat": lat, "lng": lng},
            "rating": rating, "ratingCount": count, "mapsUrl": f"https://maps.google.com/?cid={pid}",
            "website": "", "status": status, "types": list(types), "primaryType": "", "periods": periods,
            "weekdayText": []}


def along(p, to_place=300, to_end=900):
    return {"place": p, "legs": [{"seconds": to_place, "meters": 1}, {"seconds": to_end, "meters": 1}]}


def test_along_route_filters_and_ranks():
    results = [
        along(place("a", rating=4.8, count=900)),
        along(place("b", rating=4.2)),                       # 評分不夠
        along(place("c", count=300)),                        # 評論不夠
        along(place("d"), to_place=900, to_end=900),         # 繞路 20 分
        along(place("e", periods=CLOSED_SUNDAY)),            # 經過時沒開
        along(place("f", types=("lodging",))),               # 不是吃的
        along(place("g", rating=4.4, count=30000)),
        along(place("h", rating=4.5, count=5000, periods=None)),
        along(place("i", rating=4.3, count=600)),
        along(place("j", status="CLOSED_PERMANENTLY")),
    ]
    picked = food.along_route(results, direct_seconds=1100, leave_at=LEAVE)
    assert [p["placeId"] for p in picked] == ["g", "h", "a"]
    assert picked[0]["detourMin"] == 2
    assert picked[0]["passAt"] == "11:35"
    assert picked[1]["openKnown"] is False


def test_nearby_only_within_500m():
    center = (23.0, 120.2)
    near = place("near", lat=23.003, lng=120.2)   # 約 330 公尺
    far = place("far", lat=23.01, lng=120.2)      # 約 1.1 公里
    picked = food.nearby([near, far], center=center, at=LEAVE)
    assert [p["placeId"] for p in picked] == ["near"]
    assert 300 <= picked[0]["distanceM"] <= 340


def test_stay_rank():
    center = (23.0, 120.2)
    results = [
        {"place": place("h1", rating=4.5, count=800, types=("lodging",), lat=23.005), "legs": [{"seconds": 420}]},
        {"place": place("h2", rating=3.9, count=5000, types=("lodging",)), "legs": []},
        {"place": place("h3", rating=4.9, count=12, types=("lodging",)), "legs": []},
        {"place": place("h4", rating=4.4, count=3000, types=("lodging",), lat=23.03), "legs": []},  # 3.3 公里
        {"place": place("h5", rating=4.2, count=1500, types=("lodging",), lat=23.001), "legs": []},
    ]
    ranked = stay.rank(results, center)
    assert [h["placeId"] for h in ranked] == ["h1", "h5"]
    assert ranked[0]["walkMin"] == 7
