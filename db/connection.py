"""
資料庫連線：每次使用各自開一條、用完就關，同時連線數用號誌限制。

    with database.connection() as conn:
        with conn.cursor() as cur:
            ...

交易語意：正常離開 with 就 commit，拋例外就 rollback（psycopg 的 `with conn:`）。

★ 不用連線池。Render 免費方案閒置時會凍結容器，連線池負責建立連線的背景執行緒
  不保證會跟著醒來：池子以為自己有連線，實際上一條都拿不到，而且不留下任何錯誤
  紀錄。朋友的 boo-king-king 在同一種託管方式上實際遇過，所以直接沿用他實測後
  的結論：每次自己開、自己關，沒有跨請求的共用狀態，就不會「壞掉之後一直壞著」。
★ 號誌不能省：拿掉連線池，也拿掉了它順便提供的「同時最多幾條」上限。Render 免費
  方案只有 0.1 CPU，尖峰時沒有上限會讓整個服務一起卡住。等不到名額最多等
  SLOT_WAIT 秒，然後明確失敗（503），不要變成無限長的佇列。
★ Render 與 Neon 必須開在同一區（新加坡）：每次請求都要握手一次，跨區時光是
  握手就要一秒以上。
"""

from __future__ import annotations

import threading
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from db import schema

# 等不到名額最多等多久。超過就明確失敗。
SLOT_WAIT = 20

# 單次連線的握手上限。同區正常不到一秒，10 秒代表真的有問題。
CONNECT_TIMEOUT = 10


class DatabaseBusy(Exception):
    """同時連線數已達上限，而且等不到名額。"""


class Database:
    def __init__(self, url: str, max_concurrent: int = 5):
        self._url = url
        self._slots = threading.BoundedSemaphore(max_concurrent)
        self.max_concurrent = max_concurrent

    @contextmanager
    def connection(self):
        if not self._slots.acquire(timeout=SLOT_WAIT):
            raise DatabaseBusy(
                f"資料庫同時連線已達上限（{self.max_concurrent}），等待 {SLOT_WAIT} 秒仍拿不到。"
            )
        try:
            conn = psycopg.connect(self._url, connect_timeout=CONNECT_TIMEOUT, row_factory=dict_row)
            try:
                _configure(conn)
                schema.ensure_ready(conn)
                with conn:
                    yield conn
            finally:
                conn.close()
        finally:
            self._slots.release()


def _configure(conn) -> None:
    """每條新連線建立後跑一次。

    把 idle_in_transaction_session_timeout 從 Postgres 預設的 5 分鐘收緊到 10 秒。
    這個後端的交易都是幾毫秒的本地操作，不會在交易裡等外部任何東西（呼叫 Google
    一律在交易外做）；卡在交易裡超過 10 秒只可能是出錯了，早點放掉比握著鎖好。
    """
    with conn.cursor() as cur:
        cur.execute("SET idle_in_transaction_session_timeout = '10s'")
    conn.commit()
