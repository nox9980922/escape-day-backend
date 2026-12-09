"""
路由用的資料庫介面：每個方法自己開一條連線、做完就關（見 connection.py）。

測試用 tests/fakes.py 的 FakeStore 換掉這個類別，兩邊的方法名稱與回傳格式要一致：
回傳的列都是 dict，鍵是資料表的欄位名稱，日期是 date／datetime。
"""

from __future__ import annotations

from datetime import date, datetime

from db import rooms, studios, trips, usage, users
from db.connection import Database


class PgStore:
    def __init__(self, database: Database):
        self._db = database

    def _run(self, fn, *args, **kwargs):
        with self._db.connection() as conn:
            return fn(conn, *args, **kwargs)

    # -- 健康檢查 -------------------------------------------------------
    def ping(self) -> None:
        def _ping(conn):
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        self._run(_ping)

    # -- 使用者 ---------------------------------------------------------
    def upsert_user(self, *, email: str, google_sub: str, name: str) -> dict:
        return self._run(users.upsert_user, email=email, google_sub=google_sub, name=name)

    def create_session(self, user_id: int, token_hash: str, idle_days: int) -> None:
        self._run(users.create_session, user_id, token_hash, idle_days)

    def resolve_session(self, token_hash: str, idle_days: int) -> dict | None:
        return self._run(users.resolve_session, token_hash, idle_days)

    def delete_session(self, token_hash: str) -> None:
        self._run(users.delete_session, token_hash)

    # -- 用量與快取 -----------------------------------------------------
    def reserve_google_calls(self, user_id: int, day: date, calls: int, limit: int) -> bool:
        return self._run(usage.reserve_google_calls, user_id, day, calls, limit)

    def get_ptt(self, query: str, max_age_seconds: int) -> list | None:
        return self._run(usage.get_ptt, query, max_age_seconds)

    def put_ptt(self, query: str, results: list) -> None:
        self._run(usage.put_ptt, query, results)

    # -- 工作室 ---------------------------------------------------------
    def studio_counts(self) -> dict[str, int]:
        return self._run(studios.studio_counts)

    def county_refresh_times(self) -> dict[str, datetime]:
        return self._run(studios.county_refresh_times)

    def stale_counties(self, older_than: datetime) -> list[str]:
        return studios.order_stale(self.county_refresh_times(), older_than)

    def save_studio_scan(self, county: str, place_ids: set[str], day: date, deactivate_before: date,
                         at: datetime) -> None:
        self._run(studios.save_scan, county, place_ids, day, deactivate_before, at)

    # -- 密室 -----------------------------------------------------------
    def list_rooms(self, county: str | None = None) -> list[dict]:
        return self._run(rooms.list_rooms, county)

    def get_room(self, room_id: int) -> dict | None:
        return self._run(rooms.get_room, room_id)

    def get_rooms(self, room_ids: list[int]) -> dict[int, dict]:
        return self._run(rooms.get_rooms, room_ids)

    def create_room(self, fields: dict, user_id: int) -> dict:
        return self._run(rooms.create_room, fields, user_id)

    def update_room(self, room_id: int, fields: dict, user_id: int) -> dict | None:
        return self._run(rooms.update_room, room_id, fields, user_id)

    def delete_room(self, room_id: int, user_id: int) -> bool:
        return self._run(rooms.delete_room, room_id, user_id)

    def room_counts(self) -> dict[str, int]:
        return self._run(rooms.room_counts)

    def upsert_seed_rooms(self, rows: list[dict]) -> int:
        return self._run(rooms.upsert_seed, rows)

    # -- 行程 -----------------------------------------------------------
    def list_trips(self, owner_id: int) -> list[dict]:
        return self._run(trips.list_trips, owner_id)

    def get_trip(self, trip_id: int, owner_id: int) -> dict | None:
        return self._run(trips.get_trip, trip_id, owner_id)

    def create_trip(self, owner_id: int, trip: dict) -> dict:
        return self._run(trips.create_trip, owner_id, trip)

    def update_trip(self, trip_id: int, owner_id: int, trip: dict) -> dict | None:
        return self._run(trips.update_trip, trip_id, owner_id, trip)

    def delete_trip(self, trip_id: int, owner_id: int) -> bool:
        return self._run(trips.delete_trip, trip_id, owner_id)
