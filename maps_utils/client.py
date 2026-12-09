"""
Google Maps Platform 的 HTTP 出口：所有呼叫 Google 的地方都經過這裡。

★ 金鑰放在 X-Goog-Api-Key 標頭、不放網址：網址會出現在各種 log 裡。
★ 一定要帶 X-Goog-FieldMask：Places／Routes 的新版 API 沒有欄位遮罩直接回錯，
  而且計費等級由你要的欄位決定（要評分、營業時間就是比較貴的等級）。每個呼叫只要
  它真的用得到的欄位，遮罩寫在 places.py、routes.py 的常數裡。
★ requests.Session 不保證跨執行緒安全，而規劃行程會同時發十幾個請求，
  所以每條執行緒各用自己的 Session（threading.local）。
★ Google 的錯誤翻成使用者看得懂的話：403 多半是金鑰的 API 限制沒勾、或專案沒開
  帳單，這是架站的人要修的，回 503（NotConfigured）並說明去哪裡改。
"""

from __future__ import annotations

import logging
import threading

import requests

from errors import ApiError, NotConfigured, QuotaExceeded, UpstreamError

log = logging.getLogger(__name__)


class MapsClient:
    def __init__(self, api_key: str, timeout: int = 10):
        self._key = api_key
        self._timeout = timeout
        self._local = threading.local()

    @property
    def configured(self) -> bool:
        return bool(self._key)

    def _session(self) -> requests.Session:
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            self._local.session = session
        return session

    def post(self, url: str, body: dict, field_mask: str) -> dict:
        return self._send("POST", url, field_mask, json=body)

    def get(self, url: str, params: dict, field_mask: str) -> dict:
        return self._send("GET", url, field_mask, params=params)

    def _send(self, method: str, url: str, field_mask: str, **kwargs) -> dict:
        if not self._key:
            raise NotConfigured(
                "後端還沒設定 GOOGLE_MAPS_SERVER_KEY，查地點、評論和交通的功能暫時不能用。",
                code="maps_not_configured",
            )
        headers = {"X-Goog-Api-Key": self._key, "X-Goog-FieldMask": field_mask}
        try:
            response = self._session().request(method, url, headers=headers, timeout=self._timeout, **kwargs)
        except requests.Timeout:
            raise UpstreamError(f"Google 沒有在 {self._timeout} 秒內回應，請稍後再試。") from None
        except requests.RequestException as exc:
            log.warning("Google 連線失敗：%s %s（%s）", method, url, type(exc).__name__)
            raise UpstreamError("連不上 Google，請稍後再試。") from None
        if response.status_code == 200:
            try:
                return response.json()
            except ValueError:
                raise UpstreamError("Google 回了看不懂的資料。") from None
        raise _error(response, url)


def _error(response, url: str) -> ApiError:
    try:
        error = (response.json() or {}).get("error") or {}
    except ValueError:
        error = {}
    status = error.get("status") or ""
    message = (error.get("message") or "")[:300]
    log.warning("Google 回錯誤：HTTP %s %s %s：%s", response.status_code, status, url, message)
    api = "Routes API" if "routes.googleapis.com" in url else "Places API (New)"
    if response.status_code == 403 or status == "PERMISSION_DENIED":
        return NotConfigured(
            f"Google 拒絕了這把金鑰（{api}）。請到 Google Cloud 確認專案已啟用帳單、"
            f"已啟用 {api}，而且金鑰的「API 限制」有勾它。",
            code="maps_forbidden",
        )
    if response.status_code == 429 or status == "RESOURCE_EXHAUSTED":
        return QuotaExceeded(
            "Google Maps 今天的配額用完了（Google Cloud 上設定的每日上限）。明天再試，或到 Google Cloud 調高配額。",
            code="maps_quota",
        )
    if response.status_code == 400:
        return UpstreamError(f"Google 不接受這個查詢：{message or '格式不對'}", code="maps_bad_request")
    return UpstreamError(f"Google 暫時有問題（HTTP {response.status_code}），請稍後再試。")
