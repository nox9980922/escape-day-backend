from datetime import date

from conftest import NOW, login
from errors import UpstreamError

ROOM = {
    "county": "tainan",
    "studioName": "範例工作室",
    "name": "範例主題",
    "tags": ["劇情"],
    "playersMin": 2,
    "playersMax": 6,
    "durationMin": 90,
    "difficulty": "expert",
}


# -- 系統 ---------------------------------------------------------------

def test_health_needs_nothing(client):
    response = client.get("/api/health")
    assert response.status_code == 200 and response.get_json() == {"ok": True}


def test_ready_and_jobs_need_job_token(client):
    assert client.get("/api/ready").status_code == 401
    ok = client.get("/api/ready", headers={"X-Job-Token": "job-secret-for-tests"})
    assert ok.status_code == 200 and ok.get_json()["database"] == "ok"


def test_unknown_url_is_json_404(client):
    response = client.get("/api/nope")
    assert response.status_code == 404 and "error" in response.get_json()


def test_cors_only_for_allowed_origin(client):
    preflight = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization"}
    allowed = client.options("/api/rooms", headers={"Origin": "http://localhost:5173", **preflight})
    assert allowed.headers.get("Access-Control-Allow-Origin") == "http://localhost:5173"
    denied = client.options("/api/rooms", headers={"Origin": "https://evil.example", **preflight})
    assert "Access-Control-Allow-Origin" not in denied.headers


# -- 登入 ---------------------------------------------------------------

def test_login_flow(client):
    assert client.get("/auth/me").status_code == 401
    headers = login(client, "Alice@Example.com")
    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200 and me.get_json()["user"]["email"] == "alice@example.com"
    assert client.post("/auth/logout", headers=headers).status_code == 200
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_login_rejects_unlisted_and_bad_tokens(client):
    stranger = client.post("/auth/login", json={"credential": "ok|eve@example.com|sub-eve"})
    assert stranger.status_code == 403 and stranger.get_json()["code"] == "not_allowed"
    assert client.post("/auth/login", json={"credential": "forged"}).status_code == 401
    assert client.post("/auth/login", data="not json").status_code == 400


def test_login_rate_limit(client):
    statuses = [client.post("/auth/login", json={"credential": "forged"}).status_code for _ in range(11)]
    assert statuses[:10] == [401] * 10 and statuses[10] == 429


def test_removed_from_allowlist_takes_effect_immediately(app, client, config):
    headers = login(client, "bob@example.com")
    from dataclasses import replace
    app.extensions["escape_day"].settings = replace(config, allowed_emails=frozenset({"alice@example.com"}))
    assert client.get("/auth/me", headers=headers).status_code == 403


class _NoDatabase:
    """任何存取都算失敗：用來證明請求根本沒碰到資料庫，而不只是「最後回了 401」。"""

    def __getattr__(self, name):
        raise AssertionError(f"偽造的 token 不該碰到資料庫（store.{name}）")


def test_forged_token_never_reaches_the_database(app, client, auth):
    # Neon 免費方案每被叫醒一次至少醒 5 分鐘；亂碼 token 如果會查資料庫，
    # 每 5 分鐘一個請求就能把整個月的額度燒完（見 auth_utils/sessions.py）。
    body, _, tag = auth["Authorization"].removeprefix("Bearer ").rpartition(".")
    forged = [
        f"{body}.{tag[:-1]}{'B' if tag[-1] == 'A' else 'A'}",  # 真的 token 改掉標籤的一個字
        f"{'x' * 43}.{'y' * 22}",                                # 形狀完全對的亂碼
        "z" * 64,                                                 # 沒有標籤
    ]
    app.extensions["escape_day"].store = _NoDatabase()
    for token in forged:
        headers = {"Authorization": f"Bearer {token}"}
        assert client.get("/auth/me", headers=headers).status_code == 401
        assert client.get("/api/rooms", headers=headers).status_code == 401
        assert client.post("/auth/logout", headers=headers).status_code == 200


# -- 縣市、密室 ---------------------------------------------------------

def test_counties_have_counts_and_links(client, auth, store):
    store.save_studio_scan("tainan", {"p1", "p2"}, date(2026, 12, 1), date(2026, 11, 1), NOW)
    body = client.get("/api/counties", headers=auth).get_json()
    assert len(body["counties"]) == 22
    tainan = next(c for c in body["counties"] if c["slug"] == "tainan")
    assert tainan["studioCount"] == 2 and tainan["roomCount"] == 0
    assert tainan["escapeBar"]["intermediate"].startswith("https://escape.bar/games?city=303&tags=2")
    assert tainan["scannedAt"].startswith("2026-12-08")


def test_room_crud(client, auth):
    created = client.post("/api/rooms", json=ROOM, headers=auth)
    assert created.status_code == 201
    room = created.get_json()
    assert room["difficultyLabel"] == "高手" and room["seeded"] is False

    patched = client.patch(f"/api/rooms/{room['id']}", json={"durationMin": 75}, headers=auth).get_json()
    assert patched["durationMin"] == 75 and patched["name"] == "範例主題"

    listed = client.get("/api/rooms?county=tainan", headers=auth).get_json()["rooms"]
    assert [r["id"] for r in listed] == [room["id"]]

    bad = client.patch(f"/api/rooms/{room['id']}", json={"playersMin": 9}, headers=auth)
    assert bad.status_code == 400

    assert client.delete(f"/api/rooms/{room['id']}", headers=auth).status_code == 200
    assert client.get(f"/api/rooms/{room['id']}", headers=auth).status_code == 404
    assert client.get("/api/rooms?county=atlantis", headers=auth).status_code == 400


# -- 行程 ---------------------------------------------------------------

TRIP = {
    "title": "台南",
    "date": "2026-12-20",
    "county": "tainan",
    "bookings": [{"address": "台南市中西區某路 1 號", "label": "A", "start": "10:00", "durationMin": 60}],
}


def test_trips_are_private(client, auth):
    created = client.post("/api/trips", json=TRIP, headers=auth)
    assert created.status_code == 201
    trip = created.get_json()
    assert trip["bookings"][0]["label"] == "A" and trip["arriveEarlyMin"] == 15

    renamed = client.patch(f"/api/trips/{trip['id']}", json={"title": "改名"}, headers=auth).get_json()
    assert renamed["title"] == "改名" and renamed["bookings"] == trip["bookings"]

    bob = login(client, "bob@example.com")
    assert client.get(f"/api/trips/{trip['id']}", headers=bob).status_code == 404
    assert client.get("/api/trips", headers=bob).get_json()["trips"] == []
    assert client.delete(f"/api/trips/{trip['id']}", headers=bob).status_code == 404
    assert client.delete(f"/api/trips/{trip['id']}", headers=auth).status_code == 200


# -- Google 相關 --------------------------------------------------------

def _details_handler(method, url, body, mask):
    assert method == "GET" and "reviews" in mask
    return {
        "id": "ChIJexamplePlaceId123",
        "displayName": {"text": "範例工作室"},
        "rating": 4.8,
        "userRatingCount": 321,
        "regularOpeningHours": {
            "periods": [{"open": {"day": d, "hour": 12, "minute": 0}, "close": {"day": d, "hour": 22, "minute": 0}}
                        for d in (0, 1, 2, 3, 4, 5)],
            "weekdayDescriptions": ["星期六: 休息"],
        },
        "reviews": [
            {"text": {"text": "結局超感人"}, "authorAttribution": {"displayName": "甲"}},
            {"text": {"text": "範例主題很好玩，主持人用心，道具精緻，推薦給喜歡劇情的人。"},
             "authorAttribution": {"displayName": "乙", "uri": "https://www.google.com/maps/contrib/2"}},
            {"text": {"text": "好玩"}, "authorAttribution": {"displayName": "丙"}},
            {"text": {"text": "環境乾淨，服務親切，下次還會再來玩別的主題。"}, "authorAttribution": {"displayName": "丁"}},
            {"rating": 5},
        ],
    }


def test_place_details_picks_three_reviews_and_counts_quota(client, auth, maps, store):
    maps.handler = _details_handler
    response = client.get("/api/places/ChIJexamplePlaceId123?room=範例主題", headers=auth)
    assert response.status_code == 200
    body = response.get_json()
    assert [r["author"] for r in body["reviews"]] == ["乙", "丁", "丙"]
    assert body["place"]["closedWeekdays"] == [6]
    assert sum(store.usage.values()) == 1
    assert client.get("/api/places/bad id!", headers=auth).status_code == 400


def test_daily_quota(client, auth, maps, store):
    maps.handler = _details_handler
    user_id = next(iter(store.users))
    store.usage[(user_id, NOW.date())] = 100
    response = client.get("/api/places/ChIJexamplePlaceId123", headers=auth)
    assert response.status_code == 429 and response.get_json()["code"] == "daily_quota"
    assert maps.calls == []


def test_studios_filters_other_counties(client, auth, maps):
    def handler(method, url, body, mask):
        assert body["locationRestriction"]["rectangle"]["low"]["latitude"] == 22.88
        return {"places": [
            {"id": "in-tainan", "displayName": {"text": "台南的"}, "formattedAddress": "700台灣台南市中西區"},
            {"id": "in-kaohsiung", "displayName": {"text": "高雄的"}, "formattedAddress": "800台灣高雄市新興區"},
            {"id": "closed", "formattedAddress": "台南市", "businessStatus": "CLOSED_PERMANENTLY"},
        ]}
    maps.handler = handler
    body = client.get("/api/counties/tainan/studios", headers=auth).get_json()
    assert [s["placeId"] for s in body["studios"]] == ["in-tainan"]
    assert client.get("/api/counties/atlantis/studios", headers=auth).status_code == 404


def test_maps_not_configured_is_503(app, client, auth):
    from maps_utils.client import MapsClient
    app.extensions["escape_day"].maps = MapsClient("")
    response = client.get("/api/places/ChIJexamplePlaceId123", headers=auth)
    assert response.status_code == 503 and "GOOGLE_MAPS_SERVER_KEY" in response.get_json()["error"]
    meta = client.get("/api/meta", headers=auth).get_json()
    assert meta["mapsConfigured"] is False and len(meta["transport"]["modes"]) == 8


# -- PTT ----------------------------------------------------------------

def test_ptt_is_cached(client, auth, ptt):
    ptt.results = [{"title": "[心得] 範例", "url": "https://www.ptt.cc/bbs/True-Escape/M.1.A.1.html",
                    "date": "2026-01-01", "push": 3, "category": "心得", "spoiler": "無雷"}]
    first = client.get("/api/ptt?q=範例主題", headers=auth).get_json()
    second = client.get("/api/ptt?q=範例主題", headers=auth).get_json()
    assert first["results"] == second["results"] and len(ptt.queries) == 1
    assert first["searchUrl"].startswith("https://www.ptt.cc/bbs/True-Escape/search?q=")


def test_ptt_failure_still_gives_search_link(client, auth, ptt):
    ptt.error = UpstreamError("暫時連不到 PTT")
    body = client.get("/api/ptt?q=範例主題", headers=auth).get_json()
    assert body["results"] == [] and body["error"] == "暫時連不到 PTT" and body["searchUrl"]


# -- 排程 ---------------------------------------------------------------

def test_refresh_studios_job(client, maps, store):
    def handler(method, url, body, mask):
        assert mask.startswith("places.id,places.formattedAddress")
        county_name = body["textQuery"].split()[-1][:3]
        return {"places": [{"id": f"{county_name}-1", "formattedAddress": f"台灣{county_name}某區"}]}
    maps.handler = handler
    headers = {"X-Job-Token": "job-secret-for-tests"}
    body = client.post("/api/jobs/refresh-studios", headers=headers).get_json()
    assert body["refreshed"] and body["failed"] == []
    first = body["refreshed"][0]["county"]
    assert first == "taipei" and store.studio_counts()["taipei"] == 1
    assert body["remaining"] == 22 - len(body["refreshed"])


def test_seed_job_with_empty_seed(client):
    body = client.post("/api/jobs/seed-rooms", headers={"X-Job-Token": "job-secret-for-tests"}).get_json()
    assert body["ok"] is True
