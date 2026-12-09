"""
依 IP 限制頻率（目前只用在登入）：每個 IP 每分鐘最多 LOGIN_RATE_PER_MINUTE 次。

★ 計數放在記憶體：Render 上有兩個 worker，各算各的，實際上限是設定值的兩倍。
  這裡要擋的是有人拿腳本狂打，不是精準計費，兩倍無妨，換來不用另外架 Redis。
★ 來源 IP 取 X-Forwarded-For 的「最後一個」：那是 Render 的代理伺服器親眼看到的
  連線來源。第一個是客戶端自己可以亂填的。
"""

from __future__ import annotations

import threading
import time
from collections import deque


class RateLimiter:
    MAX_KEYS = 10_000

    def __init__(self, per_minute: int, clock=time.monotonic):
        self._per_minute = per_minute
        self._clock = clock
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = self._clock()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= 60:
                hits.popleft()
            if len(hits) >= self._per_minute:
                return False
            hits.append(now)
            if len(self._hits) > self.MAX_KEYS:
                self._prune(now)
            return True

    def _prune(self, now: float) -> None:
        for key in [k for k, v in self._hits.items() if not v or now - v[-1] >= 60]:
            del self._hits[key]


def client_ip(request) -> str:
    forwarded = [part.strip() for part in (request.headers.get("X-Forwarded-For") or "").split(",") if part.strip()]
    if forwarded:
        return forwarded[-1]
    return request.remote_addr or "unknown"
