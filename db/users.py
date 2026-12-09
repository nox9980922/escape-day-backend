"""
使用者與 session。

★ 同一個人用 google_sub（Google 帳號的永久編號）認，不用 email：Google 帳號的
  email 可以改，sub 不會變。email 改了就跟著更新。
★ 如果白名單上的 email 已經被另一個 Google 帳號綁走（理論上不會發生，除非有人
  把舊 email 讓出去又被別人註冊），拒絕登入，不要讓第二個人接手第一個人的資料。
"""

from __future__ import annotations

from psycopg import errors as pg_errors

from errors import Forbidden

# 有在用的 session，最多每小時延長一次，不必每個請求都寫一次資料庫。
TOUCH_EVERY = "1 hour"


def upsert_user(conn, *, email: str, google_sub: str, name: str) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM users WHERE google_sub = %s", (google_sub,))
        existing = cur.fetchone()
        if existing:
            try:
                cur.execute(
                    """
                    UPDATE users SET email = %s, name = %s, last_login_at = now()
                     WHERE id = %s
                    RETURNING id, email, name
                    """,
                    (email, name, existing["id"]),
                )
            except pg_errors.UniqueViolation:
                raise Forbidden("這個 email 已經屬於另一個帳號，請聯絡架站的人。") from None
            return cur.fetchone()

        cur.execute(
            """
            INSERT INTO users (email, google_sub, name, last_login_at)
            VALUES (%s, %s, %s, now())
            ON CONFLICT (email) DO UPDATE
               SET google_sub = EXCLUDED.google_sub, name = EXCLUDED.name, last_login_at = now()
             WHERE users.google_sub IS NULL
            RETURNING id, email, name
            """,
            (email, google_sub, name),
        )
        row = cur.fetchone()
    if row is None:
        raise Forbidden("這個 email 已經綁定另一個 Google 帳號，請聯絡架站的人。")
    return row


def create_session(conn, user_id: int, token_hash: str, idle_days: int) -> None:
    with conn.cursor() as cur:
        # 順手清掉過期的，表不會越長越大。
        cur.execute(
            "DELETE FROM sessions WHERE last_used_at < now() - make_interval(days => %s::int)",
            (idle_days,),
        )
        cur.execute("INSERT INTO sessions (token_hash, user_id) VALUES (%s, %s)", (token_hash, user_id))


def resolve_session(conn, token_hash: str, idle_days: int) -> dict | None:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT u.id, u.email, u.name
              FROM sessions s JOIN users u ON u.id = s.user_id
             WHERE s.token_hash = %s
               AND s.last_used_at > now() - make_interval(days => %s::int)
            """,
            (token_hash, idle_days),
        )
        user = cur.fetchone()
        if user is not None:
            cur.execute(
                f"""
                UPDATE sessions SET last_used_at = now()
                 WHERE token_hash = %s AND last_used_at < now() - interval '{TOUCH_EVERY}'
                """,
                (token_hash,),
            )
    return user


def delete_session(conn, token_hash: str) -> None:
    with conn.cursor() as cur:
        cur.execute("DELETE FROM sessions WHERE token_hash = %s", (token_hash,))
