"""
種子資料：seed/rooms.json（從各工作室官網整理的密室主題）→ rooms 表。

兩種匯入方式：
  本機：    python -m db.seed_rooms          （讀 .env 的 DATABASE_URL）
  Render：  POST /api/jobs/seed-rooms，帶 X-Job-Token（免費方案沒有 Shell 可用）

★ 每一筆都經過 plan_utils/room_input.clean_room：網站上手動輸入的和種子資料遵守
  同一套規則。種子資料另外規定一定要有來源網址（sourceUrl）與查詢日期（checkedOn），
  之後才查得回出處、知道資料多舊。
★ seedKey 是「縣市/工作室/主題」的英數代號（例如 taipei/xxx-studio/yyy-room），
  重新匯入時靠它對應同一筆。改了 seedKey 等於新增一筆。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from errors import BadRequest
from plan_utils import room_input, vocab

SEED_PATH = Path(__file__).resolve().parent.parent / "seed" / "rooms.json"
_SEED_KEY = re.compile(r"^[a-z0-9-]+/[a-z0-9-]+/[a-z0-9-]+$")


class SeedError(ValueError):
    pass


def load_seed(path: Path = SEED_PATH) -> list[dict]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("rooms") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        raise SeedError('rooms.json 的格式要是 {"rooms": [...]}。')
    rows: list[dict] = []
    seen: set[str] = set()
    for index, item in enumerate(items):
        where = f"rooms.json 第 {index + 1} 筆"
        if not isinstance(item, dict):
            raise SeedError(f"{where}不是物件。")
        key = item.get("seedKey")
        if not isinstance(key, str) or len(key) > 120 or not _SEED_KEY.match(key):
            raise SeedError(f"{where}的 seedKey 要像 taipei/studio-name/room-name（小寫英數與連字號）。")
        if key in seen:
            raise SeedError(f"{where}的 seedKey 重複了：{key}")
        seen.add(key)
        if not key.startswith(f"{item.get('county')}/"):
            raise SeedError(f"{where}（{key}）的 seedKey 要用縣市代號開頭。")
        data = dict(item)
        if not data.get("difficulty"):
            data["difficulty"] = vocab.map_difficulty(data.get("difficultyRaw") or "")
        try:
            fields = room_input.clean_room(data)
        except BadRequest as exc:
            raise SeedError(f"{where}（{key}）：{exc.message}") from None
        if not fields["source_url"]:
            raise SeedError(f"{where}（{key}）：種子資料一定要有 sourceUrl。")
        if not fields["checked_on"]:
            raise SeedError(f"{where}（{key}）：種子資料一定要有 checkedOn。")
        rows.append({**fields, "seed_key": key})
    return rows


def main() -> int:
    from dotenv import load_dotenv

    import settings
    from db.connection import Database
    from db.store import PgStore

    load_dotenv()
    config = settings.load()
    rows = load_seed()
    written = PgStore(Database(config.database_url, 1)).upsert_seed_rooms(rows)
    print(f"種子資料 {len(rows)} 筆，新增或更新了 {written} 筆（網站上改過、刪過的不覆蓋）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
