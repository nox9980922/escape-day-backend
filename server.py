"""
Flask app 的組裝：讀設定、接上資料庫與外部服務、註冊路由與錯誤處理。

create_app() 的參數全部可以換掉：測試就是這樣把資料庫、Google、PTT、登入驗證
換成假的，路由的程式碼一行都不用改。

★ CORS 只開給 ALLOWED_ORIGINS，而且不帶 cookie（登入用 Authorization 標頭）。
★ 所有錯誤都回 JSON {"error": "給人看的說明"}，前端 js/api.js 只需要處理一種格式。
  沒預期到的例外只回「伺服器出了問題」，細節寫進 log，不回給瀏覽器。
★ 資料庫驅動（psycopg）只在真的要連 Postgres 時才載入：測試換成假的資料庫，
  就完全不會碰到它。
"""

from __future__ import annotations

import logging

from flask import Flask, jsonify, request
from flask_cors import CORS
from werkzeug.exceptions import HTTPException

import settings as settings_module
from auth_utils.google_auth import GoogleVerifier
from errors import ApiError
from ip_limit import RateLimiter
from maps_utils.client import MapsClient
from plan_utils import clock
from routes import register
from services import Services
from source_utils.ptt import PttClient

MAX_BODY_BYTES = 64 * 1024

log = logging.getLogger("escape_day")


def create_app(config: settings_module.Settings | None = None, *, store=None, maps=None, ptt=None,
               verify_token=None, now=None) -> Flask:
    config = config or settings_module.load()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_BODY_BYTES
    app.json.ensure_ascii = False
    app.json.sort_keys = False

    CORS(
        app,
        origins=list(config.allowed_origins),
        methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        max_age=600,
    )

    app.extensions["escape_day"] = Services(
        settings=config,
        store=store or _postgres_store(app, config),
        maps=maps or MapsClient(config.maps_server_key, config.http_timeout_seconds),
        ptt=ptt or PttClient(config.http_timeout_seconds),
        verify_token=verify_token or GoogleVerifier(config.google_client_id, config.http_timeout_seconds),
        login_limiter=RateLimiter(config.login_rate_per_minute),
        now=now or clock.now,
    )
    register(app)
    _register_errors(app)

    @app.after_request
    def _security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    return app


def _postgres_store(app: Flask, config: settings_module.Settings):
    import psycopg

    from db.connection import Database, DatabaseBusy
    from db.store import PgStore

    @app.errorhandler(DatabaseBusy)
    def _busy(exc: DatabaseBusy):
        log.warning("資料庫忙碌：%s", exc)
        return jsonify({"error": "資料庫忙不過來，請過幾秒再試。"}), 503

    @app.errorhandler(psycopg.OperationalError)
    def _db_down(exc: psycopg.OperationalError):
        log.error("資料庫連線失敗：%s", exc)
        return jsonify({"error": "暫時連不上資料庫，請稍後再試。"}), 503

    return PgStore(Database(config.database_url, config.db_max_concurrent))


def _register_errors(app: Flask) -> None:
    @app.errorhandler(ApiError)
    def _api_error(exc: ApiError):
        return jsonify(exc.to_json()), exc.status

    @app.errorhandler(HTTPException)
    def _http_error(exc: HTTPException):
        messages = {
            404: "找不到這個網址。",
            405: "這個網址不接受這種請求。",
            413: "送來的資料太大了。",
        }
        return jsonify({"error": messages.get(exc.code, "請求有問題。")}), exc.code

    @app.errorhandler(Exception)
    def _unexpected(exc: Exception):
        log.exception("未預期的錯誤：%s %s", request.method, request.path)
        return jsonify({"error": "伺服器出了問題，請稍後再試。"}), 500
