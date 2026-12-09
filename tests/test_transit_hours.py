from datetime import datetime, timedelta

import pytest

from plan_utils import hours, transit
from plan_utils.clock import TW, minutes_text, parse_rfc3339, rfc3339, seconds


def test_minutes_text_uses_hours_for_long_durations():
    # 跟前端 js/format.js 的 minutesText 一樣；走路兩天的距離不要寫成「4589 分」。
    assert minutes_text(45) == "45 分"
    assert minutes_text(60) == "1 小時"
    assert minutes_text(65) == "1 小時 5 分"
    assert minutes_text(4589) == "76 小時 29 分"
    assert minutes_text(-3) == "0 分"

T0 = datetime(2026, 12, 20, 9, 0, tzinfo=TW)


def z(moment: datetime) -> str:
    return rfc3339(moment)


def ride(vehicle_type, minutes_from_t0, ride_minutes, name="", agency="", short=""):
    depart = T0 + timedelta(minutes=minutes_from_t0)
    return {
        "staticDuration": f"{ride_minutes * 60}s",
        "transitDetails": {
            "stopDetails": {
                "departureTime": z(depart),
                "arrivalTime": z(depart + timedelta(minutes=ride_minutes)),
                "departureStop": {"name": f"{name or vehicle_type}上車站"},
                "arrivalStop": {"name": f"{name or vehicle_type}下車站"},
            },
            "transitLine": {
                "name": name,
                "nameShort": short,
                "vehicle": {"type": vehicle_type, "name": {"text": ""}},
                "agencies": [{"name": agency}] if agency else [],
            },
        },
    }


def walk(minutes):
    return {"staticDuration": f"{minutes * 60}s"}


def route(*steps, duration_minutes=0):
    return {"duration": f"{duration_minutes * 60}s", "distanceMeters": 1000,
            "polyline": {"encodedPolyline": "xyz"}, "legs": [{"steps": list(steps)}]}


@pytest.mark.parametrize("vehicle, name, agency, expected", [
    ("SUBWAY", "板南線", "", "mrt"),
    ("BUS", "捷運接駁公車", "", "bus"),
    ("RAIL", "桃園機場捷運", "", "mrt"),
    ("HIGH_SPEED_TRAIN", "", "", "hsr"),
    ("HEAVY_RAIL", "區間車", "", "tra"),
    ("RAIL", "", "台灣高速鐵路", "hsr"),
    ("TRAM", "安坑輕軌", "", "mrt"),
    ("FERRY", "", "", None),
])
def test_classify(vehicle, name, agency, expected):
    step = ride(vehicle, 0, 10, name=name, agency=agency)
    assert transit.classify(step["transitDetails"]) == expected


@pytest.mark.parametrize("vehicle, name, short, expected", [
    # 2026-12-09 Google 對台北捷運實際回的樣子：短名是英文，全名才是中文。
    ("SUBWAY", "淡水信義線", "Tamsui-Xinyi Line", "淡水信義線"),
    ("BUS", "天母-青年公園", "中山幹線", "中山幹線"),
    ("BUS", "示範站-範例站", "42", "42"),
    ("BUS", "示範站-範例站", "R10", "R10"),  # 公車的英文短名就是路線號碼，不換
    ("HIGH_SPEED_TRAIN", "", "高鐵", "高鐵"),
    ("SUBWAY", "Bannan Line", "BL", "BL"),  # 全名也沒有中文，就維持短名
    ("SUBWAY", "板南線", "", "板南線"),
])
def test_line_name(vehicle, name, short, expected):
    details = ride(vehicle, 0, 10, name=name, short=short)["transitDetails"]
    assert transit.line_name(details["transitLine"], transit.classify(details)) == expected


def test_summarize_shows_chinese_mrt_line_name():
    r = route(walk(3), ride("SUBWAY", 5, 12, name="淡水信義線", short="Tamsui-Xinyi Line"), walk(4))
    assert transit.summarize(r, T0).lines == ("淡水信義線",)


def test_summarize_mixed_route_uses_timetable_times():
    r = route(walk(5), ride("HIGH_SPEED_TRAIN", 10, 100, short="高鐵"), walk(2),
              ride("BUS", 115, 20, short="H31"), walk(3))
    summary = transit.summarize(r, T0)
    assert summary.category == "hsr"
    assert summary.mixed is True
    assert summary.transfers == 1
    assert summary.leave_at == T0 + timedelta(minutes=5)
    assert summary.arrive_at == T0 + timedelta(minutes=138)
    assert summary.lines == ("高鐵", "H31")
    assert summary.travel_min == 133


def test_walk_only_and_too_early_routes_are_dropped():
    assert transit.summarize(route(walk(30), duration_minutes=30), T0) is None
    early = route(walk(10), ride("BUS", 0, 20))  # 要 08:50 出門才趕得上
    assert transit.summarize(early, T0) is None


def test_best_by_category_prefers_earliest_arrival():
    slow_bus = route(ride("BUS", 0, 50, short="1"))
    fast_bus = route(ride("BUS", 10, 30, short="2"))
    mrt = route(ride("SUBWAY", 5, 20, short="紅線"))
    best = transit.best_by_category([slow_bus, fast_bus, mrt], T0)
    assert best["bus"].lines == ("2",)
    assert best["mrt"].arrive_at == T0 + timedelta(minutes=25)


def test_clock_helpers():
    assert seconds("754s") == 754 and seconds("12.5s") == 13 and seconds(None) is None
    parsed = parse_rfc3339("2026-12-20T01:00:00.123456789Z")
    assert parsed == datetime(2026, 12, 20, 9, 0, 0, 123456, tzinfo=TW)


WEEKDAYS_10_TO_22_CLOSED_MONDAY = [
    {"open": {"day": d, "hour": 10, "minute": 0}, "close": {"day": d, "hour": 22, "minute": 0}}
    for d in (0, 2, 3, 4, 5, 6)
]


def test_opening_hours():
    sunday_noon = datetime(2026, 12, 20, 12, 0, tzinfo=TW)  # 2026-12-20 是星期日
    monday_noon = sunday_noon + timedelta(days=1)
    assert hours.google_weekday(sunday_noon) == 0
    assert hours.is_open_at(WEEKDAYS_10_TO_22_CLOSED_MONDAY, sunday_noon) is True
    assert hours.is_open_at(WEEKDAYS_10_TO_22_CLOSED_MONDAY, monday_noon) is False
    assert hours.is_open_at(None, sunday_noon) is None
    assert hours.closed_weekdays(WEEKDAYS_10_TO_22_CLOSED_MONDAY) == [1]
    always = [{"open": {"day": 0, "hour": 0, "minute": 0}}]
    assert hours.is_open_at(always, monday_noon) is True
    assert hours.closed_weekdays(always) == []


def test_overnight_hours_wrap_the_week():
    saturday_night = [{"open": {"day": 6, "hour": 20, "minute": 0}, "close": {"day": 0, "hour": 2, "minute": 0}}]
    sunday_1am = datetime(2026, 12, 20, 1, 0, tzinfo=TW)
    assert hours.is_open_at(saturday_night, sunday_1am) is True
    assert hours.is_open_at(saturday_night, sunday_1am + timedelta(hours=2)) is False
