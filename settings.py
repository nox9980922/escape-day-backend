"""
後端的所有設定都從環境變數來，在這裡讀一次、驗證一次。

★ 讀到不合法的值就讓服務起不來（ConfigError），訊息要說出是哪一個變數、該怎麼改。
  安靜地套一個預設值，會把「設錯了」變成「某些時候才壞」：例如 ALLOWED_ORIGINS
  拼錯，前端只會看到 Failed to fetch，看不出問題在後端的設定。
★ load() 接受一個 dict，測試可以直接傳假的設定進來，不用動真的環境變數。
★ 兩把 Google 相關的值（GOOGLE_MAPS_SERVER_KEY、JOB_TOKEN）刻意不是必填：
  沒設的時候，用得到它們的端點回 503 並說明缺什麼，其他功能（密室資料、行程）
  照常可用。這樣第一次架站可以先把登入與資料庫接通，再處理 Google 的帳單。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Mapping


class ConfigError(RuntimeError):
    """設定錯了。訊息會直接出現在 Render 的 log，要寫得讓人看得懂怎麼修。"""


@dataclass(frozen=True)
class Settings:
    database_url: str
    google_client_id: str
    allowed_origins: tuple[str, ...]
    allowed_emails: frozenset[str]
    job_token: str = ""
    maps_server_key: str = ""
    session_idle_days: int = 90
    daily_google_calls_per_user: int = 400
    db_max_concurrent: int = 5
    ptt_cache_seconds: int = 6 * 3600
    http_timeout_seconds: int = 10
    login_rate_per_minute: int = 10


# 來源只能是「協定＋主機＋埠號」：不帶路徑、結尾沒有斜線。瀏覽器送來的 Origin
# 標頭就長這樣，多一個斜線就永遠比對不上。
_ORIGIN = re.compile(r"^https?://[A-Za-z0-9.-]+(:\d{1,5})?$")
_EMAIL = re.compile(r"^[^@\s,]+@[^@\s,]+\.[^@\s,]+$")


def _raw(env: Mapping[str, str], name: str) -> str:
    value = (env.get(name) or "").strip()
    # ★ Render 不會幫你拿掉引號。值寫成 "abc" 的話，程式拿到的是帶引號的字串，
    #   連線字串、金鑰全部會錯，而且錯誤訊息完全不會提到引號。
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        raise ConfigError(f"{name} 的值不要加引號：Render 會把引號原封不動交給程式。")
    return value


def _required(env: Mapping[str, str], name: str, hint: str) -> str:
    value = _raw(env, name)
    if not value:
        raise ConfigError(f"環境變數 {name} 沒有設定。{hint}")
    return value


def _int(env: Mapping[str, str], name: str, default: int, lo: int, hi: int) -> int:
    raw = _raw(env, name)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name}={raw!r} 不是整數。") from None
    if not lo <= value <= hi:
        raise ConfigError(f"{name}={value} 要介於 {lo} 和 {hi} 之間。")
    return value


def parse_origins(raw: str) -> tuple[str, ...]:
    """ALLOWED_ORIGINS：逗號分隔的前端網址。"""
    origins: list[str] = []
    for part in raw.split(","):
        origin = part.strip()
        if not origin:
            continue
        if not _ORIGIN.match(origin):
            raise ConfigError(
                f"ALLOWED_ORIGINS 裡的 {origin!r} 格式不對：要像 https://escape-day.example.workers.dev，"
                "含 https://、不帶路徑、結尾不要斜線。"
            )
        origins.append(origin)
    return tuple(origins)


def parse_emails(raw: str) -> frozenset[str]:
    """ALLOWED_EMAILS：逗號分隔的白名單。比對時一律小寫。"""
    emails: set[str] = set()
    for part in raw.split(","):
        email = part.strip().lower()
        if not email:
            continue
        if not _EMAIL.match(email):
            raise ConfigError(f"ALLOWED_EMAILS 裡的 {part.strip()!r} 不像 email。")
        emails.add(email)
    return frozenset(emails)


def load(env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env

    origins = parse_origins(_required(
        env, "ALLOWED_ORIGINS",
        "填前端網址（逗號分隔），本機開發填 http://localhost:5173。",
    ))
    if not origins:
        raise ConfigError("ALLOWED_ORIGINS 至少要有一個前端網址。")

    emails = parse_emails(_required(
        env, "ALLOWED_EMAILS",
        "填可以登入的 Google 帳號（逗號分隔）。這個網站會花你的 Google API 額度，所以只開給名單裡的人。",
    ))
    if not emails:
        raise ConfigError("ALLOWED_EMAILS 至少要有一個 email。")

    return Settings(
        database_url=_required(
            env, "DATABASE_URL",
            "填 Neon 的直連字串（把 Connection pooling 關掉，主機名稱裡沒有 -pooler）。",
        ),
        google_client_id=_required(
            env, "GOOGLE_CLIENT_ID",
            "填 Google OAuth 用戶端 ID（見 meta repo README 的 Part C）。",
        ),
        allowed_origins=origins,
        allowed_emails=emails,
        job_token=_raw(env, "JOB_TOKEN"),
        maps_server_key=_raw(env, "GOOGLE_MAPS_SERVER_KEY"),
        session_idle_days=_int(env, "SESSION_IDLE_DAYS", 90, 1, 365),
        daily_google_calls_per_user=_int(env, "DAILY_GOOGLE_CALLS_PER_USER", 400, 10, 100_000),
        db_max_concurrent=_int(env, "DB_MAX_CONCURRENT", 5, 1, 50),
        ptt_cache_seconds=_int(env, "PTT_CACHE_SECONDS", 6 * 3600, 60, 7 * 86400),
        http_timeout_seconds=_int(env, "HTTP_TIMEOUT_SECONDS", 10, 2, 30),
        login_rate_per_minute=_int(env, "LOGIN_RATE_PER_MINUTE", 10, 1, 1000),
    )
