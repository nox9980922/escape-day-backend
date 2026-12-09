"""
查詢類的端點：用詞表、縣市、工作室（Google）、地點、評論、PTT 心得。

  GET /api/meta                         類別、標籤、難度、交通方式、共享機車表、各種上限
  GET /api/counties                     22 縣市＋各自的工作室數、密室數、逃脫吧連結
  GET /api/counties/<slug>/studios      Google 上的密室工作室（即時查，pages=1~3）
  GET /api/places/search?q=&county=     找地點（填密室、出發地時用）
  GET /api/places/<place_id>?room=…     營業時間、公休日、挑過的三則評論
  GET /api/ptt?q=                       PTT 密室板的心得標題

★ 打 Google 的端點都先扣每人每日額度（Meter）。PTT 不花錢，不扣。
"""

from __future__ import annotations

from flask import Blueprint, g, request

from auth_utils.decorators import login_required
from errors import BadRequest, NotFound, UpstreamError
from maps_utils import places
from plan_utils import counties, hours, modes, shared_scooter, spoilers, trip_input, vocab
from routes.common import PLACE_ID, query_text
from services import current
from source_utils import ptt

bp = Blueprint("catalog", __name__)

MAX_STUDIO_PAGES = 3


@bp.get("/api/meta")
@login_required
def meta():
    services = current()
    return {
        "vocab": vocab.as_json(),
        "transport": modes.as_json(),
        "sharedScooter": shared_scooter.as_json(),
        "limits": {
            "maxBookings": trip_input.MAX_BOOKINGS,
            "arriveEarlyDefault": trip_input.DEFAULT_ARRIVE_EARLY,
            "dailyGoogleCalls": services.settings.daily_google_calls_per_user,
        },
        "mapsConfigured": services.maps.configured,
    }


@bp.get("/api/counties")
@login_required
def county_list():
    store = current().store
    studio_counts = store.studio_counts()
    room_counts = store.room_counts()
    scanned = store.county_refresh_times()
    return {
        "counties": [
            {
                **counties.as_json(county),
                "studioCount": studio_counts.get(county.slug, 0),
                "roomCount": room_counts.get(county.slug, 0),
                "scannedAt": scanned[county.slug].isoformat() if county.slug in scanned else None,
            }
            for county in counties.COUNTIES
        ]
    }


@bp.get("/api/counties/<slug>/studios")
@login_required
def county_studios(slug: str):
    county = counties.get(slug)
    if county is None:
        raise NotFound("沒有這個縣市。")
    try:
        pages = int(request.args.get("pages") or 1)
    except ValueError:
        raise BadRequest("pages 要是 1 到 3。") from None
    pages = max(1, min(MAX_STUDIO_PAGES, pages))

    services = current()
    services.meter(g.user).reserve(pages)
    studios, token, seen = [], None, set()
    for _ in range(pages):
        data = places.text_search(services.maps, f"密室逃脫 {county.name}", fields=places.STUDIO_FIELDS,
                                  restriction=counties.location_restriction(county), page_token=token)
        for raw in data.get("places") or []:
            place = places.parse_place(raw)
            if not place["id"] or place["id"] in seen or place["status"] == "CLOSED_PERMANENTLY":
                continue
            where = counties.county_of_address(place["address"])
            if where is not None and where != county.slug:
                continue  # 範圍框跟隔壁縣市重疊，地址寫明是隔壁的就不算
            seen.add(place["id"])
            studios.append(places.listing_json(place))
        token = data.get("nextPageToken")
        if not token:
            break
    return {"county": county.slug, "studios": studios, "attribution": "Google 地圖"}


@bp.get("/api/places/search")
@login_required
def place_search():
    q = query_text("q", "要找的地點", min_len=2)
    county_slug = request.args.get("county") or ""
    county = counties.get(county_slug) if county_slug else None
    if county_slug and county is None:
        raise BadRequest("沒有這個縣市。")
    services = current()
    services.meter(g.user).reserve(1)
    data = places.text_search(services.maps, q, fields=places.LOOKUP_FIELDS, page_size=8,
                              bias=counties.location_restriction(county) if county else None)
    results = []
    for raw in data.get("places") or []:
        place = places.parse_place(raw)
        if place["id"]:
            results.append({k: place[k] for k in ("id", "name", "address", "location")})
    return {"results": [{"placeId": r.pop("id"), **r} for r in results], "attribution": "Google 地圖"}


@bp.get("/api/places/<place_id>")
@login_required
def place_detail(place_id: str):
    if not PLACE_ID.match(place_id):
        raise BadRequest("Google 地點編號格式不對。")
    room_names = [n.strip()[:80] for n in request.args.getlist("room") if n.strip()][:5]
    services = current()
    services.meter(g.user).reserve(1)
    raw = places.details(services.maps, place_id)
    place = places.parse_place(raw)
    return {
        "place": {
            **places.listing_json(place),
            "weekdayText": place["weekdayText"],
            "periods": place["periods"],
            "closedWeekdays": hours.closed_weekdays(place["periods"]),
        },
        "reviews": spoilers.pick(places.parse_reviews(raw), room_names),
        "attribution": "Google 地圖",
    }


@bp.get("/api/ptt")
@login_required
def ptt_search():
    q = query_text("q", "要搜尋的主題名稱", max_len=ptt.MAX_QUERY_LEN)
    services = current()
    key = q.lower()
    results = services.store.get_ptt(key, services.settings.ptt_cache_seconds)
    error = None
    if results is None:
        try:
            results = services.ptt.search(q)
        except UpstreamError as exc:
            results, error = [], exc.message
        else:
            services.store.put_ptt(key, results)
    body = {"query": q, "board": ptt.BOARD, "results": results, "searchUrl": ptt.search_url(q)}
    if error:
        body["error"] = error
    return body
