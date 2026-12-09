"""
每人每天的 Google 呼叫次數上限（DAILY_GOOGLE_CALLS_PER_USER）。

★ 先預約、再呼叫：一次規劃要發幾十個請求，先一次預約整批，額度不夠就整批不做。
  邊呼叫邊扣的話，額度在半路用完，會得到一份缺東缺西的行程，還白花了前面的錢。
★ 這是第二道防線。第一道是 Google Cloud 上的每日配額與預算警示（見 meta README），
  那一道擋的是「所有人加起來」與「程式有 bug 一直重試」。
"""

from __future__ import annotations

from datetime import date

from errors import QuotaExceeded


class Meter:
    def __init__(self, store, user_id: int, limit: int, day: date):
        self._store = store
        self._user_id = user_id
        self._limit = limit
        self._day = day

    def reserve(self, calls: int) -> None:
        if calls <= 0:
            return
        if not self._store.reserve_google_calls(self._user_id, self._day, calls, self._limit):
            raise QuotaExceeded(
                f"你今天的 Google 查詢次數不夠了（每人每天 {self._limit} 次，這次需要 {calls} 次）。"
                "明天再試，或請架站的人調高 DAILY_GOOGLE_CALLS_PER_USER。",
                code="daily_quota",
            )


class Unmetered:
    """排程用：不算在任何人頭上（排程本身的頻率就是上限）。"""

    def reserve(self, calls: int) -> None:
        return None
