"""
台灣 22 個縣市：網址用的代號、中文名、逃脫吧的城市代碼、搜尋範圍。

★ 中文名一律用「台」：Google 的繁中地址寫「臺北市」，使用者打字多半寫「台北市」，
  比對前先用 normalize() 把「臺」換成「台」，兩邊才對得上。
★ bbox 是概略的範圍框（南、西、北、東），只給 Google Text Search 的
  locationRestriction 用。相鄰縣市的框會重疊，所以框只負責「縮小搜尋範圍」，
  一間工作室屬於哪個縣市，最後由地址裡的縣市名決定（county_of_address）。
★ Google Text Search 一個關鍵字最多回 60 筆。工作室多的六都另外列了行政區，
  排程會用「密室逃脫 中山區」這種關鍵字分區搜，才不會被 60 筆的上限截掉。
★ 逃脫吧的城市代碼是從它「找好遊戲」頁的城市選單看來的。新竹縣沒有自己的代碼
  （選單裡只有新竹市），澎湖、金門、連江共用 500。
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlencode


@dataclass(frozen=True)
class County:
    slug: str
    name: str
    region: str
    escape_bar_code: int
    bbox: tuple[float, float, float, float]  # 南、西、北、東
    districts: tuple[str, ...] = ()

    @property
    def center(self) -> tuple[float, float]:
        south, west, north, east = self.bbox
        return ((south + north) / 2, (west + east) / 2)


COUNTIES: tuple[County, ...] = (
    County("taipei", "台北市", "北部", 101, (24.96, 121.45, 25.21, 121.67), (
        "中正區", "大同區", "中山區", "松山區", "大安區", "萬華區",
        "信義區", "士林區", "北投區", "內湖區", "南港區", "文山區",
    )),
    County("new-taipei", "新北市", "北部", 102, (24.67, 121.28, 25.30, 122.01), (
        "板橋區", "中和區", "永和區", "新莊區", "三重區", "新店區", "土城區",
        "蘆洲區", "汐止區", "樹林區", "淡水區", "林口區", "三峽區", "鶯歌區",
    )),
    County("keelung", "基隆市", "北部", 103, (25.05, 121.62, 25.20, 121.80)),
    County("taoyuan", "桃園市", "北部", 104, (24.59, 120.97, 25.12, 121.48), (
        "桃園區", "中壢區", "平鎮區", "八德區", "龜山區", "蘆竹區", "楊梅區",
    )),
    County("hsinchu-city", "新竹市", "北部", 105, (24.72, 120.88, 24.86, 121.03)),
    County("hsinchu-county", "新竹縣", "北部", 105, (24.42, 120.90, 24.95, 121.42)),
    County("yilan", "宜蘭縣", "東部", 107, (24.31, 121.31, 24.99, 121.98)),
    County("miaoli", "苗栗縣", "中部", 201, (24.25, 120.61, 24.75, 121.27)),
    County("taichung", "台中市", "中部", 202, (23.99, 120.46, 24.45, 121.46), (
        "中區", "東區", "南區", "西區", "北區", "西屯區", "南屯區",
        "北屯區", "大里區", "太平區", "豐原區",
    )),
    County("changhua", "彰化縣", "中部", 203, (23.79, 120.24, 24.21, 120.70)),
    County("nantou", "南投縣", "中部", 204, (23.44, 120.62, 24.25, 121.35)),
    County("yunlin", "雲林縣", "中部", 205, (23.50, 120.13, 23.83, 120.73)),
    County("chiayi-city", "嘉義市", "南部", 301, (23.43, 120.39, 23.52, 120.50)),
    County("chiayi-county", "嘉義縣", "南部", 302, (23.10, 120.10, 23.67, 120.99)),
    County("tainan", "台南市", "南部", 303, (22.88, 120.03, 23.42, 120.66), (
        "中西區", "東區", "南區", "北區", "安平區", "安南區", "永康區", "仁德區",
    )),
    County("kaohsiung", "高雄市", "南部", 304, (22.47, 120.17, 23.47, 121.05), (
        "新興區", "前金區", "苓雅區", "鹽埕區", "鼓山區", "前鎮區",
        "三民區", "左營區", "楠梓區", "鳳山區",
    )),
    County("pingtung", "屏東縣", "南部", 305, (21.90, 120.41, 22.88, 120.91)),
    County("hualien", "花蓮縣", "東部", 401, (23.10, 120.98, 24.37, 121.75)),
    County("taitung", "台東縣", "東部", 402, (21.95, 120.74, 23.45, 121.60)),
    County("penghu", "澎湖縣", "離島", 500, (23.15, 119.30, 23.80, 119.75)),
    County("kinmen", "金門縣", "離島", 500, (24.38, 118.13, 24.55, 118.48)),
    County("lienchiang", "連江縣", "離島", 500, (25.93, 119.90, 26.40, 120.52)),
)

BY_SLUG: dict[str, County] = {c.slug: c for c in COUNTIES}

# 住宿推薦「坐車來的人」那一組用的主要車站（Google 搜尋字串）。有高鐵站又離市區
# 遠的縣市，選市區的台鐵站：隔天要搭高鐵，從市區車站轉過去也方便，反過來就不一定。
MAIN_STATIONS: dict[str, str] = {
    "taipei": "台北車站",
    "new-taipei": "板橋車站",
    "keelung": "基隆車站",
    "taoyuan": "桃園車站",
    "hsinchu-city": "新竹車站",
    "hsinchu-county": "竹北車站",
    "yilan": "宜蘭車站",
    "miaoli": "苗栗車站",
    "taichung": "台中車站",
    "changhua": "彰化車站",
    "nantou": "南投轉運站",
    "yunlin": "斗六車站",
    "chiayi-city": "嘉義車站",
    "chiayi-county": "高鐵嘉義站",
    "tainan": "台南車站",
    "kaohsiung": "高雄車站",
    "pingtung": "屏東車站",
    "hualien": "花蓮車站",
    "taitung": "台東車站",
    "penghu": "馬公港",
    "kinmen": "金門機場",
    "lienchiang": "南竿機場",
}

# 英文地址的縣市名（Google 偶爾回英文）。長的放前面：「New Taipei City」裡面
# 也有「Taipei City」，先比到長的才不會把新北當成台北。
_ENGLISH = (
    ("New Taipei City", "new-taipei"), ("Taipei City", "taipei"),
    ("Keelung City", "keelung"), ("Taoyuan City", "taoyuan"),
    ("Hsinchu County", "hsinchu-county"), ("Hsinchu City", "hsinchu-city"),
    ("Yilan County", "yilan"), ("Miaoli County", "miaoli"),
    ("Taichung City", "taichung"), ("Changhua County", "changhua"),
    ("Nantou County", "nantou"), ("Yunlin County", "yunlin"),
    ("Chiayi County", "chiayi-county"), ("Chiayi City", "chiayi-city"),
    ("Tainan City", "tainan"), ("Kaohsiung City", "kaohsiung"),
    ("Pingtung County", "pingtung"), ("Hualien County", "hualien"),
    ("Taitung County", "taitung"), ("Penghu County", "penghu"),
    ("Kinmen County", "kinmen"), ("Lienchiang County", "lienchiang"),
)


def normalize(text: str) -> str:
    return (text or "").replace("臺", "台")


def get(slug: str) -> County | None:
    return BY_SLUG.get(slug)


def county_of_address(address: str) -> str | None:
    """從地址找出縣市代號；找不到回 None。"""
    text = normalize(address)
    for county in COUNTIES:
        if county.name in text:
            return county.slug
    for english, slug in _ENGLISH:
        if english in (address or ""):
            return slug
    return None


# 逃脫吧「找好遊戲」頁的難度篩選代碼：2＝中度玩家（已確認），3＝重度解謎
# （照順序推測，請在部署後實際點一次確認，見 meta repo README 的驗證段落）。
ESCAPE_BAR_DIFFICULTY_TAG = {"intermediate": 2, "expert": 3}


def escape_bar_url(county: County, difficulty: str | None = None) -> str:
    """逃脫吧自己的篩選頁：只放連結，不抓內容（逃脫吧條款禁止自動存取）。"""
    params: dict[str, object] = {"city": county.escape_bar_code}
    if difficulty:
        params["tags"] = ESCAPE_BAR_DIFFICULTY_TAG[difficulty]
    params["status"] = "active"
    params["sort"] = "rating_desc"
    return "https://escape.bar/games?" + urlencode(params)


def location_restriction(county: County) -> dict:
    south, west, north, east = county.bbox
    return {"rectangle": {
        "low": {"latitude": south, "longitude": west},
        "high": {"latitude": north, "longitude": east},
    }}


def as_json(county: County) -> dict:
    lat, lng = county.center
    return {
        "slug": county.slug,
        "name": county.name,
        "region": county.region,
        "center": {"lat": round(lat, 4), "lng": round(lng, 4)},
        "escapeBar": {
            "all": escape_bar_url(county),
            "intermediate": escape_bar_url(county, "intermediate"),
            "expert": escape_bar_url(county, "expert"),
        },
    }
