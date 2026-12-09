# 中文

## escape-day-backend — 後端 API

「密室一日遊」的後端：Google 登入與白名單、大家共用的密室資料、每個人自己的行程，以及即時向 Google（地點、評論、路線、美食、住宿）與 PTT 查資料、把一天的行程排出來。前端在 escape-day-web，整套上線步驟在 meta repo（escape-day）的 README。

- [專案報告](#專案報告)：這個後端做什麼、為什麼這樣設計
- [架設 SOP](#架設-sop--setup-guide)：本機開發、測試、部署到 Render、更新套件

報告與 SOP 刻意分開：想知道「為什麼」看報告，只想把它跑起來看 SOP。

## 專案報告

### 這是什麼

一個 Flask API，部署在 Render（新加坡），資料庫是 Neon Postgres（新加坡）。前端是純靜態網站，所有資料都經過這裡。主要工作有五件：

1. **登入**：驗證 Google 給前端的 ID token，名單上的人才發 session。
2. **密室資料**：所有登入的人共用一份密室主題（類型、人數、時數、難度、價格），誰都可以補、可以改。一開始的資料來自 `seed/rooms.json`（從各工作室官網整理）。
3. **工作室清單**：每週向 Google 掃一次各縣市的密室工作室，只存 place_id。
4. **評論**：Google 評論挑三則不劇透的，加上 PTT 密室板的心得標題。
5. **規劃**：依你排的密室與預約時間，算每段路七種交通方式（機車、共享機車、高鐵、捷運、火車、公車、開車，加上步行）各要多久、哪個最快、來不來得及，再推薦沿路美食與住宿。

### 系統架構

```
escape-day/                 ← meta repo（不部署）
├── escape-day-backend/     ← 這個 repo：Flask API → Render（新加坡）
└── escape-day-web/         ← 純靜態前端 → Cloudflare Workers
```

```
瀏覽器 ──▶ Cloudflare（escape-day-web 的靜態檔）
   │
   └─▶ Render（這個後端）──▶ Neon Postgres（新加坡）
           ▲   │
           │   ├──▶ Google Places API (New)、Routes API
           │   └──▶ PTT 密室板的搜尋頁
           │
       cron-job.org（每 10 分鐘保活、每小時更新工作室清單）
```

請求的順序：`server.py` 組好 app → 路由（`routes/`）檢查登入（`auth_utils/decorators.py`）→ 讀寫資料庫（`db/store.py`）或呼叫外部服務（`maps_utils/`、`source_utils/`）→ 規劃邏輯（`plan_utils/`）→ `serializers.py` 轉成 JSON。

### 誰能用：Google 登入加白名單

這個網站每次查詢都花 Google Maps 的錢，所以不開放註冊，只有 `ALLOWED_EMAILS` 上的人能用。

- 前端用 Google Identity Services 拿到 ID token，送到 `POST /auth/login`。後端用 google-auth 驗簽章、`aud` 必須是我們的 Client ID、`email_verified` 必須是真的，再查白名單。
- 通過後，後端自己發一個 session token：256 位元亂數，後面接一段 HMAC 標記，標記的金鑰由 `DATABASE_URL` 衍生。前端之後每個請求都把它帶在 `Authorization: Bearer` 標頭。資料庫只存 token 的 SHA-256，資料庫外洩也拿不到能登入的 token。
- 標記對不上的 token（亂猜的、改過的）直接回 401，不查資料庫。Neon 免費方案的運算時數有限，每叫醒一次至少要跑 5 分鐘才會再睡；所以不能讓沒登入的人隨便送個 token 就把資料庫叫醒。
- ★ `DATABASE_URL` 換了之後（例如重設 Neon 密碼、改用另一個連線網址），所有人都要重新登入一次，因為舊 token 的標記是用舊網址算的。
- 閒置 `SESSION_IDLE_DAYS` 天（預設 90）失效。每個請求都再查一次白名單：從名單拿掉的人，下一個請求就不能用，不用等 session 過期。
- 人用 Google 帳號的 `sub`（永久編號）認，不用 email：Google 帳號的 email 可以改。

### Google 的資料只能當下顯示

Google Maps Platform 的條款規定：Places 回來的內容（店名、地址、評分、評論、座標）除了 place_id 都不能存。這決定了資料庫長什麼樣子：

| 資料 | 存不存 | 存在哪 |
|---|---|---|
| 工作室 | 只存 place_id 與我們判斷的縣市 | `studios` |
| 密室主題的名稱、地址 | 存，但來源是工作室官網或使用者自己輸入，不是 Google | `rooms` |
| 行程 | 只存使用者自己打的字、密室編號、place_id | `trips` |
| Google 評論、評分、營業時間 | 不存，每次即時查 | — |
| 規劃結果 | 不存，每次按「規劃」都重新算 | — |
| PTT 心得 | 只存標題、日期、連結的快取（6 小時） | `ptt_cache` |

其他的表：`users`、`sessions`（登入）、`google_usage`（每人每天的 Google 呼叫次數）、`county_refresh`（各縣市上次掃描的時間）。

### 每次請求各自開連線，機房必須跟資料庫同區

- **不用連線池**。Render 免費方案閒置時會凍結容器，連線池負責建立連線的背景執行緒不保證會跟著醒來：池子以為自己有連線，實際上一條都拿不到，而且不留錯誤紀錄。朋友的 boo-king-king 在同一種託管方式上遇過，所以直接沿用他的結論：每次自己開、自己關，沒有跨請求的共用狀態，就不會「壞掉之後一直壞著」。
- **號誌不能省**。拿掉連線池，也拿掉了它順便提供的「同時最多幾條」上限。Render 免費方案只有 0.1 CPU，尖峰時沒有上限會讓整個服務一起卡住。同時最多 `DB_MAX_CONCURRENT` 條（預設 5），等不到名額最多等 20 秒，然後明確回 503，不排無限長的隊。
- **同一區**。每次請求都要跟資料庫握手一次，跨區時光是握手就要一秒以上，所以 Render 與 Neon 都選新加坡。

### 一次規劃：兩個階段，先預約額度

`plan_utils/itinerary.py` 把一天排出來，分兩個階段呼叫 Google，同一階段的請求同時發出：

1. **路線**：每段路查開車、機車、步行，加上四次大眾運輸：不限車種（含混搭，並要求替代路線）、只搭捷運輕軌、只搭公車、只搭火車（含高鐵）。只限一種車種的那幾次，是為了「每一類都有答案」：不限車種時 Google 只回它覺得最好的幾條，捷運最快時你就看不到公車要多久。
2. **美食與住宿**：要用到第一階段的路線與各站座標。

★ **先預約、再呼叫**（`maps_utils/quota.py`）。一次規劃要發幾十個請求，先一次預約整批的額度，不夠就整批不做。邊呼叫邊扣的話，額度在半路用完，會得到一份缺東缺西的行程，還白花了前面的錢。第二階段額度不夠時跳過並提醒，不讓整份行程失敗：交通才是主角。
★ 每人每天的上限（`DAILY_GOOGLE_CALLS_PER_USER`，預設 400）是第二道防線。第一道是 Google Cloud 上的每日配額與預算警示（meta repo README 的 Part D）。
★ 大眾運輸要帶出發時間才會照時刻表排，Google 只查得到 7 天前到 100 天後的班次。超出範圍的不查，結果上會說明。

### 「最快」與「來不來得及」

`plan_utils/legs.py`：

- **最快＝最早到**。大眾運輸要等班次，坐車時間短但要等很久的班次並不比較快。所以拿「從你可以出發的那一刻起，幾點能到」來比，各種方式才放在同一把尺上。一樣早到的，轉乘少的贏，再來是路上時間短的。
- **可以出發的時間**＝上一場的開始時間加上時數（第一段是你填的出發時間）。
- **餘裕**＝必須到達的時間（下一場開始時間減掉「提早幾分鐘到」，預設 15）減掉抵達時間，無條件捨去到分鐘。正的寫「可晚 N 分出發」或「提早 N 分到」，負的寫「差 N 分」。
- 交通時間一律無條件進位、餘裕一律無條件捨去：寧可估得保守一點，不要讓人趕不上。

### 七種交通方式怎麼分類

| 分類 | 方式 | 怎麼算 | 額外加的時間 |
|---|---|---|---|
| 自己騎、開 | 機車 | Routes API，TWO_WHEELER | ＋3 分：停車、戴安全帽 |
| 自己騎、開 | 開車 | Routes API，DRIVE，依出發時間估車流 | ＋8 分：找停車位 |
| 共享運具 | 共享機車 | 用機車的路線 | ＋8 分：找車解鎖 5 分＋還車拍照 3 分 |
| 大眾運輸 | 捷運（含輕軌）、公車、火車、高鐵 | Routes API，TRANSIT，依每一段車的車種分類 | 不加：Google 的時間已經含走路與等車 |
| 補充 | 步行 | Routes API，WALK | 超過 25 分鐘就不列 |

- **大眾運輸的分類**（`plan_utils/transit.py`）：先看車種，SUBWAY、METRO_RAIL、TRAM、MONORAIL 算捷運；BUS、INTERCITY_BUS、TROLLEYBUS、SHARE_TAXI 算公車；HEAVY_RAIL、COMMUTER_TRAIN、RAIL 算火車；HIGH_SPEED_TRAIN 算高鐵。鐵道類再用名稱校正（例如桃園機場捷運可能被標成 RAIL），名稱裡有「高鐵」算高鐵、「捷運」「輕軌」算捷運。公車不套名稱規則：「捷運接駁公車」仍然是公車。一條路線常常混搭（高鐵＋接駁公車），整條歸到搭最久的那一種，並標「含轉乘」。
- **共享機車**（`plan_utils/shared_scooter.py`）：路段兩端的縣市都要有同一家（WeMo、GoShare、iRent）才列，因為在哪一家借就只能在那一家的範圍還。這張表是 2026-12-08 用公開報導與業者公告整理的，只到縣市與行政區，前端在這個選項旁邊一律提醒「以 App 為準」。查不到近期資料的組合一律不列：列了但其實沒有，會讓人在路邊找不到車；沒列但其實有，最多少一個選項，機車的時間也能參考。

### 評論：三則、不劇透、一個字都不改

`plan_utils/spoilers.py`：Google 每個地點最多給 5 則評論，從中挑 3 則。

1. 先把否定說法拿掉：「本篇無雷」「不劇透」本身不是雷，不拿掉的話，最守規矩的評論反而會被當成劇透。
2. 剩下的文字碰到劇透字詞（密碼是、答案、結局、最後一關、暗門、兇手……）就標「可能有雷」。寧可多標：標錯只是多點一下才看得到，漏標會直接毀掉一場遊戲。
3. 挑三則：沒標雷的優先；其次是提到這個主題名稱的（評論是整間工作室的，一間常有好幾個主題）；再其次字數多的。不足三則才用標雷的補，前端會把它們模糊起來，點了才顯示。
4. 評論的字一個都不改，附上作者與出處。這是 Google 的規定，也是對寫評論的人的尊重。

★ 「雷」在台灣網路用語也指「很爛」（踩雷、很雷），所以單獨的「雷」不算，只算「有雷、微雷、大雷、劇透、暴雷、爆雷」這些明確指劇情的說法。

### PTT 與逃脫吧：只給連結

- **PTT**（`source_utils/ptt.py`）：PTT 的 robots.txt 允許「搜尋」用途（列連結與短摘錄），但不讓 AI 代理讀取，也不准拿去訓練。所以後端以自己的身分查 True-Escape 板的搜尋頁，**只取列表上本來就公開的標題、日期、推文數、雷度標記與連結**，不讀內文、不做摘要。結果快取 6 小時，同一個主題不重複打擾 PTT。
- **逃脫吧**：服務條款禁止爬蟲與自動存取，也禁止用 AI 摘要或改寫後發布。所以這裡完全不碰逃脫吧，只產生它自己的篩選連結（`plan_utils/counties.py` 的 `escape_bar_url`），讓你點過去看。
- **Dcard**：只放搜尋連結（由前端產生）。

### 工作室清單：每小時做一點

`jobs.py`：cron-job.org 每小時打一次 `POST /api/jobs/refresh-studios`。每次只處理「超過 7 天沒掃」的縣市，做 20 秒就停，下一個小時接著做。

- 為什麼不一次掃完：cron-job.org 的請求逾時是 30 秒，Render 上 gunicorn 是 60 秒。Google 一個關鍵字最多回 60 筆，六都要分行政區搜，一次全台掃描是 106 個關鍵字。
- 第一次上線後，22 個縣市大約半天掃完；之後每個縣市大約每週更新一次，大部分整點的呼叫什麼都不用做。
- 一次沒掃到的不算歇業：Google 的搜尋結果每次略有不同，連續三週都沒出現才標成不再營業。
- 一間工作室屬於哪個縣市，看 Google 地址裡的縣市名（搜尋範圍框會跟鄰近縣市重疊）。地址的「臺」一律換成「台」再比對。

### 密室資料：大家共用，種子資料要有出處

- 所有登入的人共用一份 `rooms`，誰都可以新增、修改、刪除。刪除是軟刪除（`deleted_at`），誤刪可以從資料庫救回來。
- 網站上的表單與種子資料匯入共用同一套檢查（`plan_utils/room_input.py`），規則只有一份。
- **難度**用新手、中手、高手。工作室官網的寫法五花八門（星星、「燒腦」、「3/5」），`plan_utils/vocab.py` 的 `map_difficulty()` 換成這三級；判斷不了的一律「未標示」，寧可不分類也不要分錯。
- **種子資料**（`seed/rooms.json`）是從各工作室官網整理的：只記事實（類型、人數、時數、難度、價格、地址），不抄故事簡介；官網的 robots.txt 禁止 AI 代理的、只有 FB 或 IG 粉專的工作室不收。每一筆都要有 `sourceUrl`（從哪一頁整理的）與 `checkedOn`（哪天查的）。涵蓋範圍見 `seed/COVERAGE.md`。
- 重新匯入時用 `seedKey` 對應同一筆。網站上有人改過的（`updated_by` 不是空的）不覆蓋，刪掉的不會被加回來：人工修正比官網整理的新。

`seed/rooms.json` 每一筆的欄位：

| 欄位 | 必填 | 說明 |
|---|---|---|
| `seedKey` | ✅ | 「縣市/工作室/主題」，小寫英數與連字號，例如 `taipei/example-studio/example-room` |
| `county` | ✅ | 縣市代號（`taipei`、`new-taipei`、`tainan`…，見 `plan_utils/counties.py`） |
| `studioName` | ✅ | 工作室名稱，最多 60 字 |
| `name` | ✅ | 主題名稱，最多 80 字 |
| `category` | ⬜ | 密室逃脫（預設）、實境解謎、沉浸式劇場、角色扮演、其他 |
| `tags` | ⬜ | 最多 6 個：恐怖、劇情、機關、解謎、推理、陣營、角色扮演、沉浸、動作、歡樂、親子、互動演員、戶外 |
| `playersMin`、`playersMax` | ⬜ | 1 到 30 |
| `durationMin` | ⬜ | 20 到 300 分鐘 |
| `difficultyRaw` | ⬜ | 工作室自己的寫法，例如 `★★★★☆`、`燒腦`、`3/5` |
| `difficulty` | ⬜ | `beginner`、`intermediate`、`expert`、`unknown`；沒填就從 `difficultyRaw` 換算 |
| `priceFrom` | ⬜ | 最低價格（元） |
| `address` | ⬜ | 地址，最多 120 字 |
| `placeId` | ⬜ | Google 的 place_id（唯一能存的 Google 資料；可以之後在網站上連） |
| `officialUrl` | ⬜ | 官網 |
| `escapeBarUrl` | ⬜ | 逃脫吧的遊戲頁，格式 `https://escape.bar/game/<編號>` |
| `sourceUrl` | ✅ | 資料是從哪一頁整理的 |
| `checkedOn` | ✅ | 查詢日期，`YYYY-MM-DD` |
| `notes` | ⬜ | 備註，最多 500 字（不寫劇情） |

### 啟動時自動建表

`db/schema.py`：後端第一次連到資料庫時自動建齊所有表，不用先手動跑 SQL。

- 每一條都是 `CREATE ... IF NOT EXISTS`，重跑不會壞。要改既有欄位時另外加一條 `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`，不要改上面那條 CREATE：已經建好的資料庫不會再跑 CREATE 的內容。
- 建表包在 advisory lock 裡：Render 上 gunicorn 有兩個 worker，兩個同時第一次連線會同時跑建表，Postgres 遇到同時 `CREATE INDEX` 會互相等待甚至報錯。鎖住之後，第二個 worker 只是等第一個做完。
- 等鎖最多 15 秒、每一條建表指令最多 30 秒（`lock_timeout`、`statement_timeout`）。卡住時只有那個請求失敗，下一個請求會再試，worker 不會一直卡著。刻意沒有再加一層行程內的鎖（threading.Lock）：那會讓同一個 worker 的其他請求，排隊等一個可能很慢的資料庫。

### 設定錯了就起不來

`settings.py`：所有設定都從環境變數讀，啟動時驗證一次。讀到不合法的值就讓服務起不來，訊息寫出是哪一個變數、該怎麼改。安靜地套預設值，會把「設錯了」變成「某些時候才壞」：例如 `ALLOWED_ORIGINS` 拼錯，前端只會看到 Failed to fetch，看不出問題在後端。

- 值有引號就拒絕啟動：Render 不會幫你拿掉引號。
- `GOOGLE_MAPS_SERVER_KEY` 與 `JOB_TOKEN` 刻意不是必填：沒設時，用得到它們的端點回 503 並說明缺什麼，其他功能照常。第一次架站可以先把登入與資料庫接通，再處理 Google 的帳單。

### CORS、錯誤與頻率限制

- **CORS** 只開給 `ALLOWED_ORIGINS`，不帶 cookie（登入用 `Authorization` 標頭，所以也不需要防 CSRF 的 token）。
- **錯誤**一律回 JSON `{"error": "給人看的說明", "code": "..."}`，前端只處理一種格式。沒預期到的例外只回「伺服器出了問題」，細節寫進 log，不回給瀏覽器。
- **Google 的錯誤**翻成看得懂的話：403 多半是金鑰的 API 限制沒勾、或專案沒開帳單，那是架站的人要修的，回 503 並說明去哪裡改。
- **金鑰**放在 `X-Goog-Api-Key` 標頭、不放網址：網址會出現在各種 log 裡。每個呼叫都帶欄位遮罩（FieldMask），只要它真的用得到的欄位：計費等級由你要的欄位決定。
- **登入的頻率限制**（`ip_limit.py`）：每個 IP 每分鐘最多 `LOGIN_RATE_PER_MINUTE` 次。計數放在記憶體，兩個 worker 各算各的，實際上限是設定值的兩倍；要擋的是腳本狂打，不是精準計費，換來不用另外架 Redis。來源 IP 取 `X-Forwarded-For` 的最後一個：那是 Render 的代理親眼看到的來源，第一個是客戶端可以亂填的。

### 套件鎖版本與雜湊

`requirements.in` 只寫直接用到的套件；`requirements.txt` 是用 uv 產生的鎖檔，每個套件（包括間接依賴）都鎖版本並附雜湊。Render 部署時 `pip install -r requirements.txt` 會檢查雜湊，被竄改過的套件裝不進來。開發用的套件（pytest、pyflakes）在 `requirements-dev.in` / `requirements-dev.txt`，用 `-c requirements.txt` 跟正式套件對齊版本。

★ 鎖檔裡的套件都確認過有 Linux（x86_64）＋ CPython 3.15 的 wheel，Render 部署時不需要編譯（2026-12-08 查 PyPI）。改套件之後的檢查方式見 Part D。

### 測試

`python -m pytest`：

- 路由、登入、白名單、輸入檢查、規劃邏輯（分類、最快、來不來得及、美食、住宿、額度）、劇透過濾、PTT 解析、Google 回應解析、設定驗證、種子資料格式。
- 不連真的服務：`tests/fakes.py` 有假的資料庫、假的 Google、假的 PTT、假的登入驗證，`server.create_app()` 的參數全部可以換掉，路由的程式碼一行都不用改。PTT 與 Google 的回應是照真實結構自己寫的假資料。
- `tests/test_pg_store.py` 要真的 Postgres，沒設 `TEST_DATABASE_URL` 就略過（Part A 第 5 步）。

### 檔案結構

| 路徑 | 負責 |
|---|---|
| `app.py` | 進入點（`gunicorn app:app`；本機 `python app.py`） |
| `server.py` | 組裝 app：設定、資料庫、外部服務、路由、錯誤處理 |
| `services.py` | 外部服務的容器（測試換成假的） |
| `settings.py` | 讀環境變數、驗證 |
| `errors.py` | 回給前端的錯誤種類 |
| `serializers.py` | 資料庫的列轉成 JSON |
| `ip_limit.py` | 登入的頻率限制 |
| `jobs.py` | 每小時的工作室掃描 |
| `routes/system.py` | `/api/health`、`/api/ready`、排程端點 |
| `routes/auth.py` | 登入、登出、我是誰 |
| `routes/catalog.py` | 用詞表、縣市、工作室、找地點、評論、PTT |
| `routes/rooms.py` | 密室資料的新增、查詢、修改、刪除 |
| `routes/trips.py` | 行程的新增、查詢、修改、刪除與規劃 |
| `routes/common.py` | 路由共用的小工具 |
| `auth_utils/` | 驗證 Google ID token、session、白名單、`@login_required` |
| `db/connection.py` | 每次開關連線＋同時連線數上限 |
| `db/schema.py` | 建表 |
| `db/store.py` | 路由用的資料庫介面 |
| `db/users.py`、`rooms.py`、`studios.py`、`trips.py`、`usage.py` | 各資料表的 SQL |
| `db/seed_rooms.py` | 匯入種子資料 |
| `maps_utils/client.py` | 呼叫 Google 的唯一出口 |
| `maps_utils/places.py`、`routes.py` | Places API (New)、Routes API |
| `maps_utils/quota.py` | 每人每日額度 |
| `plan_utils/itinerary.py` | 排一天的行程（兩階段） |
| `plan_utils/legs.py` | 一段路：最快、餘裕 |
| `plan_utils/transit.py`、`modes.py`、`shared_scooter.py` | 交通方式的分類、額外時間、共享機車 |
| `plan_utils/food.py`、`stay.py` | 沿路美食、住宿 |
| `plan_utils/spoilers.py` | 評論的劇透檢查與挑選 |
| `plan_utils/hours.py` | 營業時間、公休日 |
| `plan_utils/counties.py` | 22 縣市、逃脫吧代碼、搜尋範圍 |
| `plan_utils/vocab.py` | 類別、類型標籤、難度 |
| `plan_utils/room_input.py`、`trip_input.py` | 輸入檢查 |
| `plan_utils/clock.py`、`geo.py` | 時間、座標的小工具 |
| `source_utils/ptt.py` | PTT 標題搜尋 |
| `seed/rooms.json`、`seed/COVERAGE.md` | 種子資料與涵蓋率 |
| `tests/` | pytest（`fakes.py` 是假的外部服務） |

### 已知限制

- ★ 大眾運輸只查得到 Google 時刻表範圍內的日期（7 天前到 100 天後），超出範圍的不查，結果上會說明。
- ★ 「繞路幾分」一律用開車路線估：Google 的沿路搜尋不接受大眾運輸的路線。
- ★ 共享機車的服務範圍是手動整理的表（2026-12-08），只到行政區，會變。建議每半年對一次各家 App。
- ★ Google 每個地點最多給 5 則評論，而且是整間工作室的，不一定提到你要的那個主題。
- ★ 公休日只看 Google 上的每週營業時間，國定假日、臨時公休不在內。
- ★ PTT 從 Render 連不連得到，要部署之後才知道。連不到時，評論區只剩 PTT 的搜尋連結。
- ★ 逃脫吧「重度解謎」的篩選代碼（`tags=3`）是照順序推測的，「中度玩家」（`tags=2`）已確認（見 meta repo README 的 Part K）。
- ★ 規劃結果不存（Google 的條款），重新打開行程要重新規劃，也會再花一次額度。
- ★ 登入的頻率限制放在記憶體，服務重啟就歸零，兩個 worker 各算各的。
- ★ 種子資料只收有官網、而且官網沒有禁止 AI 代理的工作室；沒收到的要在網站上自己補（見 `seed/COVERAGE.md`）。

---

# 架設 SOP / Setup Guide

★ 這裡只講這個後端自己。Neon、Google、Render、Cloudflare、cron-job.org 怎麼接在一起，看 meta repo（escape-day）README 的上線 SOP。

## Part A. 本機開發

### 1. 需要的工具

- Python 3.15（版本寫在 `.python-version`）
- Git
- 一個 Neon 資料庫。建議在 Neon 專案裡另開一個 branch（Branches → Create branch，例如 `dev`）給本機用，不要動到正式資料。

### 2. 建虛擬環境、裝套件

```powershell
cd escape-day-backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -r requirements-dev.txt
```

★ Windows：repo 放在很深的資料夾時（完整路徑很長），`.venv` 裡的原生模組（psycopg、cryptography 的 `.pyd` 檔）可能載入失敗，錯誤是 `ImportError` 或 `DLL load failed`。解法是把 repo 放在短的路徑（例如 `C:\code\escape-day`），或把虛擬環境建在短路徑：

```powershell
python -m venv C:\venvs\escape-day
C:\venvs\escape-day\Scripts\python -m pip install -r requirements.txt -r requirements-dev.txt
```

之後的指令把 `.venv\Scripts\python` 換成 `C:\venvs\escape-day\Scripts\python`。

### 3. 設定 `.env`

```powershell
Copy-Item .env.example .env
```

打開 `.env` 填：

| 變數 | 本機填什麼 |
|---|---|
| `ALLOWED_ORIGINS` | `http://localhost:5173` |
| `ALLOWED_EMAILS` | 你自己的 Google 帳號 |
| `DATABASE_URL` | Neon `dev` branch 的直連字串（Connection pooling 關掉） |
| `GOOGLE_CLIENT_ID` | **本機測試用**的 OAuth Client ID（meta repo README 的 Part C） |
| `GOOGLE_MAPS_SERVER_KEY` | 地圖伺服器金鑰（可以先空著：用到 Google 的地方會回 503） |
| `JOB_TOKEN` | 隨便一串，本機排程測試用 |

★ `.env` 已經列在 `.gitignore`，不會被 commit。不要把它傳給別人。

### 4. 啟動

```powershell
.venv\Scripts\python app.py
```

後端在 `http://127.0.0.1:5001`。確認一下：

```powershell
curl.exe http://127.0.0.1:5001/api/health
```

預期：`{"ok":true}`

前端怎麼接到這個後端、怎麼用本機的 Google 登入，見 escape-day-web README 的 Part A。

### 5. 跑測試

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m pyflakes app.py server.py services.py serializers.py settings.py errors.py ip_limit.py jobs.py auth_utils db maps_utils plan_utils routes source_utils tests
```

預期：pytest 全部 passed，3 個 skipped（要真的資料庫的測試）；pyflakes 沒有任何輸出。
★ pyflakes 要列出資料夾，不要用 `pyflakes .`：那會連 `.venv` 裡的套件一起掃。

要跑連真的 Postgres 的測試，準備一個**專門給測試的空資料庫**（例如 Neon 再開一個 `test` branch）：

```powershell
$env:TEST_DATABASE_URL = "<測試用 branch 的連線字串>"
.venv\Scripts\python -m pytest tests/test_pg_store.py
```

★ 這組測試會清空所有資料表，絕對不要指向正式資料庫或 `dev` branch。

### 6. 匯入種子資料

```powershell
.venv\Scripts\python -m db.seed_rooms
```

預期：`種子資料 N 筆，新增或更新了 N 筆（網站上改過、刪過的不覆蓋）。`

部署在 Render 上的版本用 `POST /api/jobs/seed-rooms`（免費方案沒有 Shell），見 meta repo README 的 Part J。

## Part B. 部署到 Render

完整步驟（含 Neon、Google 的設定）在 meta repo README 的 Part E。這裡是 Web Service 的設定：

| 欄位 | 值 |
|---|---|
| Language | Python 3 |
| Branch | `main` |
| Region | Singapore（跟 Neon 同一區） |
| Root Directory | 空白 |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `gunicorn app:app --workers 2 --threads 4 --timeout 60` |
| Instance Type | Free |
| Health Check Path | `/api/health`（可選） |

★ Start Command 的數字：兩個 worker 各四條執行緒，同時最多處理 8 個請求；規劃一次要等 Google 好幾秒，執行緒讓一個慢請求不會卡住其他人。`--timeout 60` 要比 cron-job.org 的 30 秒長，排程每次只做 20 秒（`jobs.py`），不會被砍。
★ Python 版本由 `.python-version` 決定，Render 會讀這個檔。
★ push 到 `main` 就會自動重新部署。

部署後確認：

1. log 的最後有 gunicorn 的 `Listening at` 與 `Booting worker`，沒有 `ConfigError`。有的話，訊息會寫是哪一個環境變數、該怎麼改。
2. `curl.exe <後端網址>/api/health`，預期 `{"ok":true}`。
3. `curl.exe -H "X-Job-Token: <JOB_TOKEN>" <後端網址>/api/ready`，預期 `{"ok":true,"database":"ok","mapsConfigured":true}`。

## Part C. 環境變數總覽

| 變數 | 必填 | 說明 |
|---|---|---|
| `DATABASE_URL` | ✅ | Neon 的直連字串，主機名稱裡沒有 `-pooler`。換掉之後所有人都要重新登入一次（登入 token 的標記金鑰由它衍生） |
| `GOOGLE_CLIENT_ID` | ✅ | OAuth Client ID（Render 上填正式用的，本機填本機測試用的） |
| `ALLOWED_ORIGINS` | ✅ | 前端網址，逗號分隔；含 `https://`（本機是 `http://`）、不帶路徑、結尾沒有斜線 |
| `ALLOWED_EMAILS` | ✅ | 可以登入的 Google 帳號，逗號分隔，不分大小寫 |
| `GOOGLE_MAPS_SERVER_KEY` | ⬜ | 地圖伺服器金鑰（只開 Places API (New)、Routes API）。沒填時：地點、評論、交通、工作室掃描回 503 |
| `JOB_TOKEN` | ⬜ | 排程與部署檢查用的密碼，產生方式：`python -c "import secrets; print(secrets.token_urlsafe(32))"`。沒填時：`/api/ready` 與排程端點回 503 |
| `SESSION_IDLE_DAYS` | ⬜ | 登入閒置幾天後失效，1 到 365，預設 90 |
| `DAILY_GOOGLE_CALLS_PER_USER` | ⬜ | 每人每天最多呼叫 Google 幾次，10 到 100000，預設 400 |
| `DB_MAX_CONCURRENT` | ⬜ | 同時最多幾條資料庫連線，1 到 50，預設 5 |
| `PTT_CACHE_SECONDS` | ⬜ | PTT 搜尋結果的快取秒數，60 到 604800，預設 21600 |
| `HTTP_TIMEOUT_SECONDS` | ⬜ | 呼叫 Google、PTT 的逾時秒數，2 到 30，預設 10 |
| `LOGIN_RATE_PER_MINUTE` | ⬜ | 每個 IP 每分鐘最多登入幾次，1 到 1000，預設 10 |

★ 值不要加引號；超出範圍或格式不對，服務會拒絕啟動並說明。

## Part D. 更新套件（重新產生鎖檔）

1. 改 `requirements.in`（正式用）或 `requirements-dev.in`（開發用）。
2. 用 uv 重新產生鎖檔：

   ```powershell
   .venv\Scripts\python -m pip install uv
   .venv\Scripts\python -m uv pip compile requirements.in --universal --generate-hashes --python-version 3.15 -o requirements.txt
   .venv\Scripts\python -m uv pip compile requirements-dev.in --universal --generate-hashes --python-version 3.15 -o requirements-dev.txt
   .venv\Scripts\python -m pip install -r requirements.txt -r requirements-dev.txt
   ```

3. 確認每個套件在 Render（Linux x86_64、CPython 3.15）都有現成的 wheel，不需要編譯：

   ```powershell
   .venv\Scripts\python -m pip download -r requirements.txt --only-binary=:all: --platform manylinux_2_28_x86_64 --platform manylinux2014_x86_64 --implementation cp --python-version 3.15 -d $env:TEMP\escape-day-wheels
   ```

   預期：最後是 `Successfully downloaded ...`。出現 `No matching distribution` 的套件，表示那個版本在 Render 上要編譯（或根本裝不起來），換一個版本。檢查完可以刪掉 `$env:TEMP\escape-day-wheels`。
4. 跑 Part A 第 5 步的測試，commit 兩個 `.in` 與兩個 `.txt`。

★ 兩個 `--platform` 都要寫：只寫 `manylinux_2_28` 時，pip 不會把只標 `manylinux2014` 的 wheel 算進來。

---

# English

## escape-day-backend — Backend API

The backend of "Escape Room Day Trip" (密室一日遊): Google sign-in with an allowlist, a shared set of escape-room data, each person's own trips, and live lookups against Google (places, reviews, routes, food, lodging) and PTT to plan a full day. The frontend is escape-day-web; the full go-live procedure is in the README of the meta repo (escape-day).

- [Project Report](#project-report): what this backend does and why it is built this way
- [Setup Guide](#setup-guide): local development, tests, deploying to Render, updating packages

The report and the guide are deliberately separate: read the report for the "why", the guide to get it running.

## Project Report

### What This Is

A Flask API deployed on Render (Singapore) with Neon Postgres (Singapore). The frontend is a static site; all data goes through here. It has five jobs:

1. **Sign-in**: verify the Google ID token the frontend obtained, and issue a session only to people on the allowlist.
2. **Room data**: one shared set of escape-room themes (category, players, duration, difficulty, price) that any signed-in person can add to or edit. It starts from `seed/rooms.json`, compiled from the studios' own websites.
3. **Studio lists**: scan Google once a week for each county's escape-room studios, storing only place IDs.
4. **Reviews**: three spoiler-free Google reviews, plus post titles from PTT's escape-room board.
5. **Planning**: for the rooms and booking times you enter, work out for every leg how long each of seven modes takes (scooter, shared scooter, high-speed rail, MRT, train, bus, car — plus walking), which is fastest, and whether you will make it, then suggest food along the way and somewhere to stay.

### Architecture

```
escape-day/                 ← meta repo (not deployed)
├── escape-day-backend/     ← this repo: Flask API → Render (Singapore)
└── escape-day-web/         ← static frontend → Cloudflare Workers
```

```
Browser ──▶ Cloudflare (static files of escape-day-web)
   │
   └─▶ Render (this backend) ──▶ Neon Postgres (Singapore)
           ▲   │
           │   ├──▶ Google Places API (New), Routes API
           │   └──▶ PTT escape-room board search page
           │
       cron-job.org (keep-alive every 10 minutes, studio refresh every hour)
```

Request path: `server.py` assembles the app → a route in `routes/` checks sign-in (`auth_utils/decorators.py`) → reads or writes the database (`db/store.py`) or calls an outside service (`maps_utils/`, `source_utils/`) → planning logic (`plan_utils/`) → `serializers.py` turns rows into JSON.

### Who Can Use It: Google Sign-In Plus an Allowlist

Every lookup costs Google Maps money, so there is no open registration: only people in `ALLOWED_EMAILS` can use the site.

- The frontend gets an ID token from Google Identity Services and sends it to `POST /auth/login`. The backend verifies it with google-auth — signature, `aud` must be our Client ID, `email_verified` must be true — then checks the allowlist.
- On success the backend issues its own session token: 256 random bits followed by an HMAC tag whose key is derived from `DATABASE_URL`. The frontend sends it as `Authorization: Bearer` on every request. The database stores only the token's SHA-256, so a database leak yields no usable tokens.
- A token whose tag doesn't match (guessed or altered) gets a 401 without touching the database. Neon's free plan has limited compute hours, and each wake-up keeps it running for at least 5 minutes, so someone who isn't signed in must not be able to wake the database just by sending a token.
- ★ After `DATABASE_URL` changes (for example after resetting the Neon password or switching to another connection string), everyone has to sign in once more, because old tokens were tagged with a key from the old URL.
- A session expires after `SESSION_IDLE_DAYS` idle days (default 90). The allowlist is checked again on every request: someone removed from it is locked out on their next request, without waiting for the session to expire.
- People are identified by their Google account's `sub` (a permanent ID), not by email, because a Google account's email can change.

### Google Data Can Only Be Shown, Not Kept

Google Maps Platform's terms say that Places content (names, addresses, ratings, reviews, coordinates) may not be stored, except for the place ID. That shaped the database:

| Data | Stored? | Where |
|---|---|---|
| Studios | Only the place ID and the county we derived | `studios` |
| Room theme names and addresses | Yes, but they come from studio websites or what people type, not from Google | `rooms` |
| Trips | Only what people typed, room IDs and place IDs | `trips` |
| Google reviews, ratings, opening hours | No; fetched live every time | — |
| Planning results | No; recomputed each time you press "plan" | — |
| PTT posts | Only a 6-hour cache of titles, dates and links | `ptt_cache` |

The other tables: `users` and `sessions` (sign-in), `google_usage` (Google calls per person per day), and `county_refresh` (when each county was last scanned).

### A Connection per Request, So the Server Must Share a Region with the Database

- **No connection pool.** Render's free plan freezes idle containers, and the pool's background thread that opens connections is not guaranteed to wake up with it: the pool believes it has connections while none can be obtained, and nothing is logged. My friend's boo-king-king hit exactly this on the same kind of hosting, so this project adopts his conclusion: open and close a connection yourself every time; with no state shared across requests, nothing can stay broken.
- **The semaphore is essential.** Dropping the pool also drops the cap on simultaneous connections it provided. Render's free plan has 0.1 CPU, and without a cap a burst stalls the whole service. At most `DB_MAX_CONCURRENT` connections (default 5) are open at once; a request waits up to 20 seconds for a slot, then fails clearly with 503 instead of joining an unbounded queue.
- **Same region.** Every request performs a database handshake, and across regions the handshake alone takes over a second, so Render and Neon both run in Singapore.

### One Plan: Two Phases, Quota Reserved Up Front

`plan_utils/itinerary.py` builds the day in two phases of Google calls; calls within a phase are sent concurrently:

1. **Routes**: for every leg, driving, scooter and walking, plus four public-transport queries: any vehicle (mixed, with alternatives requested), MRT/light rail only, bus only, and rail only (including high-speed rail). The single-vehicle queries exist so that every category gets an answer: with no restriction, Google returns only the few routes it likes best, and when the MRT is fastest you never learn how long the bus takes.
2. **Food and lodging**: these need the routes and stop coordinates from phase one.

★ **Reserve first, then call** (`maps_utils/quota.py`). A plan sends dozens of requests, so the whole batch's quota is reserved at once; if there is not enough, nothing is sent. Deducting as you go would run out halfway, giving an incomplete itinerary after paying for the first half. If phase two lacks quota it is skipped with a notice instead of failing the plan: transport is the point.
★ The per-person daily limit (`DAILY_GOOGLE_CALLS_PER_USER`, default 400) is the second line of defence. The first is the daily quotas and budget alerts in Google Cloud (Part D of the meta repo README).
★ Public transport needs a departure time to follow timetables, and Google only knows services from 7 days ago to 100 days ahead. Dates outside that window are not queried, and the result says so.

### "Fastest" and "Will I Make It"

`plan_utils/legs.py`:

- **Fastest = earliest arrival.** Public transport involves waiting, and a short ride after a long wait is not faster. Comparing "when do I arrive if I can leave at time X" puts every mode on the same scale. On a tie, fewer transfers wins, then less time on the road.
- **Earliest departure** = the previous room's start time plus its duration (for the first leg, the departure time you entered).
- **Slack** = the time you must arrive (next room's start minus "arrive early", default 15 minutes) minus the arrival time, rounded down to the minute. Positive slack reads "leave up to N minutes later" or "arrive N minutes early"; negative reads "N minutes short".
- Travel times are always rounded up and slack always rounded down: better to err on the safe side than to make someone late.

### How the Seven Modes Are Classified

| Category | Mode | How | Extra time added |
|---|---|---|---|
| Ride or drive yourself | Scooter | Routes API, TWO_WHEELER | +3 min: parking, helmet |
| Ride or drive yourself | Car | Routes API, DRIVE, traffic-aware for the departure time | +8 min: finding parking |
| Shared vehicles | Shared scooter | The scooter route | +8 min: find and unlock 5, return and photo 3 |
| Public transport | MRT (incl. light rail), bus, train, high-speed rail | Routes API, TRANSIT, classified by each segment's vehicle type | None: Google's times already include walking and waiting |
| Extra | Walking | Routes API, WALK | Not listed above 25 minutes |

- **Public transport** (`plan_utils/transit.py`): vehicle type first — SUBWAY, METRO_RAIL, TRAM, MONORAIL are MRT; BUS, INTERCITY_BUS, TROLLEYBUS, SHARE_TAXI are bus; HEAVY_RAIL, COMMUTER_TRAIN, RAIL are train; HIGH_SPEED_TRAIN is high-speed rail. Rail lines are then corrected by name (the Taoyuan Airport MRT may be tagged RAIL): "高鐵" means high-speed rail, "捷運"/"輕軌" mean MRT. Buses are not renamed: an "MRT shuttle bus" is still a bus. A mixed route (high-speed rail plus a shuttle bus) is filed under the vehicle ridden longest and marked "with transfers".
- **Shared scooters** (`plan_utils/shared_scooter.py`): listed only when both ends of a leg are served by the same operator (WeMo, GoShare, iRent), because you must return a scooter within the operator's area. The table was compiled on 2026-12-08 from public reports and operator announcements, at county and district level, and the frontend always adds "check the app". Combinations without recent evidence are left out: listing one that does not exist strands someone at the roadside; omitting one that does only removes an option, and the scooter time is still a guide.

### Reviews: Three, Spoiler-Free, Not a Word Changed

`plan_utils/spoilers.py`: Google returns at most 5 reviews per place; three are chosen.

1. Remove negations first: "no spoilers in this post" is not a spoiler, and without this step the most careful reviews would be flagged.
2. If the remaining text contains a spoiler term (the password is, the answer, the ending, the last room, hidden door, the murderer…), flag it "may contain spoilers". Flagging too much only costs an extra click; missing one ruins a game.
3. Pick three: unflagged first; then those mentioning this theme's name (reviews cover the whole studio, which often has several themes); then the longest. Flagged reviews fill in only when there are fewer than three, and the frontend blurs them until clicked.
4. Not a word of a review is changed, and the author and source are shown. Google requires it, and it respects the person who wrote it.

★ In Taiwanese internet slang, "雷" also means "bad" (踩雷, 很雷), so a lone "雷" does not count; only explicit plot terms like 有雷, 微雷, 大雷, 劇透, 暴雷, 爆雷 do.

### PTT and Escape.bar: Links Only

- **PTT** (`source_utils/ptt.py`): PTT's robots.txt allows search use (listing links and short excerpts) but blocks AI agents and forbids training on its content. So the backend queries the True-Escape board's search page under its own identity and **takes only what the listing already shows: title, date, push count, spoiler tag and link**. It never reads or summarizes posts. Results are cached for 6 hours so the same theme does not hit PTT repeatedly.
- **Escape.bar**: its terms forbid crawling and automated access, and publishing AI summaries or rewrites. This backend never touches it; it only builds Escape.bar's own filter links (`escape_bar_url` in `plan_utils/counties.py`) for you to click.
- **Dcard**: only a search link, built by the frontend.

### Studio Lists: A Little Every Hour

`jobs.py`: cron-job.org calls `POST /api/jobs/refresh-studios` every hour. Each call handles only counties not scanned in the last 7 days, stops after 20 seconds, and the next hour continues.

- Why not all at once: cron-job.org times out at 30 seconds and gunicorn on Render at 60. Google returns at most 60 results per query, so the six largest cities are searched district by district; a full nationwide scan is 106 queries.
- After going live, all 22 counties are scanned within about half a day; then each county refreshes about weekly, and most hourly calls have nothing to do.
- Missing once does not mean closed: Google's results vary a little each time, so a studio is marked closed only after three straight weeks of absence.
- A studio's county comes from the county name in its Google address (search boxes overlap with neighbouring counties). "臺" is normalized to "台" before comparing.

### Room Data: Shared, and Seed Data Must Cite Its Source

- Everyone signed in shares one `rooms` table and can add, edit and delete. Deletion is soft (`deleted_at`), so mistakes can be recovered from the database.
- The website form and the seed import share one set of checks (`plan_utils/room_input.py`), so there is only one rulebook.
- **Difficulty** uses beginner, intermediate and expert (新手, 中手, 高手). Studio sites describe difficulty every which way (stars, "brain-burning", "3/5"); `map_difficulty()` in `plan_utils/vocab.py` maps them to these three, and anything unclear becomes "unrated" — better unclassified than misclassified.
- **Seed data** (`seed/rooms.json`) is compiled from studio websites: facts only (category, players, duration, difficulty, price, address), never story blurbs. Studios whose robots.txt blocks AI agents, and studios with only a Facebook or Instagram page, are skipped. Every entry needs a `sourceUrl` (the page it came from) and a `checkedOn` date. Coverage is in `seed/COVERAGE.md`.
- Re-importing matches entries by `seedKey`. Entries edited on the site (`updated_by` set) are not overwritten, and deleted ones are not brought back: human corrections are newer than the website snapshot.

Fields of each entry in `seed/rooms.json`:

| Field | Required | Notes |
|---|---|---|
| `seedKey` | ✅ | "county/studio/theme" in lowercase letters, digits and hyphens, e.g. `taipei/example-studio/example-room` |
| `county` | ✅ | County slug (`taipei`, `new-taipei`, `tainan`…; see `plan_utils/counties.py`) |
| `studioName` | ✅ | Studio name, up to 60 characters |
| `name` | ✅ | Theme name, up to 80 characters |
| `category` | ⬜ | 密室逃脫 (default), 實境解謎, 沉浸式劇場, 角色扮演, 其他 |
| `tags` | ⬜ | Up to 6 of: 恐怖, 劇情, 機關, 解謎, 推理, 陣營, 角色扮演, 沉浸, 動作, 歡樂, 親子, 互動演員, 戶外 |
| `playersMin`, `playersMax` | ⬜ | 1 to 30 |
| `durationMin` | ⬜ | 20 to 300 minutes |
| `difficultyRaw` | ⬜ | The studio's own wording, e.g. `★★★★☆`, `燒腦`, `3/5` |
| `difficulty` | ⬜ | `beginner`, `intermediate`, `expert`, `unknown`; derived from `difficultyRaw` when absent |
| `priceFrom` | ⬜ | Lowest price (NT$) |
| `address` | ⬜ | Address, up to 120 characters |
| `placeId` | ⬜ | Google place ID (the only Google data that may be stored; can be linked later on the site) |
| `officialUrl` | ⬜ | Official website |
| `escapeBarUrl` | ⬜ | Escape.bar game page, `https://escape.bar/game/<id>` |
| `sourceUrl` | ✅ | The page the data was compiled from |
| `checkedOn` | ✅ | Date checked, `YYYY-MM-DD` |
| `notes` | ⬜ | Notes, up to 500 characters (no plot) |

### Tables Are Created at Startup

`db/schema.py`: the first time the backend connects, it creates every table; no SQL needs to be run by hand.

- Every statement is `CREATE ... IF NOT EXISTS`, so rerunning is harmless. To change an existing table, add an `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` instead of editing the CREATE: an existing database never runs the CREATE body again.
- Creation runs under an advisory lock: gunicorn on Render has two workers, both connecting for the first time at once would run DDL concurrently, and simultaneous `CREATE INDEX` in Postgres can block or fail. With the lock, the second worker simply waits for the first.
- Waiting for the lock is capped at 15 s and each DDL statement at 30 s (`lock_timeout`, `statement_timeout`). If something is stuck, only that request fails and the next one retries; the worker is never held indefinitely. There is deliberately no in-process lock (threading.Lock) on top, because it would make every other request in the same worker queue behind a possibly slow database.

### A Bad Setting Stops the Service

`settings.py`: every setting comes from an environment variable and is validated once at startup. An invalid value stops the service, and the message names the variable and the fix. Silently falling back to a default turns "misconfigured" into "breaks sometimes" — for example, a typo in `ALLOWED_ORIGINS` shows up in the frontend only as "Failed to fetch", with no hint that the backend is at fault.

- Values in quotes are rejected: Render does not strip quotes.
- `GOOGLE_MAPS_SERVER_KEY` and `JOB_TOKEN` are deliberately optional: without them, the endpoints that need them return 503 explaining what is missing, and everything else works. A first deployment can get sign-in and the database working before dealing with Google billing.

### CORS, Errors and Rate Limiting

- **CORS** is open only to `ALLOWED_ORIGINS`, without cookies (sign-in uses the `Authorization` header, so no CSRF token is needed).
- **Errors** are always JSON `{"error": "human-readable message", "code": "..."}`, so the frontend handles a single format. Unexpected exceptions return only "the server had a problem"; details go to the log, never to the browser.
- **Google errors** are translated: a 403 usually means the key's API restriction is missing an API or billing is off, which the site owner must fix, so it becomes a 503 that says where to look.
- **The key** travels in the `X-Goog-Api-Key` header, not the URL, because URLs end up in logs. Every call sends a field mask listing only the fields it uses: the fields requested decide the billing tier.
- **Sign-in rate limit** (`ip_limit.py`): at most `LOGIN_RATE_PER_MINUTE` per IP per minute. Counters live in memory, so the two workers count separately and the effective limit is twice the setting; the goal is stopping scripts, not exact metering, and it avoids running Redis. The client IP is the *last* `X-Forwarded-For` entry — the one Render's proxy actually saw; the first entry is whatever the client claims.

### Pinned Versions with Hashes

`requirements.in` lists only direct dependencies; `requirements.txt` is a lock file generated by uv that pins every package (including transitive ones) with hashes. On Render, `pip install -r requirements.txt` verifies the hashes, so a tampered package cannot be installed. Development tools (pytest, pyflakes) are in `requirements-dev.in` / `requirements-dev.txt`, constrained to the production versions with `-c requirements.txt`.

★ Every package in the lock file has a ready-made wheel for Linux (x86_64) + CPython 3.15, so Render builds compile nothing (checked on PyPI on 2026-12-08). Part D shows how to re-check after changing packages.

### Tests

`python -m pytest`:

- Routes, sign-in, the allowlist, input validation, planning (classification, fastest, slack, food, lodging, quota), spoiler filtering, PTT parsing, Google response parsing, settings validation, and the seed file format.
- No real services: `tests/fakes.py` provides a fake database, fake Google, fake PTT and fake sign-in verification. Every argument of `server.create_app()` can be swapped, so route code stays untouched. PTT and Google responses are hand-written fakes that follow the real structure.
- `tests/test_pg_store.py` needs a real Postgres and is skipped unless `TEST_DATABASE_URL` is set (Part A step 5).

### File Layout

| Path | Responsibility |
|---|---|
| `app.py` | Entry point (`gunicorn app:app`; locally `python app.py`) |
| `server.py` | Assembles the app: settings, database, outside services, routes, error handling |
| `services.py` | Container for outside services (swapped for fakes in tests) |
| `settings.py` | Reads and validates environment variables |
| `errors.py` | Error types returned to the frontend |
| `serializers.py` | Database rows to JSON |
| `ip_limit.py` | Sign-in rate limiting |
| `jobs.py` | Hourly studio scan |
| `routes/system.py` | `/api/health`, `/api/ready`, job endpoints |
| `routes/auth.py` | Sign in, sign out, who am I |
| `routes/catalog.py` | Vocabulary, counties, studios, place search, reviews, PTT |
| `routes/rooms.py` | Create, read, update, delete room data |
| `routes/trips.py` | Create, read, update, delete trips; planning |
| `routes/common.py` | Shared route helpers |
| `auth_utils/` | Google ID token verification, sessions, allowlist, `@login_required` |
| `db/connection.py` | Per-request connections plus a concurrency cap |
| `db/schema.py` | Table creation |
| `db/store.py` | Database interface used by routes |
| `db/users.py`, `rooms.py`, `studios.py`, `trips.py`, `usage.py` | SQL for each table |
| `db/seed_rooms.py` | Seed import |
| `maps_utils/client.py` | The single exit for calls to Google |
| `maps_utils/places.py`, `routes.py` | Places API (New), Routes API |
| `maps_utils/quota.py` | Per-person daily quota |
| `plan_utils/itinerary.py` | Plans a day (two phases) |
| `plan_utils/legs.py` | One leg: fastest, slack |
| `plan_utils/transit.py`, `modes.py`, `shared_scooter.py` | Mode classification, extra time, shared scooters |
| `plan_utils/food.py`, `stay.py` | Food along the way, lodging |
| `plan_utils/spoilers.py` | Review spoiler checks and selection |
| `plan_utils/hours.py` | Opening hours, closed days |
| `plan_utils/counties.py` | 22 counties, Escape.bar codes, search areas |
| `plan_utils/vocab.py` | Categories, tags, difficulty |
| `plan_utils/room_input.py`, `trip_input.py` | Input validation |
| `plan_utils/clock.py`, `geo.py` | Time and coordinate helpers |
| `source_utils/ptt.py` | PTT title search |
| `seed/rooms.json`, `seed/COVERAGE.md` | Seed data and coverage |
| `tests/` | pytest (`fakes.py` holds the fake outside services) |

### Known Limitations

- ★ Public transport is only available for dates in Google's timetable window (7 days back to 100 days ahead); other dates are not queried, and the result says so.
- ★ Detour minutes are always estimated on the driving route: Google's search-along-route does not accept public-transport routes.
- ★ Shared-scooter coverage is a hand-maintained table (2026-12-08), only down to districts, and it changes. Check each operator's app about twice a year.
- ★ Google returns at most 5 reviews per place, covering the whole studio, so they may not mention the theme you care about.
- ★ Closed days come only from Google's weekly opening hours; public holidays and ad-hoc closures are not included.
- ★ Whether PTT is reachable from Render is only known after deploying. If it is not, the reviews section shows only the PTT search link.
- ★ The Escape.bar "重度解謎" filter code (`tags=3`) was inferred from the menu order; "中度玩家" (`tags=2`) is confirmed (see Part K of the meta repo README).
- ★ Plans are not stored (Google's terms), so reopening a trip means planning again and spending quota again.
- ★ The sign-in rate limit lives in memory: it resets on restart, and the two workers count separately.
- ★ Seed data only covers studios with a website that does not block AI agents; anything else must be added on the site (see `seed/COVERAGE.md`).

---

# Setup Guide

★ This covers the backend alone. How Neon, Google, Render, Cloudflare and cron-job.org fit together is in the setup guide of the meta repo (escape-day) README.

## Part A. Local development

### 1. Tools you need

- Python 3.15 (the version is in `.python-version`)
- Git
- A Neon database. Create a separate branch in the Neon project for local work (Branches → Create branch, e.g. `dev`) so you never touch production data.

### 2. Create a virtual environment and install packages

```powershell
cd escape-day-backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -r requirements-dev.txt
```

★ Windows: when the repo sits in a deeply nested folder (a long full path), native modules in `.venv` (the `.pyd` files of psycopg and cryptography) can fail to load with `ImportError` or `DLL load failed`. Put the repo on a short path (e.g. `C:\code\escape-day`), or create the virtual environment on a short path:

```powershell
python -m venv C:\venvs\escape-day
C:\venvs\escape-day\Scripts\python -m pip install -r requirements.txt -r requirements-dev.txt
```

Then use `C:\venvs\escape-day\Scripts\python` wherever these steps say `.venv\Scripts\python`.

### 3. Set up `.env`

```powershell
Copy-Item .env.example .env
```

Open `.env` and fill in:

| Variable | Local value |
|---|---|
| `ALLOWED_ORIGINS` | `http://localhost:5173` |
| `ALLOWED_EMAILS` | Your own Google account |
| `DATABASE_URL` | Direct connection string of the Neon `dev` branch (Connection pooling off) |
| `GOOGLE_CLIENT_ID` | The **local test** OAuth Client ID (Part C of the meta repo README) |
| `GOOGLE_MAPS_SERVER_KEY` | The Maps server key (may stay empty: Google-backed endpoints then return 503) |
| `JOB_TOKEN` | Any string, for testing jobs locally |

★ `.env` is listed in `.gitignore` and never committed. Do not share it.

### 4. Start

```powershell
.venv\Scripts\python app.py
```

The backend listens on `http://127.0.0.1:5001`. Check it:

```powershell
curl.exe http://127.0.0.1:5001/api/health
```

Expect: `{"ok":true}`

Connecting the frontend to it, and signing in with the local Google client, is in Part A of the escape-day-web README.

### 5. Run the tests

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m pyflakes app.py server.py services.py serializers.py settings.py errors.py ip_limit.py jobs.py auth_utils db maps_utils plan_utils routes source_utils tests
```

Expect: every pytest test passed with 3 skipped (the ones that need a real database), and no pyflakes output.
★ List the folders for pyflakes; `pyflakes .` would also scan the packages in `.venv`.

To run the real-Postgres tests, prepare an **empty database just for tests** (e.g. another Neon branch named `test`):

```powershell
$env:TEST_DATABASE_URL = "<connection string of the test branch>"
.venv\Scripts\python -m pytest tests/test_pg_store.py
```

★ These tests empty every table. Never point them at production or at the `dev` branch.

### 6. Import the seed data

```powershell
.venv\Scripts\python -m db.seed_rooms
```

Expect a line reporting how many seed entries were read and how many were inserted or updated (entries edited or deleted on the site are not overwritten).

On Render, use `POST /api/jobs/seed-rooms` instead (the free plan has no shell); see Part J of the meta repo README.

## Part B. Deploying to Render

The full procedure, including Neon and Google, is Part E of the meta repo README. These are the Web Service settings:

| Field | Value |
|---|---|
| Language | Python 3 |
| Branch | `main` |
| Region | Singapore (same as Neon) |
| Root Directory | empty |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `gunicorn app:app --workers 2 --threads 4 --timeout 60` |
| Instance Type | Free |
| Health Check Path | `/api/health` (optional) |

★ About the Start Command: two workers with four threads each handle up to 8 requests at once; a plan waits several seconds on Google, and threads keep one slow request from blocking everyone else. `--timeout 60` exceeds cron-job.org's 30 seconds, and each job run works for only 20 seconds (`jobs.py`), so it is never killed.
★ The Python version comes from `.python-version`, which Render reads.
★ Every push to `main` redeploys automatically.

After deploying, check:

1. The log ends with gunicorn's `Listening at` and `Booting worker`, and has no `ConfigError`. If it does, the message names the environment variable and the fix.
2. `curl.exe <backend URL>/api/health` returns `{"ok":true}`.
3. `curl.exe -H "X-Job-Token: <JOB_TOKEN>" <backend URL>/api/ready` returns `{"ok":true,"database":"ok","mapsConfigured":true}`.

## Part C. Environment variables

| Variable | Required | Notes |
|---|---|---|
| `DATABASE_URL` | ✅ | Neon direct connection string; no `-pooler` in the host. Changing it signs everyone out once (the sign-in token's tag key is derived from it) |
| `GOOGLE_CLIENT_ID` | ✅ | OAuth Client ID (the production one on Render, the local test one locally) |
| `ALLOWED_ORIGINS` | ✅ | Frontend URL(s), comma-separated; with `https://` (`http://` locally), no path, no trailing slash |
| `ALLOWED_EMAILS` | ✅ | Google accounts allowed to sign in, comma-separated, case-insensitive |
| `GOOGLE_MAPS_SERVER_KEY` | ⬜ | Maps server key (Places API (New) and Routes API only). If unset: places, reviews, routes and the studio scan return 503 |
| `JOB_TOKEN` | ⬜ | Password for jobs and the deploy check; generate with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. If unset: `/api/ready` and job endpoints return 503 |
| `SESSION_IDLE_DAYS` | ⬜ | Idle days before a sign-in expires, 1–365, default 90 |
| `DAILY_GOOGLE_CALLS_PER_USER` | ⬜ | Google calls per person per day, 10–100000, default 400 |
| `DB_MAX_CONCURRENT` | ⬜ | Simultaneous database connections, 1–50, default 5 |
| `PTT_CACHE_SECONDS` | ⬜ | PTT search cache lifetime, 60–604800, default 21600 |
| `HTTP_TIMEOUT_SECONDS` | ⬜ | Timeout for Google and PTT calls, 2–30, default 10 |
| `LOGIN_RATE_PER_MINUTE` | ⬜ | Sign-ins per IP per minute, 1–1000, default 10 |

★ No quotes around values; anything out of range or malformed stops the service with an explanation.

## Part D. Updating packages (regenerating the lock files)

1. Edit `requirements.in` (production) or `requirements-dev.in` (development).
2. Regenerate the lock files with uv:

   ```powershell
   .venv\Scripts\python -m pip install uv
   .venv\Scripts\python -m uv pip compile requirements.in --universal --generate-hashes --python-version 3.15 -o requirements.txt
   .venv\Scripts\python -m uv pip compile requirements-dev.in --universal --generate-hashes --python-version 3.15 -o requirements-dev.txt
   .venv\Scripts\python -m pip install -r requirements.txt -r requirements-dev.txt
   ```

3. Confirm that every package has a ready-made wheel for Render (Linux x86_64, CPython 3.15), so nothing needs compiling:

   ```powershell
   .venv\Scripts\python -m pip download -r requirements.txt --only-binary=:all: --platform manylinux_2_28_x86_64 --platform manylinux2014_x86_64 --implementation cp --python-version 3.15 -d $env:TEMP\escape-day-wheels
   ```

   Expect it to end with `Successfully downloaded ...`. A `No matching distribution` for a package means that version would have to be compiled on Render (or cannot be installed at all); pick another version. Delete `$env:TEMP\escape-day-wheels` afterwards.
4. Run the tests from Part A step 5, then commit both `.in` files and both `.txt` files.

★ Both `--platform` flags are needed: with only `manylinux_2_28`, pip ignores wheels tagged only `manylinux2014`.
