"""
測試用的假資料庫、假 Google、假 PTT、假登入驗證。

FakeStore 的方法名稱與回傳格式要跟 db/store.py 的 PgStore 一致（列是 dict、
鍵是資料表欄位名稱、日期是 date／datetime），路由才分不出真假。
"""

from __future__ import annotations

import copy
import itertools
import threading
from datetime import date, datetime, timedelta

from db.studios import order_stale
from errors import Forbidden, Unauthorized

ROOM_COLUMNS = (
    "county", "studio_name", "name", "category", "tags", "players_min", "players_max",
    "duration_min", "difficulty", "difficulty_raw", "price_from", "address", "place_id",
    "official_url", "escape_bar_url", "source_url", "checked_on", "notes",
)


def _date(value):
    return date.fromisoformat(value) if isinstance(value, str) else value


class FakeStore:
    def __init__(self, now):
        self.now = now
        self.users: dict[int, dict] = {}
        self.sessions: dict[str, dict] = {}
        self.usage: dict[tuple, int] = {}
        self.ptt: dict[str, tuple] = {}
        self.studios: dict[str, dict] = {}
        self.refresh: dict[str, datetime] = {}
        self.rooms: dict[int, dict] = {}
        self.trips: dict[int, dict] = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    def ping(self) -> None:
        return None

    # -- 使用者 ---------------------------------------------------------
    def upsert_user(self, *, email, google_sub, name):
        for user in self.users.values():
            if user["google_sub"] == google_sub:
                user.update(email=email, name=name)
                return {k: user[k] for k in ("id", "email", "name")}
        for user in self.users.values():
            if user["email"] == email:
                if user["google_sub"] is not None:
                    raise Forbidden("這個 email 已經綁定另一個 Google 帳號，請聯絡架站的人。")
                user.update(google_sub=google_sub, name=name)
                return {k: user[k] for k in ("id", "email", "name")}
        uid = next(self._ids)
        self.users[uid] = {"id": uid, "email": email, "google_sub": google_sub, "name": name}
        return {"id": uid, "email": email, "name": name}

    def create_session(self, user_id, token_hash, idle_days):
        self.sessions[token_hash] = {"user_id": user_id, "last_used": self.now()}

    def resolve_session(self, token_hash, idle_days):
        session = self.sessions.get(token_hash)
        if session is None or session["last_used"] <= self.now() - timedelta(days=idle_days):
            return None
        user = self.users[session["user_id"]]
        return {k: user[k] for k in ("id", "email", "name")}

    def delete_session(self, token_hash):
        self.sessions.pop(token_hash, None)

    # -- 用量與快取 -----------------------------------------------------
    def reserve_google_calls(self, user_id, day, calls, limit):
        with self._lock:
            used = self.usage.get((user_id, day), 0)
            if used + calls > limit:
                return False
            self.usage[(user_id, day)] = used + calls
            return True

    def get_ptt(self, query, max_age_seconds):
        cached = self.ptt.get(query)
        if cached is None or cached[1] <= self.now() - timedelta(seconds=max_age_seconds):
            return None
        return copy.deepcopy(cached[0])

    def put_ptt(self, query, results):
        self.ptt[query] = (copy.deepcopy(results), self.now())

    # -- 工作室 ---------------------------------------------------------
    def studio_counts(self):
        counts: dict[str, int] = {}
        for studio in self.studios.values():
            if studio["active"]:
                counts[studio["county"]] = counts.get(studio["county"], 0) + 1
        return counts

    def county_refresh_times(self):
        return dict(self.refresh)

    def stale_counties(self, older_than):
        return order_stale(self.county_refresh_times(), older_than)

    def save_studio_scan(self, county, place_ids, day, deactivate_before, at):
        for place_id in place_ids:
            current = self.studios.get(place_id)
            first = current["first_seen"] if current else day
            self.studios[place_id] = {"county": county, "first_seen": first, "last_seen": day, "active": True}
        for studio in self.studios.values():
            if studio["county"] == county and studio["active"] and studio["last_seen"] < deactivate_before:
                studio["active"] = False
        self.refresh[county] = at

    # -- 密室 -----------------------------------------------------------
    def _visible(self, row):
        return row["deleted_at"] is None

    def list_rooms(self, county=None):
        rows = [r for r in self.rooms.values() if self._visible(r) and (county is None or r["county"] == county)]
        rows.sort(key=lambda r: (r["county"], r["studio_name"], r["name"]))
        return copy.deepcopy(rows)

    def get_room(self, room_id):
        row = self.rooms.get(room_id)
        return copy.deepcopy(row) if row and self._visible(row) else None

    def get_rooms(self, room_ids):
        return {rid: row for rid in room_ids if (row := self.get_room(rid)) is not None}

    def _room_values(self, fields):
        values = {column: copy.deepcopy(fields.get(column)) for column in ROOM_COLUMNS}
        values["checked_on"] = _date(values["checked_on"])
        values["tags"] = list(values["tags"] or [])
        return values

    def create_room(self, fields, user_id):
        rid = next(self._ids)
        now = self.now()
        self.rooms[rid] = {
            "id": rid, **self._room_values(fields), "seed_key": None, "created_by": user_id,
            "updated_by": user_id, "created_at": now, "updated_at": now, "deleted_at": None,
        }
        return self.get_room(rid)

    def update_room(self, room_id, fields, user_id):
        row = self.rooms.get(room_id)
        if row is None or not self._visible(row):
            return None
        row.update(self._room_values(fields), updated_by=user_id, updated_at=self.now())
        return self.get_room(room_id)

    def delete_room(self, room_id, user_id):
        row = self.rooms.get(room_id)
        if row is None or not self._visible(row):
            return False
        row.update(deleted_at=self.now(), updated_by=user_id)
        return True

    def room_counts(self):
        counts: dict[str, int] = {}
        for row in self.rooms.values():
            if self._visible(row):
                counts[row["county"]] = counts.get(row["county"], 0) + 1
        return counts

    def upsert_seed_rooms(self, rows):
        written = 0
        for seed in rows:
            existing = next((r for r in self.rooms.values() if r["seed_key"] == seed["seed_key"]), None)
            if existing is None:
                rid = next(self._ids)
                now = self.now()
                self.rooms[rid] = {
                    "id": rid, **self._room_values(seed), "seed_key": seed["seed_key"], "created_by": None,
                    "updated_by": None, "created_at": now, "updated_at": now, "deleted_at": None,
                }
                written += 1
            elif existing["updated_by"] is None and existing["deleted_at"] is None:
                existing.update(self._room_values(seed), updated_at=self.now())
                written += 1
        return written

    # -- 行程 -----------------------------------------------------------
    def list_trips(self, owner_id):
        rows = [t for t in self.trips.values() if t["owner_id"] == owner_id]
        rows.sort(key=lambda t: (t["trip_date"], t["id"]), reverse=True)
        return copy.deepcopy(rows)

    def get_trip(self, trip_id, owner_id):
        row = self.trips.get(trip_id)
        return copy.deepcopy(row) if row and row["owner_id"] == owner_id else None

    def create_trip(self, owner_id, trip):
        tid = next(self._ids)
        now = self.now()
        self.trips[tid] = {
            "id": tid, "owner_id": owner_id, "title": trip["title"], "trip_date": _date(trip["date"]),
            "county": trip["county"], "data": copy.deepcopy(trip["data"]), "created_at": now, "updated_at": now,
        }
        return self.get_trip(tid, owner_id)

    def update_trip(self, trip_id, owner_id, trip):
        row = self.trips.get(trip_id)
        if row is None or row["owner_id"] != owner_id:
            return None
        row.update(title=trip["title"], trip_date=_date(trip["date"]), county=trip["county"],
                   data=copy.deepcopy(trip["data"]), updated_at=self.now())
        return self.get_trip(trip_id, owner_id)

    def delete_trip(self, trip_id, owner_id):
        row = self.trips.get(trip_id)
        if row is None or row["owner_id"] != owner_id:
            return False
        del self.trips[trip_id]
        return True


class FakeMaps:
    """記下每一次呼叫，回應交給 handler(method, url, body_or_params, field_mask) 決定。"""

    configured = True

    def __init__(self, handler=None):
        self.calls: list[tuple] = []
        self.handler = handler or (lambda method, url, body, mask: {})
        self._lock = threading.Lock()

    def post(self, url, body, field_mask):
        with self._lock:
            self.calls.append(("POST", url, copy.deepcopy(body), field_mask))
        return self.handler("POST", url, body, field_mask)

    def get(self, url, params, field_mask):
        with self._lock:
            self.calls.append(("GET", url, dict(params), field_mask))
        return self.handler("GET", url, params, field_mask)


class FakePtt:
    def __init__(self, results=None, error=None):
        self.results = results or []
        self.error = error
        self.queries: list[str] = []

    def search(self, query):
        self.queries.append(query)
        if self.error:
            raise self.error
        return copy.deepcopy(self.results)


def fake_verify(credential):
    """測試用的 credential 寫成 "ok|email|sub"。"""
    if not isinstance(credential, str) or not credential.startswith("ok|"):
        raise Unauthorized("Google 登入驗證失敗，請重新登入。")
    _, email, sub = credential.split("|")
    return {"sub": sub, "email": email.lower(), "name": email.split("@")[0]}
