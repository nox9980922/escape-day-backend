"""
API 會回給前端的錯誤。每一種都帶 HTTP 狀態碼與一句給人看的中文說明。

前端的 js/api.js 只看狀態碼決定怎麼處理（401 回登入畫面、403 說沒有權限、
其他用 toast 顯示 message），所以 message 要寫成使用者看得懂的話，不要放
例外的原文。
"""

from __future__ import annotations


class ApiError(Exception):
    status = 400

    def __init__(self, message: str, status: int | None = None, code: str = ""):
        super().__init__(message)
        self.message = message
        if status is not None:
            self.status = status
        self.code = code

    def to_json(self) -> dict:
        body = {"error": self.message}
        if self.code:
            body["code"] = self.code
        return body


class BadRequest(ApiError):
    status = 400


class Unauthorized(ApiError):
    status = 401


class Forbidden(ApiError):
    status = 403


class NotFound(ApiError):
    status = 404


class QuotaExceeded(ApiError):
    """這個人今天的 Google API 用量到上限了。"""

    status = 429


class NotConfigured(ApiError):
    """伺服器少了某個設定（例如還沒填 Google Maps 金鑰）。不是使用者的錯。"""

    status = 503


class UpstreamError(ApiError):
    """Google 或 PTT 回了錯誤、或連不上。"""

    status = 502
