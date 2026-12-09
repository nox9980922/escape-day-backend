"""
健康檢查與排程端點（不需要登入）。

  GET  /api/health                 只回 ok，不碰資料庫。cron-job.org 用它保持 Render 醒著。
  GET  /api/ready                  要 X-Job-Token。會連一次資料庫，部署後驗證用。
  POST /api/jobs/refresh-studios   要 X-Job-Token。每小時一次，見 jobs.py。
  POST /api/jobs/seed-rooms        要 X-Job-Token。匯入 seed/rooms.json，見 db/seed_rooms.py。

★ /api/health 刻意不碰資料庫：保活每 10 分鐘打一次，碰資料庫等於讓 Neon 永遠不休眠，
  白白用掉免費方案的運算時數。
"""

from __future__ import annotations

from flask import Blueprint

import jobs
from auth_utils.decorators import job_token_required
from db import seed_rooms
from errors import ApiError
from services import current

bp = Blueprint("system", __name__)


@bp.get("/api/health")
def health():
    return {"ok": True}


@bp.get("/api/ready")
@job_token_required
def ready():
    services = current()
    services.store.ping()
    return {"ok": True, "database": "ok", "mapsConfigured": services.maps.configured}


@bp.post("/api/jobs/refresh-studios")
@job_token_required
def refresh_studios():
    services = current()
    return jobs.refresh_studios(services.store, services.maps, now=services.now())


@bp.post("/api/jobs/seed-rooms")
@job_token_required
def import_seed():
    try:
        rows = seed_rooms.load_seed()
    except seed_rooms.SeedError as exc:
        raise ApiError(str(exc), status=500, code="seed_invalid") from None
    written = current().store.upsert_seed_rooms(rows)
    return {"ok": True, "rooms": len(rows), "written": written}
