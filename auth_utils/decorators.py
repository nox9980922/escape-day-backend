"""
路由用的兩個檢查：

  @login_required      要登入，而且 email 還在白名單裡。通過後 g.user 是目前的使用者。
  @job_token_required  排程用的端點：X-Job-Token 標頭要等於 JOB_TOKEN。

★ 兩個都先用記憶體裡的東西擋掉偽造的請求，才碰資料庫：session token 先驗標籤
  （auth_utils/sessions.py 說明為什麼），Job Token 直接比對設定值。
"""

from __future__ import annotations

import hmac
from functools import wraps

from flask import g, request

from auth_utils.sessions import bearer, hash_token, looks_valid
from auth_utils.whitelist import is_allowed
from errors import Forbidden, NotConfigured, Unauthorized
from services import current


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        services = current()
        token = bearer(request.headers.get("Authorization"))
        if not token:
            raise Unauthorized("請先登入。")
        if not looks_valid(token, services.settings.database_url):
            raise Unauthorized("登入已經過期，請重新登入。")
        user = services.store.resolve_session(hash_token(token), services.settings.session_idle_days)
        if user is None:
            raise Unauthorized("登入已經過期，請重新登入。")
        if not is_allowed(user["email"], services.settings.allowed_emails):
            raise Forbidden("這個帳號已經不在白名單裡。", code="not_allowed")
        g.user = user
        return view(*args, **kwargs)

    return wrapper


def job_token_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        expected = current().settings.job_token
        if not expected:
            raise NotConfigured("後端還沒設定 JOB_TOKEN，排程用的端點不能用。")
        given = request.headers.get("X-Job-Token") or ""
        if not hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8")):
            raise Unauthorized("X-Job-Token 不對。")
        return view(*args, **kwargs)

    return wrapper
