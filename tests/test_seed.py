"""種子資料的格式：每一筆都要過 room_input 的檢查，而且有來源網址與查詢日期。"""

import json

import pytest

from db import seed_rooms


def test_bundled_seed_file_is_valid():
    rows = seed_rooms.load_seed()
    for row in rows:
        assert row["source_url"].startswith("http")
        assert row["checked_on"]
        assert row["seed_key"].startswith(row["county"] + "/")
        if row["players_min"] and row["players_max"]:
            assert row["players_min"] <= row["players_max"]


GOOD = {
    "seedKey": "tainan/example-studio/example-room",
    "county": "tainan",
    "studioName": "範例工作室",
    "name": "範例主題",
    "difficultyRaw": "★★★★☆",
    "sourceUrl": "https://example.com/rooms",
    "checkedOn": "2026-12-08",
}


def _write(tmp_path, rooms):
    path = tmp_path / "rooms.json"
    path.write_text(json.dumps({"rooms": rooms}, ensure_ascii=False), encoding="utf-8")
    return path


def test_difficulty_is_derived_from_raw(tmp_path):
    [row] = seed_rooms.load_seed(_write(tmp_path, [GOOD]))
    assert row["difficulty"] == "expert" and row["seed_key"] == GOOD["seedKey"]


@pytest.mark.parametrize("change, message", [
    ({"sourceUrl": ""}, "sourceUrl"),
    ({"checkedOn": None}, "checkedOn"),
    ({"seedKey": "Tainan/Bad Key"}, "seedKey"),
    ({"seedKey": "taipei/example-studio/example-room"}, "縣市代號"),
    ({"playersMin": 6, "playersMax": 2}, "最少人數"),
])
def test_bad_rows_are_rejected(tmp_path, change, message):
    with pytest.raises(seed_rooms.SeedError, match=message):
        seed_rooms.load_seed(_write(tmp_path, [{**GOOD, **change}]))


def test_duplicate_keys_are_rejected(tmp_path):
    with pytest.raises(seed_rooms.SeedError, match="重複"):
        seed_rooms.load_seed(_write(tmp_path, [GOOD, GOOD]))
