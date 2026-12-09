"""
評論的劇透檢查與挑選（你要的是「三則詳細、不劇透」）。

1. 先把否定說法拿掉：「本篇無雷」「不劇透」「避免暴雷」本身不是雷，
   不拿掉的話，最守規矩的評論反而會被當成劇透。
2. 剩下的文字只要碰到劇透字詞（密碼是、答案、結局、最後一關、暗門、兇手……）
   就標「可能有雷」。寧可多標：標錯只是要多點一下才看得到，漏標會直接毀掉一場遊戲。
3. 挑三則：沒標雷的優先；其次是提到這個主題名稱的（Google 的評論是整間工作室的，
   一間常有好幾個主題）；再其次字數多的（你要詳細的）。不足三則才用標雷的補，
   前端會把它們模糊起來，點了才顯示。
4. 評論的字一個都不改。這是 Google 的規定，也是對寫評論的人的尊重。

★ 「雷」在台灣網路用語也指「很爛」（踩雷、很雷、雷點），所以單獨的「雷」不算，
  只算「有雷、微雷、大雷、劇透、暴雷、爆雷」這些明確指劇情的說法。
"""

from __future__ import annotations

import re

from plan_utils.counties import normalize

_SAFE = re.compile(
    r"(?:不|無|沒有?|零|防|怕|避免|以免|免得|不能|不想|不便|不方便|不多|不好|不會|盡量不|不要)"
    r"\s*(?:劇透|暴雷|爆雷|雷)"
    r"|no\s+spoilers?|spoiler[-\s]?free|without\s+spoil(?:ers|ing)?",
    re.IGNORECASE,
)

_SPOILER = re.compile(
    "|".join((
        r"劇透", r"暴雷", r"爆雷", r"有雷", r"微雷", r"大雷",
        r"密碼[是為:：]", r"答案", r"解答", r"謎底", r"攻略", r"解法", r"破關方法", r"通關方法",
        r"結局", r"最後一關", r"最後一個房間", r"最後的房間", r"最後一道",
        r"暗門", r"密道", r"機關在", r"鑰匙在", r"道具在", r"線索在",
        r"兇手", r"凶手", r"犯人是", r"真相是", r"反轉",
        r"(?:密碼|鎖|password|code).{0,8}\d{3,}",
        r"\bspoil", r"\bthe answer", r"\bthe code is", r"\bpassword is",
        r"\bplot twist", r"\bthe ending", r"\bthe killer", r"\bsecret door", r"\bhidden door",
    )),
    re.IGNORECASE,
)


def is_spoiler(text: str) -> bool:
    cleaned = _SAFE.sub(" ", text or "")
    return bool(_SPOILER.search(cleaned))


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", normalize(text or "")).lower()


def pick(reviews: list[dict], room_names: tuple[str, ...] | list[str] = (), want: int = 3) -> list[dict]:
    """從評論裡挑 want 則。每則多兩個欄位：spoiler（要不要模糊）、mentionsRoom。

    reviews 的每一則至少要有 "text"。沒有文字的（只給星星）不列。
    """
    names = [n for n in (_squash(name) for name in room_names) if len(n) >= 2]
    ranked = []
    for index, review in enumerate(reviews):
        text = review.get("text") or ""
        if not text.strip():
            continue
        spoiler = is_spoiler(text)
        squashed = _squash(text)
        mentions = any(name in squashed for name in names)
        key = (spoiler, not mentions, -len(text.strip()), index)
        ranked.append((key, {**review, "spoiler": spoiler, "mentionsRoom": mentions}))
    ranked.sort(key=lambda item: item[0])
    return [review for _, review in ranked[:want]]
