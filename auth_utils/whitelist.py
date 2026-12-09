"""
白名單（ALLOWED_EMAILS）。這個網站每次查詢都花你的 Google Maps 額度，所以只開給
名單裡的人。登入時檢查一次，之後每個請求再檢查一次：從名單拿掉的人，
不用等 session 過期就立刻不能用。
"""

from __future__ import annotations


def is_allowed(email: str | None, allowed: frozenset[str]) -> bool:
    return (email or "").strip().lower() in allowed
