"""路由共用的小工具。"""

from __future__ import annotations

import re

from flask import request

from errors import BadRequest

PLACE_ID = re.compile(r"^[A-Za-z0-9_-]{10,300}$")


def json_body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise BadRequest("請用 JSON 物件送資料（Content-Type: application/json）。")
    return data


def query_text(name: str, label: str, *, min_len: int = 1, max_len: int = 80) -> str:
    value = " ".join((request.args.get(name) or "").split())
    if len(value) < min_len:
        raise BadRequest(f"請輸入{label}。")
    if len(value) > max_len:
        raise BadRequest(f"{label}最多 {max_len} 個字。")
    return value
