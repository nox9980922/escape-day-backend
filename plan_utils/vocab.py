"""
密室資料的用詞：類別、類型標籤、難度。前端從 GET /api/meta 讀這一份，
不自己再寫一套，免得兩邊對不上。

難度用你習慣的說法：新手、中手、高手。工作室官網的寫法五花八門（星星、
「進階」、「燒腦」、「3/5」），map_difficulty() 把它們換成這三級；判斷不了的
一律「未標示」，寧可不分類也不要分錯。
"""

from __future__ import annotations

import re

CATEGORIES: tuple[str, ...] = ("密室逃脫", "實境解謎", "沉浸式劇場", "角色扮演", "其他")

TAGS: tuple[str, ...] = (
    "恐怖", "劇情", "機關", "解謎", "推理", "陣營", "角色扮演",
    "沉浸", "動作", "歡樂", "親子", "互動演員", "戶外",
)

DIFFICULTIES: dict[str, str] = {
    "beginner": "新手",
    "intermediate": "中手",
    "expert": "高手",
    "unknown": "未標示",
}

_BEGINNER = re.compile(r"新手|入門|簡單|初階|初級|輕鬆")
_INTERMEDIATE = re.compile(r"中手|中等|中階|中級|進階|普通|適中|中度")
_EXPERT = re.compile(r"高手|老手|困難|燒腦|高階|高級|硬核|地獄|重度|魔王|專家")
_FRACTION = re.compile(r"(\d+(?:\.\d+)?)\s*/\s*(\d+)")


def map_difficulty(raw: str) -> str:
    """把工作室自己的難度寫法換成 beginner / intermediate / expert / unknown。"""
    text = (raw or "").strip()
    if not text:
        return "unknown"

    # 「3/5」「4.5 / 5」：照比例換算。
    match = _FRACTION.search(text)
    if match:
        value, scale = float(match.group(1)), float(match.group(2))
        if scale > 0 and 0 < value <= scale:
            return _by_ratio(value / scale)

    # 星星：數實心星（★），有空心星（☆）的話用總數當分母，沒有就當滿分 5。
    filled = text.count("★")
    if filled:
        total = filled + text.count("☆")
        return _by_ratio(filled / (total if total > filled else 5))

    # 文字：先看高手，再看中手，最後看新手。「進階新手」這種混寫偏向難的那邊，
    # 因為把難的標成簡單，代價比反過來大。
    if _EXPERT.search(text):
        return "expert"
    if _INTERMEDIATE.search(text):
        return "intermediate"
    if _BEGINNER.search(text):
        return "beginner"
    return "unknown"


def _by_ratio(ratio: float) -> str:
    if ratio <= 0.4:
        return "beginner"
    if ratio <= 0.7:
        return "intermediate"
    return "expert"


def as_json() -> dict:
    return {
        "categories": list(CATEGORIES),
        "tags": list(TAGS),
        "difficulties": [{"key": k, "label": v} for k, v in DIFFICULTIES.items()],
    }
