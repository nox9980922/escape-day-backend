"""
每人每天的 Google 呼叫次數（google_usage）與 PTT 搜尋快取（ptt_cache）。
"""

from __future__ import annotations

from datetime import date

from psycopg.types.json import Jsonb


def reserve_google_calls(conn, user_id: int, day: date, calls: int, limit: int) -> bool:
    """額度夠就記上並回 True；不夠回 False，而且什麼都不記。

    用一條 SQL 完成「檢查＋扣」，兩個請求同時進來也不會一起超過上限。
    """
    if calls > limit:
        return False
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO google_usage (user_id, day, calls) VALUES (%s, %s, %s)
            ON CONFLICT (user_id, day) DO UPDATE
               SET calls = google_usage.calls + EXCLUDED.calls
             WHERE google_usage.calls + EXCLUDED.calls <= %s
            RETURNING calls
            """,
            (user_id, day, calls, limit),
        )
        return cur.fetchone() is not None


def get_ptt(conn, query: str, max_age_seconds: int) -> list | None:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT results FROM ptt_cache
             WHERE query = %s AND fetched_at > now() - make_interval(secs => %s::int)
            """,
            (query, max_age_seconds),
        )
        row = cur.fetchone()
    return None if row is None else row["results"]


def put_ptt(conn, query: str, results: list) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO ptt_cache (query, results, fetched_at) VALUES (%s, %s, now())
            ON CONFLICT (query) DO UPDATE SET results = EXCLUDED.results, fetched_at = now()
            """,
            (query, Jsonb(results)),
        )
