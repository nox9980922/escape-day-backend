"""PTT 列表的解析。下面的 HTML 是照 PTT 列表的結構自己寫的假資料，不是真的文章。"""

import pytest

from source_utils import ptt

# 1767225600 = 2026-01-01 08:00（台灣時間）
SAMPLE = """
<div class="r-list-container action-bar-margin bbs-screen">
  <div class="r-ent">
    <div class="nrec"><span class="hl f3">12</span></div>
    <div class="title"><a href="/bbs/True-Escape/M.1767225600.A.1F2.html">[揪團] 週六下午台北缺二</a></div>
    <div class="meta"><div class="author">tester1</div><div class="date"> 1/01</div></div>
  </div>
  <div class="r-ent">
    <div class="nrec"><span class="hl f1">爆</span></div>
    <div class="title"><a href="/bbs/True-Escape/M.1767312000.A.ABC.html">[心得] 範例工作室 範例主題 &amp; 其他 (無雷)</a></div>
    <div class="meta"><div class="author">tester2</div><div class="date"> 1/02</div></div>
  </div>
  <div class="r-ent">
    <div class="nrec"></div>
    <div class="title">(本文已被刪除) [tester3]</div>
    <div class="meta"><div class="author">-</div><div class="date"> 1/03</div></div>
  </div>
  <div class="r-ent">
    <div class="nrec"><span class="hl f1">X2</span></div>
    <div class="title"><a href="/bbs/True-Escape/M.1767398400.A.0D1.html">Re: [心得] 另一個主題 微雷</a></div>
    <div class="meta"><div class="author">tester4</div><div class="date"> 1/03</div></div>
  </div>
</div>
"""


def test_parse_list():
    results = ptt.parse(SAMPLE)
    assert [r["title"] for r in results] == [
        "[心得] 範例工作室 範例主題 & 其他 (無雷)",
        "Re: [心得] 另一個主題 微雷",
        "[揪團] 週六下午台北缺二",
    ]
    first = results[0]
    assert first["url"] == "https://www.ptt.cc/bbs/True-Escape/M.1767312000.A.ABC.html"
    assert first["date"] == "2026-01-02"
    assert first["push"] == 100
    assert first["category"] == "心得"
    assert first["spoiler"] == "無雷"
    assert results[1]["push"] == -20 and results[1]["spoiler"] == "微雷" and results[1]["category"] == ""
    assert results[2]["push"] == 12 and results[2]["category"] == "揪團"


@pytest.mark.parametrize("title, tag", [
    ("[心得] 無雷 範例", "無雷"),
    ("[心得] 範例（不劇透）", "無雷"),
    ("[心得] 範例 微雷", "微雷"),
    ("[心得] 範例 有雷", "有雷"),
    ("[心得] 前段無雷 後段有雷", "有雷"),
    ("[心得] 範例 防雷頁", "有雷"),
    ("[揪團] 週六下午", ""),
])
def test_spoiler_tag(title, tag):
    assert ptt.spoiler_tag(title) == tag


def test_search_url_is_encoded():
    assert ptt.search_url("迷霧 古宅") == "https://www.ptt.cc/bbs/True-Escape/search?q=%E8%BF%B7%E9%9C%A7+%E5%8F%A4%E5%AE%85"
