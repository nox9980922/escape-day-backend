"""
密室資料：所有登入的人共用一份，誰都可以新增、修改、刪除（軟刪除）。

  GET    /api/rooms?county=taipei
  POST   /api/rooms
  GET    /api/rooms/<id>
  PATCH  /api/rooms/<id>     只送要改的欄位；沒送的維持原值
  DELETE /api/rooms/<id>
"""

from __future__ import annotations

from flask import Blueprint, g, request

from auth_utils.decorators import login_required
from errors import BadRequest, NotFound
from plan_utils import counties
from plan_utils.room_input import clean_room
from routes.common import json_body
from serializers import room_json
from services import current

bp = Blueprint("rooms", __name__)


@bp.get("/api/rooms")
@login_required
def list_rooms():
    county = request.args.get("county") or None
    if county and counties.get(county) is None:
        raise BadRequest("沒有這個縣市。")
    return {"rooms": [room_json(row) for row in current().store.list_rooms(county)]}


@bp.post("/api/rooms")
@login_required
def create_room():
    fields = clean_room(json_body())
    row = current().store.create_room(fields, g.user["id"])
    return room_json(row), 201


@bp.get("/api/rooms/<int:room_id>")
@login_required
def get_room(room_id: int):
    row = current().store.get_room(room_id)
    if row is None:
        raise NotFound("找不到這間密室（可能已經被刪除）。")
    return room_json(row)


@bp.patch("/api/rooms/<int:room_id>")
@login_required
def update_room(room_id: int):
    store = current().store
    existing = store.get_room(room_id)
    if existing is None:
        raise NotFound("找不到這間密室（可能已經被刪除）。")
    fields = clean_room({**room_json(existing), **json_body()})
    row = store.update_room(room_id, fields, g.user["id"])
    if row is None:
        raise NotFound("找不到這間密室（可能剛被刪除）。")
    return room_json(row)


@bp.delete("/api/rooms/<int:room_id>")
@login_required
def delete_room(room_id: int):
    if not current().store.delete_room(room_id, g.user["id"]):
        raise NotFound("找不到這間密室（可能已經被刪除）。")
    return {"ok": True}
