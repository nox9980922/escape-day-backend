"""
密室主題（rooms）。所有登入的人共用一份，誰都可以補、可以改。

★ 刪除是軟刪除（deleted_at）：誤刪可以從資料庫救回來，而且種子資料重新匯入時
  不會把你刪掉的又加回來（見 upsert_seed）。
★ 種子資料用 seed_key 對應。已經被人在網站上改過的（updated_by 不是空的），
  重新匯入時不覆蓋：人工修正比官網整理的新。
"""

from __future__ import annotations

from datetime import date

COLUMNS: tuple[str, ...] = (
    "county", "studio_name", "name", "category", "tags", "players_min", "players_max",
    "duration_min", "difficulty", "difficulty_raw", "price_from", "address", "place_id",
    "official_url", "escape_bar_url", "source_url", "checked_on", "notes",
)

_SELECT = "SELECT id, " + ", ".join(COLUMNS) + ", seed_key, created_at, updated_at FROM rooms"

# 明確轉型：空的標籤 list 交給 psycopg 時推不出型別，日期字串也一樣。
_CASTS = {"tags": "%s::text[]", "checked_on": "%s::date"}
_PLACEHOLDERS = ", ".join(_CASTS.get(column, "%s") for column in COLUMNS)
_ASSIGNMENTS = ", ".join(f"{column} = {_CASTS.get(column, '%s')}" for column in COLUMNS)


def _values(fields: dict) -> list:
    values = []
    for column in COLUMNS:
        value = fields.get(column)
        if column == "checked_on" and isinstance(value, str):
            value = date.fromisoformat(value)
        if column == "tags":
            value = list(value or [])
        values.append(value)
    return values


def list_rooms(conn, county: str | None = None) -> list[dict]:
    with conn.cursor() as cur:
        if county:
            cur.execute(_SELECT + " WHERE deleted_at IS NULL AND county = %s ORDER BY studio_name, name", (county,))
        else:
            cur.execute(_SELECT + " WHERE deleted_at IS NULL ORDER BY county, studio_name, name")
        return cur.fetchall()


def get_room(conn, room_id: int) -> dict | None:
    with conn.cursor() as cur:
        cur.execute(_SELECT + " WHERE id = %s AND deleted_at IS NULL", (room_id,))
        return cur.fetchone()


def get_rooms(conn, room_ids: list[int]) -> dict[int, dict]:
    if not room_ids:
        return {}
    with conn.cursor() as cur:
        cur.execute(_SELECT + " WHERE id = ANY(%s) AND deleted_at IS NULL", (list(room_ids),))
        return {row["id"]: row for row in cur.fetchall()}


def create_room(conn, fields: dict, user_id: int) -> dict:
    with conn.cursor() as cur:
        cur.execute(
            f"INSERT INTO rooms ({', '.join(COLUMNS)}, created_by, updated_by) "
            f"VALUES ({_PLACEHOLDERS}, %s, %s) RETURNING id",
            [*_values(fields), user_id, user_id],
        )
        room_id = cur.fetchone()["id"]
    return get_room(conn, room_id)


def update_room(conn, room_id: int, fields: dict, user_id: int) -> dict | None:
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE rooms SET {_ASSIGNMENTS}, updated_by = %s, updated_at = now() "
            "WHERE id = %s AND deleted_at IS NULL RETURNING id",
            [*_values(fields), user_id, room_id],
        )
        if cur.fetchone() is None:
            return None
    return get_room(conn, room_id)


def delete_room(conn, room_id: int, user_id: int) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE rooms SET deleted_at = now(), updated_by = %s WHERE id = %s AND deleted_at IS NULL",
            (user_id, room_id),
        )
        return cur.rowcount == 1


def room_counts(conn) -> dict[str, int]:
    with conn.cursor() as cur:
        cur.execute("SELECT county, count(*) AS n FROM rooms WHERE deleted_at IS NULL GROUP BY county")
        return {row["county"]: row["n"] for row in cur.fetchall()}


def upsert_seed(conn, rows: list[dict]) -> int:
    """匯入種子資料。回傳實際寫入（新增或更新）的筆數。"""
    updates = ", ".join(f"{column} = EXCLUDED.{column}" for column in COLUMNS)
    written = 0
    with conn.cursor() as cur:
        for row in rows:
            cur.execute(
                f"INSERT INTO rooms ({', '.join(COLUMNS)}, seed_key) VALUES ({_PLACEHOLDERS}, %s) "
                f"ON CONFLICT (seed_key) DO UPDATE SET {updates}, updated_at = now() "
                "WHERE rooms.updated_by IS NULL AND rooms.deleted_at IS NULL",
                [*_values(row), row["seed_key"]],
            )
            written += cur.rowcount
    return written
