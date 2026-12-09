"""
一個 app 用到的外部服務都放在這裡：設定、資料庫、Google、PTT、登入驗證、時鐘。

create_app() 組好之後放進 app.extensions["escape_day"]，路由用 current() 取用。
測試把其中幾個換成假的，路由的程式碼不用改。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from flask import current_app

from ip_limit import RateLimiter
from maps_utils.quota import Meter
from settings import Settings


@dataclass
class Services:
    settings: Settings
    store: object
    maps: object
    ptt: object
    verify_token: Callable[[str], dict]
    login_limiter: RateLimiter
    now: Callable[[], datetime]

    def meter(self, user: dict) -> Meter:
        return Meter(self.store, user["id"], self.settings.daily_google_calls_per_user, self.now().date())


def current() -> Services:
    return current_app.extensions["escape_day"]
