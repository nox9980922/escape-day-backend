"""
登入後的 session token：後端自己發，前端放在 Authorization: Bearer 標頭。

★ token = 隨機部分（256 位元）＋「.」＋標籤（HMAC-SHA256(金鑰, 隨機部分) 的前 128 位元）。
  標籤只用來擋偽造：沒有金鑰的人隨便湊一串字，在記憶體裡就被擋下，不會連資料庫。
  為什麼要擋在資料庫前面：Neon 免費方案每月只有 100 CU-hours，資料庫每被叫醒一次至少
  醒 5 分鐘。如果任何一串亂碼都會讓後端查一次資料庫，有人每 5 分鐘送一個請求，就能讓
  資料庫整個月不睡、把額度燒完，整個網站跟著停（而且這種頻率低到不像攻擊）。
  標籤對了不代表 token 有效：過期了沒有、登出了沒有，還是查資料庫才算數。
★ 金鑰從 DATABASE_URL 推導，不必另外設定。拿得到 DATABASE_URL 的人本來就能直接改
  sessions 表，所以這把金鑰不會多洩漏什麼。換了資料庫密碼，大家重新登入一次就好。
★ 資料庫只存整個 token 的 SHA-256。資料庫外洩時，拿到的雜湊不能拿來登入。
  token 本身有 256 位元的隨機性，不需要加鹽或慢雜湊（那是給人類密碼用的）。
★ 閒置 SESSION_IDLE_DAYS 天（預設 90）沒用就失效；有在用的話，每小時最多延長一次
  （見 db/users.py），不必每個請求都寫一次資料庫。
"""

from __future__ import annotations

import base64
import functools
import hashlib
import hmac
import secrets

BODY_LEN = 43  # secrets.token_urlsafe(32)：32 bytes 的 base64url，去掉補位的「=」
TAG_LEN = 22   # 16 bytes 的 base64url，去掉補位


@functools.lru_cache(maxsize=4)
def _key(secret: str) -> bytes:
    return hashlib.sha256(b"escape-day/session-tag\0" + secret.encode("utf-8")).digest()


def _tag(body: str, secret: str) -> str:
    digest = hmac.new(_key(secret), body.encode("utf-8"), hashlib.sha256).digest()[:16]
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def new_token(secret: str) -> str:
    """secret 傳 DATABASE_URL（settings.database_url）。"""
    body = secrets.token_urlsafe(32)
    return f"{body}.{_tag(body, secret)}"


def looks_valid(token: str, secret: str) -> bool:
    """標籤對不對。只看記憶體，不碰資料庫；對了還要再查資料庫才知道有沒有過期。"""
    body, dot, tag = token.rpartition(".")
    if not dot or len(body) != BODY_LEN or len(tag) != TAG_LEN:
        return False
    return hmac.compare_digest(tag.encode("utf-8"), _tag(body, secret).encode("ascii"))


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def bearer(header: str | None) -> str | None:
    if not header:
        return None
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer":
        return None
    value = value.strip()
    return value if 20 <= len(value) <= 200 else None
