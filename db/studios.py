"""
排程掃到的密室工作室（只有 place_id 與縣市，見 schema.py 的說明）。

★ 這次沒掃到的工作室不會馬上標成歇業：Google 的搜尋結果每次略有不同，
  連續三週（DEACTIVATE_AFTER_DAYS）都沒出現才算，見 jobs.py。
"""

from __future__ import annotations

from datetime import date, datetime

from plan_utils import counties


def order_stale(refreshed: dict[str, datetime], older_than: datetime) -> list[str]:
    """要重新掃描的縣市：從沒掃過的排最前面（照縣市的固定順序），其他依上次掃描時間由舊到新。"""
    never = [c.slug for c in counties.COUNTIES if c.slug not in refreshed]
    stale = sorted((t, slug) for slug, t in refreshed.items() if t < older_than and counties.get(slug))
    return never + [slug for _, slug in stale]


def studio_counts(conn) -> dict[str, int]:
    with conn.cursor() as cur:
        cur.execute("SELECT county, count(*) AS n FROM studios WHERE active GROUP BY county")
        return {row["county"]: row["n"] for row in cur.fetchall()}


def county_refresh_times(conn) -> dict[str, datetime]:
    with conn.cursor() as cur:
        cur.execute("SELECT county, refreshed_at FROM county_refresh")
        return {row["county"]: row["refreshed_at"] for row in cur.fetchall()}


def save_scan(conn, county: str, place_ids: set[str], day: date, deactivate_before: date, at: datetime) -> None:
    """一個縣市掃完：記下看到的、把太久沒看到的標成不再營業、記下掃描時間。"""
    with conn.cursor() as cur:
        if place_ids:
            cur.executemany(
                """
                INSERT INTO studios (place_id, county, first_seen, last_seen, active)
                VALUES (%s, %s, %s, %s, TRUE)
                ON CONFLICT (place_id) DO UPDATE
                   SET county = EXCLUDED.county, last_seen = EXCLUDED.last_seen, active = TRUE
                """,
                [(pid, county, day, day) for pid in sorted(place_ids)],
            )
        cur.execute(
            "UPDATE studios SET active = FALSE WHERE county = %s AND active AND last_seen < %s",
            (county, deactivate_before),
        )
        cur.execute(
            """
            INSERT INTO county_refresh (county, refreshed_at) VALUES (%s, %s)
            ON CONFLICT (county) DO UPDATE SET refreshed_at = EXCLUDED.refreshed_at
            """,
            (county, at),
        )
