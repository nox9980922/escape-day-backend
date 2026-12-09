"""
驗證前端送來的 Google ID token（Google Identity Services 給的 credential）。

★ 用 google-auth 的 verify_oauth2_token：用 Google 公開的憑證檢查簽章、
  aud 必須是我們的 Client ID、exp 沒過期、iss 是 Google。
★ Google 的公開憑證不用每次下載：CacheControl 依 Google 回的 Cache-Control 標頭快取
  （通常幾個小時）。
★ 下載憑證的逾時，google-auth 預設 120 秒，比 Render 上 gunicorn 的 60 秒還長，
  卡住時整個請求會被砍掉而且沒有錯誤訊息。所以包一層改成 HTTP_TIMEOUT_SECONDS。
★ 驗簽前先做便宜的檢查（三段、標頭是 RS256 而且有 kid）：亂七八糟的字串
  不值得為它下載憑證。
★ email_verified 必須是 True：白名單比對的是 email，沒驗證過的 email 不能信。
"""

from __future__ import annotations

import base64
import json

import requests
from cachecontrol import CacheControl
from google.auth import exceptions as google_exceptions
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from errors import Unauthorized, UpstreamError

ISSUERS = ("accounts.google.com", "https://accounts.google.com")


class _TimeoutRequest(google_requests.Request):
    def __init__(self, session, timeout: int):
        super().__init__(session=session)
        self._timeout = timeout

    def __call__(self, url, method="GET", body=None, headers=None, timeout=None, **kwargs):
        return super().__call__(url, method=method, body=body, headers=headers,
                                timeout=timeout or self._timeout, **kwargs)


def _header(token: str) -> dict | None:
    parts = token.split(".")
    if len(parts) != 3:
        return None
    segment = parts[0] + "=" * (-len(parts[0]) % 4)
    try:
        header = json.loads(base64.urlsafe_b64decode(segment))
    except ValueError:  # 包含 binascii.Error、JSONDecodeError、UnicodeDecodeError
        return None
    return header if isinstance(header, dict) else None


def check_claims(claims: dict) -> dict:
    if claims.get("iss") not in ISSUERS:
        raise Unauthorized("這不是 Google 發的登入資料。")
    email = (claims.get("email") or "").strip().lower()
    if not email or claims.get("email_verified") is not True:
        raise Unauthorized("這個 Google 帳號的 email 還沒驗證，不能登入。")
    if not claims.get("sub"):
        raise Unauthorized("登入資料不完整，請重新登入。")
    return {"sub": str(claims["sub"]), "email": email, "name": (claims.get("name") or "")[:80]}


class GoogleVerifier:
    def __init__(self, client_id: str, timeout: int = 10):
        self._client_id = client_id
        self._request = _TimeoutRequest(CacheControl(requests.Session()), timeout)

    def __call__(self, credential) -> dict:
        if not isinstance(credential, str) or not 20 <= len(credential) <= 4096:
            raise Unauthorized("登入資料不完整，請重新登入。")
        header = _header(credential)
        if not header or header.get("alg") != "RS256" or not header.get("kid"):
            raise Unauthorized("登入資料格式不對，請重新登入。")
        try:
            claims = id_token.verify_oauth2_token(
                credential, self._request, audience=self._client_id, clock_skew_in_seconds=10,
            )
        except google_exceptions.TransportError:
            raise UpstreamError("暫時連不到 Google 驗證登入，請稍後再試。") from None
        except (google_exceptions.GoogleAuthError, ValueError):
            raise Unauthorized("Google 登入驗證失敗，請重新登入。") from None
        return check_claims(claims)
