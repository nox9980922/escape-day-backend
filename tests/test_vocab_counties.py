from urllib.parse import parse_qs, urlparse

import pytest

from plan_utils import counties, shared_scooter, vocab


def test_twenty_two_counties_with_unique_slugs_and_stations():
    slugs = [c.slug for c in counties.COUNTIES]
    assert len(slugs) == 22 == len(set(slugs))
    assert set(counties.MAIN_STATIONS) == set(slugs)
    for county in counties.COUNTIES:
        south, west, north, east = county.bbox
        assert south < north and west < east


@pytest.mark.parametrize("address, slug", [
    ("100臺灣臺北市中正區忠孝西路一段49號", "taipei"),
    ("台北市大安區", "taipei"),
    ("220新北市板橋區縣民大道二段7號", "new-taipei"),
    ("No. 7, Section 2, Xianmin Blvd, Banqiao District, New Taipei City", "new-taipei"),
    ("No. 1, Zhongxiao W Rd, Zhongzheng District, Taipei City", "taipei"),
    ("800高雄市新興區", "kaohsiung"),
    ("嘉義市東區", "chiayi-city"),
    ("嘉義縣太保市", "chiayi-county"),
    ("某個沒有縣市的地址", None),
])
def test_county_of_address(address, slug):
    assert counties.county_of_address(address) == slug


def test_escape_bar_links():
    kaohsiung = counties.get("kaohsiung")
    query = parse_qs(urlparse(counties.escape_bar_url(kaohsiung, "expert")).query)
    assert query == {"city": ["304"], "tags": ["3"], "status": ["active"], "sort": ["rating_desc"]}
    assert "tags" not in parse_qs(urlparse(counties.escape_bar_url(kaohsiung)).query)


@pytest.mark.parametrize("raw, expected", [
    ("3/5", "intermediate"),
    ("4.5 / 5", "expert"),
    ("★★★★★", "expert"),
    ("★★☆☆☆", "beginner"),
    ("★★★☆☆", "intermediate"),
    ("燒腦", "expert"),
    ("進階", "intermediate"),
    ("新手友善", "beginner"),
    ("進階新手", "intermediate"),
    ("", "unknown"),
    ("很好玩", "unknown"),
])
def test_map_difficulty(raw, expected):
    assert vocab.map_difficulty(raw) == expected


def test_shared_scooter_needs_same_operator_at_both_ends():
    assert shared_scooter.common_operators("taipei", "new-taipei") == ["WeMo", "GoShare", "iRent"]
    assert shared_scooter.common_operators("taipei", "taoyuan") == []  # 跨縣市不算
    assert shared_scooter.common_operators("taoyuan", "taoyuan") == ["GoShare"]
    assert shared_scooter.common_operators("hsinchu-city", "tainan") == []
    assert shared_scooter.common_operators(None, "taipei") == []
    assert set(shared_scooter.COVERAGE) <= {c.slug for c in counties.COUNTIES}
