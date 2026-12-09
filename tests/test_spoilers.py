import pytest

from plan_utils.spoilers import is_spoiler, pick


@pytest.mark.parametrize("text", [
    "本篇無雷，整體很推，關卡設計很流暢。",
    "不劇透的說，演員的互動超有誠意。",
    "為了避免暴雷就不多說了，總之很值得。",
    "這間真的很雷，不推。",  # 「雷」＝爛，不是劇透
    "踩雷了，空間很小。",
    "No spoilers here, just go and enjoy.",
])
def test_not_spoiler(text):
    assert not is_spoiler(text)


@pytest.mark.parametrize("text", [
    "最後一關的暗門很難找。",
    "密碼是 1234 啦。",
    "結局很感人。",
    "兇手竟然是管家！",
    "微雷：中間有一段要分組。",
    "The code is hidden behind the clock.",
    "鎖的號碼 0428 要從日曆找",
])
def test_spoiler(text):
    assert is_spoiler(text)


def test_pick_prefers_clean_then_room_mention_then_length():
    reviews = [
        {"text": "短短的好評"},
        {"text": "結局很感人，但我不能說太多。" * 3},  # 標雷
        {"text": "很長的一則詳細評論，主持人很用心，道具質感也好，" * 2},
        {"text": "「迷霧古宅」真的好玩，推薦！"},
        {"text": ""},  # 只有星星
    ]
    picked = pick(reviews, room_names=["迷霧 古宅"])
    assert [p["text"][:4] for p in picked] == ["「迷霧古", "很長的一", "短短的好"]
    assert [p["spoiler"] for p in picked] == [False, False, False]
    assert picked[0]["mentionsRoom"] is True


def test_pick_fills_with_spoilers_when_needed():
    picked = pick([{"text": "結局很棒"}, {"text": "好玩"}], want=3)
    assert [p["text"] for p in picked] == ["好玩", "結局很棒"]
    assert picked[1]["spoiler"] is True
