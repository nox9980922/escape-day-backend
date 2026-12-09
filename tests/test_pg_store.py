"""
真的連 Postgres 測 SQL。沒有設定 TEST_DATABASE_URL 就整個略過。

★ 一定要用「專門給測試的空資料庫」（例如 Neon 另開一個 branch），不要指向正式資料庫：
  這裡會清空所有資料表。

    $env:TEST_DATABASE_URL = "postgresql://..."
    .venv\\Scripts\\python -m pytest tests/test_pg_store.py
"""

import os
from datetime import date, datetime, timedelta

import pytest

from errors import Forbidden
from plan_utils.clock import TW

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="沒有設定 TEST_DATABASE_URL，略過資料庫測試")


@pytest.fixture
def pg():
    from db.connection import Database
    from db.store import PgStore

    store = PgStore(Database(URL, 2))
    with store._db.connection() as conn, conn.cursor() as cur:
        cur.execute("TRUNCATE users, sessions, studios, county_refresh, rooms, trips, google_usage, ptt_cache "
                    "RESTART IDENTITY CASCADE")
    return store


def test_users_and_sessions(pg):
    user = pg.upsert_user(email="a@example.com", google_sub="sub-a", name="A")
    again = pg.upsert_user(email="a2@example.com", google_sub="sub-a", name="A2")
    assert again["id"] == user["id"] and again["email"] == "a2@example.com"
    with pytest.raises(Forbidden):
        pg.upsert_user(email="a2@example.com", google_sub="sub-other", name="X")
    pg.create_session(user["id"], "h" * 64, 90)
    assert pg.resolve_session("h" * 64, 90)["id"] == user["id"]
    pg.delete_session("h" * 64)
    assert pg.resolve_session("h" * 64, 90) is None


def test_usage_is_atomic(pg):
    user = pg.upsert_user(email="b@example.com", google_sub="sub-b", name="B")
    day = date(2026, 12, 8)
    assert pg.reserve_google_calls(user["id"], day, 8, 10)
    assert not pg.reserve_google_calls(user["id"], day, 3, 10)
    assert pg.reserve_google_calls(user["id"], day, 2, 10)


def test_rooms_trips_studios_and_ptt(pg):
    user = pg.upsert_user(email="c@example.com", google_sub="sub-c", name="C")
    fields = {"county": "tainan", "studio_name": "S", "name": "R", "category": "密室逃脫", "tags": [],
              "players_min": 2, "players_max": 6, "duration_min": 90, "difficulty": "expert", "difficulty_raw": "",
              "price_from": None, "address": "", "place_id": None, "official_url": "", "escape_bar_url": "",
              "source_url": "", "checked_on": "2026-12-08", "notes": ""}
    room = pg.create_room(fields, user["id"])
    assert room["tags"] == [] and room["checked_on"] == date(2026, 12, 8)
    assert pg.update_room(room["id"], {**fields, "tags": ["劇情"]}, user["id"])["tags"] == ["劇情"]
    assert pg.room_counts() == {"tainan": 1}
    assert pg.delete_room(room["id"], user["id"]) and pg.get_room(room["id"]) is None

    seed = {**fields, "seed_key": "tainan/s/r"}
    assert pg.upsert_seed_rooms([seed]) == 1 and pg.upsert_seed_rooms([seed]) == 1

    trip = {"title": "T", "date": "2026-12-20", "county": "tainan", "data": {"bookings": []}}
    saved = pg.create_trip(user["id"], trip)
    assert pg.get_trip(saved["id"], user["id"])["data"] == {"bookings": []}
    assert pg.get_trip(saved["id"], user["id"] + 1) is None

    now = datetime(2026, 12, 8, 10, tzinfo=TW)
    pg.save_studio_scan("tainan", {"p1", "p2"}, now.date(), now.date() - timedelta(days=21), now)
    assert pg.studio_counts() == {"tainan": 2}
    assert "tainan" not in pg.stale_counties(now - timedelta(days=7))

    pg.put_ptt("q", [{"title": "t"}])
    assert pg.get_ptt("q", 60) == [{"title": "t"}]
