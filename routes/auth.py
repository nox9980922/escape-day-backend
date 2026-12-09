"""
登入、登出、我是誰。

流程：前端用 Google Identity Services 拿到 credential（ID token）→ POST /auth/login →
後端驗證 token、檢查白名單 → 發自己的 session token → 前端之後每個請求帶
Authorization: Bearer <token>。
"""

from __future__ import annotations

from flask import Blueprint, g, request

from auth_utils import sessions
from auth_utils.decorators import login_required
from auth_utils.whitelist import is_allowed
from errors import ApiError, Forbidden
from ip_limit import client_ip
from routes.common import json_body
from serializers import user_json
from services import current

bp = Blueprint("auth", __name__)


@bp.post("/auth/login")
def login():
    services = current()
    if not services.login_limiter.allow(client_ip(request)):
        raise ApiError("登入嘗試太頻繁，請一分鐘後再試。", status=429, code="login_rate")
    claims = services.verify_token(json_body().get("credential"))
    if not is_allowed(claims["email"], services.settings.allowed_emails):
        raise Forbidden(
            f"{claims['email']} 不在白名單裡。要使用的話，請架站的人把這個 email 加進 ALLOWED_EMAILS。",
            code="not_allowed",
        )
    user = services.store.upsert_user(email=claims["email"], google_sub=claims["sub"], name=claims["name"])
    token = sessions.new_token(services.settings.database_url)
    services.store.create_session(user["id"], sessions.hash_token(token), services.settings.session_idle_days)
    return {"token": token, "user": user_json(user)}


@bp.post("/auth/logout")
def logout():
    # 不用登入也能呼叫（登出一個已經過期的 token 也該成功），所以標籤不對的就當作
    # 已經登出，不要為了一串亂碼去叫醒資料庫。
    services = current()
    token = sessions.bearer(request.headers.get("Authorization"))
    if token and sessions.looks_valid(token, services.settings.database_url):
        services.store.delete_session(sessions.hash_token(token))
    return {"ok": True}


@bp.get("/auth/me")
@login_required
def me():
    return {"user": user_json(g.user)}
