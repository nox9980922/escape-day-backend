"""
資料表的定義。後端第一次連到資料庫時自動建齊，不用先手動跑任何 SQL。

★ 每一條都是 CREATE ... IF NOT EXISTS，重跑不會壞。要改既有欄位時，另外加一條
  ALTER TABLE ... ADD COLUMN IF NOT EXISTS，不要改上面那條 CREATE（已經建好的
  資料庫不會再跑 CREATE 的內容）。
★ 建表包在 advisory lock 裡：Render 上 gunicorn 有兩個 worker，兩個同時第一次
  連線會同時跑 DDL，Postgres 遇到同時 CREATE INDEX 會互相等待甚至報錯。鎖住之後
  第二個 worker 只是等第一個做完，再發現全部都已經存在。
★ 存什麼、不存什麼，是 Google Maps Platform 條款決定的：Places 的內容（名稱、
  評分、評論、座標）除了 place_id 都不能存，所以 studios 表只有 place_id 與我們
  自己判斷的縣市。rooms 表的名稱、地址來自工作室官網或使用者自己輸入，不是從
  Google 抄來的。
"""

from __future__ import annotations

# pg_advisory_xact_lock 的鍵。任意常數，只要這個資料庫裡沒有別的程式用同一個數字。
_LOCK_KEY = 72_210_420

_ready = False

DDL: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS users (
        id            BIGSERIAL PRIMARY KEY,
        email         TEXT NOT NULL UNIQUE,
        google_sub    TEXT UNIQUE,
        name          TEXT NOT NULL DEFAULT '',
        created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
        last_login_at TIMESTAMPTZ
    )
    """,
    # token 本身不存，只存 SHA-256：資料庫外洩時，拿到的雜湊不能拿來登入。
    """
    CREATE TABLE IF NOT EXISTS sessions (
        token_hash   TEXT PRIMARY KEY,
        user_id      BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
        last_used_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS sessions_user_idx ON sessions (user_id)",
    # Google 上找到的密室工作室。只有 place_id（Google 允許永久保存）與縣市。
    """
    CREATE TABLE IF NOT EXISTS studios (
        place_id   TEXT PRIMARY KEY,
        county     TEXT NOT NULL,
        first_seen DATE NOT NULL,
        last_seen  DATE NOT NULL,
        active     BOOLEAN NOT NULL DEFAULT TRUE
    )
    """,
    "CREATE INDEX IF NOT EXISTS studios_county_idx ON studios (county) WHERE active",
    # 每個縣市上次掃描工作室的時間，排程每次挑最舊的那幾個縣市來掃。
    """
    CREATE TABLE IF NOT EXISTS county_refresh (
        county       TEXT PRIMARY KEY,
        refreshed_at TIMESTAMPTZ NOT NULL
    )
    """,
    # 密室主題。來源是工作室官網（種子資料）或使用者自己輸入。
    """
    CREATE TABLE IF NOT EXISTS rooms (
        id             BIGSERIAL PRIMARY KEY,
        county         TEXT NOT NULL,
        studio_name    TEXT NOT NULL,
        name           TEXT NOT NULL,
        category       TEXT NOT NULL,
        tags           TEXT[] NOT NULL DEFAULT '{}',
        players_min    SMALLINT,
        players_max    SMALLINT,
        duration_min   SMALLINT,
        difficulty     TEXT NOT NULL DEFAULT 'unknown',
        difficulty_raw TEXT NOT NULL DEFAULT '',
        price_from     INTEGER,
        address        TEXT NOT NULL DEFAULT '',
        place_id       TEXT,
        official_url   TEXT NOT NULL DEFAULT '',
        escape_bar_url TEXT NOT NULL DEFAULT '',
        source_url     TEXT NOT NULL DEFAULT '',
        checked_on     DATE,
        notes          TEXT NOT NULL DEFAULT '',
        seed_key       TEXT UNIQUE,
        created_by     BIGINT REFERENCES users(id),
        updated_by     BIGINT REFERENCES users(id),
        created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
        deleted_at     TIMESTAMPTZ
    )
    """,
    "CREATE INDEX IF NOT EXISTS rooms_county_idx ON rooms (county) WHERE deleted_at IS NULL",
    # 行程。日期、縣市拉成欄位方便排序與篩選，其他（出發地、各場密室）放 JSON。
    """
    CREATE TABLE IF NOT EXISTS trips (
        id         BIGSERIAL PRIMARY KEY,
        owner_id   BIGINT NOT NULL REFERENCES users(id),
        title      TEXT NOT NULL DEFAULT '',
        trip_date  DATE NOT NULL,
        county     TEXT NOT NULL,
        data       JSONB NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS trips_date_idx ON trips (trip_date DESC)",
    # 每人每天呼叫 Google 幾次。超過上限回 429，見 maps_utils/client.py。
    """
    CREATE TABLE IF NOT EXISTS google_usage (
        user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        day     DATE NOT NULL,
        calls   INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, day)
    )
    """,
    # PTT 搜尋結果的快取（只有標題、日期、連結）。不是 Google 的內容，可以存。
    """
    CREATE TABLE IF NOT EXISTS ptt_cache (
        query      TEXT PRIMARY KEY,
        results    JSONB NOT NULL,
        fetched_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
)


def ensure_ready(conn) -> None:
    """這個行程第一次連線時建表，之後只看一個旗標。

    ★ 刻意不用行程內的鎖（threading.Lock）：鎖住的這段要跟遠端資料庫來回好幾趟，
      其中一趟卡住，這個 worker 裡每個「第一次連線」的請求都會排在它後面、沒有上限地等。
      兩條執行緒同時進來也沒關係：advisory lock 讓它們在資料庫那邊排隊，後到的拿到鎖時
      表已經建好，每一條 IF NOT EXISTS 都是空操作；同時最多幾條由連線的號誌決定。
    ★ 等鎖與每一條 DDL 都有上限，超過就是這一次請求失敗，旗標沒設，下一個請求再試。
    """
    global _ready
    if _ready:
        return
    with conn.cursor() as cur:
        cur.execute("SET LOCAL lock_timeout = '15s'")
        cur.execute("SET LOCAL statement_timeout = '30s'")
        cur.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_KEY,))
        for statement in DDL:
            cur.execute(statement)
    conn.commit()
    _ready = True
