"""
七種交通方式（加上步行）的名稱、分類與額外時間。前端從 GET /api/meta 讀這一份。

額外時間是 Google 算不到、但實際一定會花的時間，直接加進門到門的總時間：
  機車     ＋3 分：停車、戴安全帽。
  開車     ＋8 分：找停車位。密室多在市區，這一項常常比開車本身還久。
  共享機車 ＋8 分：找車、解鎖 5 分＋還車拍照 3 分。
大眾運輸不加：Google 算的時間已經含走到車站和等車。
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlencode


@dataclass(frozen=True)
class Mode:
    key: str
    label: str
    group: str
    overhead_min: int = 0
    overhead_note: str = ""


GROUPS: dict[str, str] = {
    "own": "自己騎／開",
    "shared": "共享運具",
    "transit": "大眾運輸",
    "walk": "步行",
}

MODES: tuple[Mode, ...] = (
    Mode("scooter", "機車", "own", 3, "含停車、戴安全帽 3 分"),
    Mode("drive", "開車", "own", 8, "含找停車位 8 分"),
    Mode("shared-scooter", "共享機車", "shared", 8, "含找車解鎖 5 分、還車 3 分"),
    # 捷運這一類也包含輕軌（transit.py 的分類），但不寫進每條路線的說明：只搭一般捷運的路線
    # 寫「含輕軌」會讓人以為要轉輕軌。真的搭到輕軌時，路線名稱就看得出來。
    Mode("mrt", "捷運", "transit", 0, "時間已含走路和等車"),
    Mode("bus", "公車", "transit", 0, "時間已含走路和等車"),
    Mode("tra", "火車", "transit", 0, "台鐵；時間已含走路和等車"),
    Mode("hsr", "高鐵", "transit", 0, "時間已含走路和等車"),
    Mode("walk", "步行", "walk"),
)

BY_KEY: dict[str, Mode] = {m.key: m for m in MODES}
KEYS: tuple[str, ...] = tuple(m.key for m in MODES)
TRANSIT_KEYS: tuple[str, ...] = ("mrt", "bus", "tra", "hsr")
ORDER: dict[str, int] = {key: i for i, key in enumerate(KEYS)}

# 走路超過這麼久就不列出來（還是會算，只是標成「太遠」）。
WALK_MAX_MIN = 25

# Google Maps 導航連結的 travelmode。two-wheeler 是 Maps URLs 文件列的機車模式。
_TRAVELMODE = {
    "scooter": "two-wheeler",
    "shared-scooter": "two-wheeler",
    "drive": "driving",
    "mrt": "transit",
    "bus": "transit",
    "tra": "transit",
    "hsr": "transit",
    "walk": "walking",
}


def maps_url(mode_key: str, origin: dict, destination: dict) -> str:
    """Google Maps 導航連結（Maps URLs：不需要金鑰、不計費）。

    origin / destination 是 {"query": 地址或名稱, "placeId": 可省略}。
    """
    params = {"api": "1"}
    for prefix, point in (("origin", origin), ("destination", destination)):
        params[prefix] = point.get("query") or ""
        if point.get("placeId"):
            params[f"{prefix}_place_id"] = point["placeId"]
    params["travelmode"] = _TRAVELMODE[mode_key]
    return "https://www.google.com/maps/dir/?" + urlencode(params)


def as_json() -> dict:
    return {
        "groups": [{"key": k, "label": v} for k, v in GROUPS.items()],
        "modes": [
            {
                "key": m.key,
                "label": m.label,
                "group": m.group,
                "overheadMin": m.overhead_min,
                "overheadNote": m.overhead_note,
            }
            for m in MODES
        ],
        "walkMaxMin": WALK_MAX_MIN,
    }
