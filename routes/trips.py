"""
行程：每個人只看得到自己的。規劃結果不存，每次即時算。

  GET    /api/trips
  POST   /api/trips
  GET    /api/trips/<id>
  PATCH  /api/trips/<id>       只送要改的欄位
  DELETE /api/trips/<id>
  POST   /api/trips/<id>/plan  用存好的行程規劃
  POST   /api/plan             直接規劃還沒存的草稿（body 跟 POST /api/trips 一樣）
"""

from __future__ import annotations

from flask import Blueprint, g

from auth_utils.decorators import login_required
from errors import NotFound
from plan_utils import itinerary
from plan_utils.trip_input import clean_trip
from routes.common import json_body
from serializers import trip_json
from services import current

bp = Blueprint("trips", __name__)


def _own_trip(trip_id: int) -> dict:
    row = current().store.get_trip(trip_id, g.user["id"])
    if row is None:
        raise NotFound("找不到這個行程。")
    return row


@bp.get("/api/trips")
@login_required
def list_trips():
    return {"trips": [trip_json(row) for row in current().store.list_trips(g.user["id"])]}


@bp.post("/api/trips")
@login_required
def create_trip():
    trip = clean_trip(json_body())
    return trip_json(current().store.create_trip(g.user["id"], trip)), 201


@bp.get("/api/trips/<int:trip_id>")
@login_required
def get_trip(trip_id: int):
    return trip_json(_own_trip(trip_id))


@bp.patch("/api/trips/<int:trip_id>")
@login_required
def update_trip(trip_id: int):
    existing = _own_trip(trip_id)
    trip = clean_trip({**trip_json(existing), **json_body()})
    row = current().store.update_trip(trip_id, g.user["id"], trip)
    if row is None:
        raise NotFound("找不到這個行程（可能剛被刪除）。")
    return trip_json(row)


@bp.delete("/api/trips/<int:trip_id>")
@login_required
def delete_trip(trip_id: int):
    if not current().store.delete_trip(trip_id, g.user["id"]):
        raise NotFound("找不到這個行程。")
    return {"ok": True}


@bp.post("/api/trips/<int:trip_id>/plan")
@login_required
def plan_saved(trip_id: int):
    return _plan(clean_trip(trip_json(_own_trip(trip_id))))


@bp.post("/api/plan")
@login_required
def plan_draft():
    return _plan(clean_trip(json_body()))


def _plan(trip: dict) -> dict:
    services = current()
    room_ids = [b["roomId"] for b in trip["data"]["bookings"] if b.get("roomId") is not None]
    rooms = services.store.get_rooms(room_ids) if room_ids else {}
    return itinerary.plan(trip, rooms, maps=services.maps, meter=services.meter(g.user), now=services.now())
