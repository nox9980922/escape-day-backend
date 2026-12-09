"""
行程（trips）。每個人只看得到、改得到自己的行程。
"""

from __future__ import annotations

from datetime import date

from psycopg.types.json import Jsonb

_SELECT = "SELECT id, owner_id, title, trip_date, county, data, created_at, updated_at FROM trips"
LIST_LIMIT = 200


def list_trips(conn, owner_id: int) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(_SELECT + " WHERE owner_id = %s ORDER BY trip_date DESC, id DESC LIMIT %s", (owner_id, LIST_LIMIT))
        return cur.fetchall()


def get_trip(conn, trip_id: int, owner_id: int) -> dict | None:
    with conn.cursor() as cur:
        cur.execute(_SELECT + " WHERE id = %s AND owner_id = %s", (trip_id, owner_id))
        return cur.fetchone()


def create_trip(conn, owner_id: int, trip: dict) -> dict:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO trips (owner_id, title, trip_date, county, data) VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (owner_id, trip["title"], date.fromisoformat(trip["date"]), trip["county"], Jsonb(trip["data"])),
        )
        trip_id = cur.fetchone()["id"]
    return get_trip(conn, trip_id, owner_id)


def update_trip(conn, trip_id: int, owner_id: int, trip: dict) -> dict | None:
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE trips SET title = %s, trip_date = %s, county = %s, data = %s, updated_at = now()
             WHERE id = %s AND owner_id = %s
            RETURNING id
            """,
            (trip["title"], date.fromisoformat(trip["date"]), trip["county"], Jsonb(trip["data"]), trip_id, owner_id),
        )
        if cur.fetchone() is None:
            return None
    return get_trip(conn, trip_id, owner_id)


def delete_trip(conn, trip_id: int, owner_id: int) -> bool:
    with conn.cursor() as cur:
        cur.execute("DELETE FROM trips WHERE id = %s AND owner_id = %s", (trip_id, owner_id))
        return cur.rowcount == 1
