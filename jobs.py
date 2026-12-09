"""
排程工作：更新各縣市的密室工作室清單（只存 place_id，見 db/schema.py）。

cron-job.org 每小時打一次 POST /api/jobs/refresh-studios。每次只處理「超過 7 天沒掃」
的縣市，時間預算（20 秒）用完就停，下一個小時接著做。所以：
  - 第一次上線時，22 個縣市大約半天內會全部掃完；
  - 之後每個縣市大約每週更新一次，大部分整點的呼叫什麼都不用做。

★ 為什麼不一次掃完：cron-job.org 的請求逾時是 30 秒，Render 上 gunicorn 是 60 秒。
  六都要分區搜（Google 一個關鍵字最多回 60 筆），一個縣市就要十幾次查詢。
★ 一次沒掃到的不算歇業：連續三週（DEACTIVATE_AFTER）都沒出現才標成不再營業。
★ 第一頁就失敗的查詢，整個縣市這次不存（下次重試）；第二、三頁失敗的，保留已經
  拿到的就好。
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from errors import ApiError, NotConfigured, QuotaExceeded
from maps_utils import places
from plan_utils import counties

STALE_AFTER = timedelta(days=7)
DEACTIVATE_AFTER = timedelta(days=21)
BUDGET_SECONDS = 20.0
COUNTY_ESTIMATE_SECONDS = 6.0
MAX_PAGES = 3
WORKERS = 6
QUERIES = ("密室逃脫", "實境解謎")


def scan_queries(county: counties.County) -> list[str]:
    queries = [f"{q} {county.name}" for q in QUERIES]
    queries += [f"密室逃脫 {county.name}{district}" for district in county.districts]
    return queries


def _scan_query(maps, county: counties.County, query: str) -> set[str]:
    found: set[str] = set()
    token = None
    for page in range(MAX_PAGES):
        try:
            data = places.text_search(maps, query, fields=places.SCAN_FIELDS,
                                      restriction=counties.location_restriction(county), page_token=token)
        except ApiError:
            if page == 0:
                raise
            break
        for raw in data.get("places") or []:
            if raw.get("businessStatus") in ("CLOSED_PERMANENTLY", "CLOSED_TEMPORARILY"):
                continue
            if raw.get("id") and counties.county_of_address(raw.get("formattedAddress") or "") == county.slug:
                found.add(raw["id"])
        token = data.get("nextPageToken")
        if not token:
            break
    return found


def scan_county(maps, county: counties.County) -> set[str]:
    queries = scan_queries(county)
    with ThreadPoolExecutor(max_workers=min(WORKERS, len(queries))) as pool:
        results = list(pool.map(lambda q: _scan_query(maps, county, q), queries))
    return set().union(*results)


def refresh_studios(store, maps, *, now: datetime, budget_seconds: float = BUDGET_SECONDS,
                    clock=time.monotonic) -> dict:
    if not maps.configured:
        raise NotConfigured("後端還沒設定 GOOGLE_MAPS_SERVER_KEY，沒辦法掃描工作室。")
    started = clock()
    refreshed, failed = [], []
    for slug in store.stale_counties(now - STALE_AFTER):
        if clock() - started > budget_seconds - COUNTY_ESTIMATE_SECONDS:
            break
        county = counties.get(slug)
        try:
            ids = scan_county(maps, county)
        except NotConfigured:
            raise
        except QuotaExceeded as exc:
            failed.append({"county": slug, "error": exc.message})
            break
        except ApiError as exc:
            failed.append({"county": slug, "error": exc.message})
            continue
        store.save_studio_scan(slug, ids, now.date(), (now - DEACTIVATE_AFTER).date(), now)
        refreshed.append({"county": slug, "found": len(ids)})
    return {
        "refreshed": refreshed,
        "failed": failed,
        "remaining": len(store.stale_counties(now - STALE_AFTER)),
    }
