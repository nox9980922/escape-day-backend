"""
PTT 密室逃脫板（True-Escape）的心得搜尋：只列標題、日期、推文數、雷度標記和連結。

★ 為什麼只列標題：PTT 的 robots.txt 允許「搜尋」用途（列出連結和短摘錄），但不讓
  AI 代理讀取，也不准拿去訓練。這個後端以自己的身分查搜尋頁，只取列表上本來就公開
  的標題資訊，不讀內文、不做摘要。內容請點連結到 PTT 自己看。
★ 結果快取 PTT_CACHE_SECONDS（預設 6 小時，存在 ptt_cache 表），同一個主題名稱
  不重複打擾 PTT。
★ 列表上的日期只有「月/日」，沒有年份。年份從文章代碼推回來：
  M.1735660800.A.1F2 中間的數字就是發文時間（Unix 時間戳）。
★ 標題的雷度：PTT 習慣在標題寫「無雷／微雷／有雷」。「防雷」在 PTT 是「下面有雷，
  先空幾行」的意思，所以算有雷。標題同時有「無雷」和「有雷」（例如前段無雷、後段
  有雷）時算有雷，理由同 plan_utils/spoilers.py：寧可多標。
"""

from __future__ import annotations

import re
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urlencode

import requests

from errors import UpstreamError
from plan_utils.clock import TW

BOARD = "True-Escape"
BASE = "https://www.ptt.cc"
SEARCH_URL = f"{BASE}/bbs/{BOARD}/search"
USER_AGENT = "escape-day-backend/1.0"
MAX_RESULTS = 20
MAX_QUERY_LEN = 40

_HREF = re.compile(r"^/bbs/True-Escape/M\.(\d{9,11})\.A\.[0-9A-F]{1,4}\.html$")
_CATEGORY = re.compile(r"^\s*[\[［【]([^\]］】]{1,8})[\]］】]")
_NEGATED = re.compile(r"(?:無|沒有?|零|不)\s*(?:劇透|暴雷|爆雷|雷)")
_HEAVY = re.compile(r"有雷|大雷|全雷|劇透|暴雷|爆雷|防雷")
_LIGHT = re.compile(r"微雷|小雷")


def search_url(query: str) -> str:
    return SEARCH_URL + "?" + urlencode({"q": query})


def spoiler_tag(title: str) -> str:
    """回 "有雷"、"微雷"、"無雷"，或空字串（標題沒寫）。"""
    without_negations = _NEGATED.sub(" ", title)
    if _HEAVY.search(without_negations):
        return "有雷"
    if _LIGHT.search(without_negations):
        return "微雷"
    if _NEGATED.search(title):
        return "無雷"
    return ""


def _push(text: str) -> int:
    """推文數：數字、「爆」（100 以上）、「X1」…「XX」（噓文多）。"""
    text = text.strip()
    if not text:
        return 0
    if text == "爆":
        return 100
    if text.startswith("X"):
        rest = text[1:]
        if rest == "X":
            return -100
        return -10 * int(rest) if rest.isdigit() else -10
    return int(text) if text.isdigit() else 0


class _ListParser(HTMLParser):
    """抓出每個 <div class="r-ent"> 裡的標題、連結、推文數。"""

    _FIELDS = ("title", "nrec")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.entries: list[dict] = []
        self._entry: dict | None = None
        self._depth = 0
        self._field: str | None = None
        self._field_depth = 0
        self._in_link = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "div":
            classes = (attributes.get("class") or "").split()
            if self._entry is None:
                if "r-ent" in classes:
                    self._entry = {"title": "", "href": "", "nrec": ""}
                    self._depth = 1
                return
            self._depth += 1
            for name in self._FIELDS:
                if name in classes:
                    self._field, self._field_depth = name, self._depth
        elif tag == "a" and self._entry is not None and self._field == "title":
            self._entry["href"] = attributes.get("href") or ""
            self._in_link = True

    def handle_endtag(self, tag):
        if tag == "a":
            self._in_link = False
            return
        if tag != "div" or self._entry is None:
            return
        if self._field and self._depth == self._field_depth:
            self._field = None
        self._depth -= 1
        if self._depth == 0:
            self.entries.append(self._entry)
            self._entry = None

    def handle_data(self, data):
        if self._entry is None or self._field is None:
            return
        if self._field == "title":
            if self._in_link:
                self._entry["title"] += data
        else:
            self._entry[self._field] += data


def parse(html: str) -> list[dict]:
    parser = _ListParser()
    parser.feed(html)
    parser.close()
    results = []
    for entry in parser.entries:
        href = entry["href"].strip()
        match = _HREF.match(href)
        if not match:
            continue  # 被刪除的文章沒有連結
        title = " ".join(entry["title"].split())
        if not title:
            continue
        category = _CATEGORY.match(title)
        results.append({
            "title": title,
            "url": BASE + href,
            "date": datetime.fromtimestamp(int(match.group(1)), TW).date().isoformat(),
            "push": _push(entry["nrec"]),
            "category": category.group(1).strip() if category else "",
            "spoiler": spoiler_tag(title),
        })
    # 心得文排前面；sort 是穩定排序，同一組裡維持 PTT 的順序（新的在前）。
    results.sort(key=lambda r: 0 if "心得" in r["title"] else 1)
    return results


class PttClient:
    def __init__(self, timeout: int = 10):
        self._timeout = timeout

    def search(self, query: str) -> list[dict]:
        try:
            response = requests.get(
                SEARCH_URL,
                params={"q": query},
                headers={"User-Agent": USER_AGENT},
                timeout=self._timeout,
            )
        except requests.RequestException:
            raise UpstreamError("暫時連不到 PTT，可以直接點連結到 PTT 搜尋。") from None
        if response.status_code == 404:
            return []  # 沒有符合的文章時 PTT 回 404
        if response.status_code != 200:
            raise UpstreamError(f"PTT 回了錯誤（HTTP {response.status_code}），可以直接點連結到 PTT 搜尋。")
        response.encoding = "utf-8"
        return parse(response.text)[:MAX_RESULTS]
