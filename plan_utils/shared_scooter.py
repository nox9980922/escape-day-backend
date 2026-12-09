"""
共享機車：哪些縣市有哪幾家。路段兩端的縣市要有同一家，才列「共享機車」這個選項
（在 A 家借、只能在 A 家的範圍還）。

★ 這張表是 2026-12-08 用公開報導與業者公告整理的，不是業者給的資料：
  - WeMo：台北全區；新北板橋、新店、中和、永和、三重、蘆洲、新莊、淡水，
    2026-10-23 起加竹圍、紅樹林、淡水新市鎮；高雄左營、三民、鼓山、前金、新興、
    鹽埕、苓雅、前鎮、鳳山；台中（2026 年報導有營運數據）。桃園預計 2027 年。
    2025-11 起 WeMo 的車也能用 iRent App 借。
  - GoShare：台北、新北、桃園、台南（東區、北區、中西區）、雲林（斗六，2026-01
    加西螺）。
  - iRent：新竹（竹北、寶山、新竹市東區，2024 年起）。2025-07-01 退出桃園。
  查不到近期資料的組合（例如 GoShare 台中、iRent 台南）一律不列：列了但其實沒有，
  會讓人在路邊找不到車；沒列但其實有，最多是少一個選項，機車的時間也能參考。
★ 每家的範圍只到行政區，而且會變。前端在這個選項旁邊一律提醒「以 App 為準」。
  這張表建議每半年對一次各家 App 的服務範圍。
"""

from __future__ import annotations

CHECKED_ON = "2026-12-08"

# 縣市 → ((業者, 範圍說明), ...)。範圍說明空白＝沒查到更細的範圍。
COVERAGE: dict[str, tuple[tuple[str, str], ...]] = {
    "taipei": (("WeMo", "全區"), ("GoShare", ""), ("iRent", "WeMo 車輛")),
    "new-taipei": (
        ("WeMo", "板橋、新店、中和、永和、三重、蘆洲、新莊、淡水"),
        ("GoShare", ""),
        ("iRent", "WeMo 車輛"),
    ),
    "taoyuan": (("GoShare", ""),),
    "hsinchu-city": (("iRent", "東區"),),
    "hsinchu-county": (("iRent", "竹北、寶山"),),
    "taichung": (("WeMo", ""),),
    "tainan": (("GoShare", "東區、北區、中西區"),),
    "kaohsiung": (("WeMo", "左營、三民、鼓山、前金、新興、鹽埕、苓雅、前鎮、鳳山"),),
    "yunlin": (("GoShare", "斗六、西螺"),),
}


# 可以跨縣市借還的組合：雙北各家都是同一個營運範圍。其他跨縣市一律不算，
# 例如 GoShare 台北借、桃園還，實際上多半不行，而且路程也遠超過一顆電池。
SAME_AREA: tuple[frozenset[str], ...] = (frozenset({"taipei", "new-taipei"}),)

# 超過這個距離就不建議共享機車（電量、計時費用都不划算）。
MAX_KM = 30


def operators(county: str | None) -> list[dict]:
    return [{"name": name, "area": area} for name, area in COVERAGE.get(county or "", ())]


def common_operators(from_county: str | None, to_county: str | None) -> list[str]:
    """兩端都有服務、而且可以這樣借還的業者（借、還要同一家、同一個營運範圍）。"""
    if from_county != to_county and not any({from_county, to_county} <= area for area in SAME_AREA):
        return []
    start = [name for name, _ in COVERAGE.get(from_county or "", ())]
    end = {name for name, _ in COVERAGE.get(to_county or "", ())}
    return [name for name in start if name in end]


def as_json() -> dict:
    return {
        "checkedOn": CHECKED_ON,
        "counties": {slug: operators(slug) for slug in COVERAGE},
    }
