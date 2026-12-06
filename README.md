# MediaTopicExplorer

> 為台灣旅遊創作者（`@chictrip.tw`）打造的**旅遊話題洞察與互動選題指揮中心**。
> 以台灣自由行旅客主力市場（日本為核心，涵蓋日韓、泰越、港澳、歐洲與台灣國旅）為對象，整合 7 大公開資料來源與三波 AI 研究團隊，產出可篩選、可收藏排程、自動部署於 GitHub Pages 的每週選題報告。

---

## 畫面預覽

### 1. 選題情報中心首頁（三視圖：各期週報 / 歷史話題庫 / 待追蹤雷達）
整合最新一期焦點 Top 3、全部歷期報告搜尋、`researched.json` 歷史話題庫即時查重，以及 `watchlist.json` 待追蹤雷達，支援亮／暗色主題同步切換。

![選題情報中心首頁](docs/images/hub-desktop.png)

### 2. 互動選題工作台（首屏 KPI 摘要帶＋這週先做 Top 5）
保留原有暖米紙報刊美學，透過漸進增強外掛自動升級：提供日本 7 大子區域分佈條（東京／關西／北海道／沖繩／東北／九州／全國制度）、`NEW`／`↑ 升溫`／`⚡ 闢謠更正` 一鍵篩選、上下期切換與「雜誌卡片／精簡掃描」雙模式。

![互動選題工作台](docs/images/report-desktop.png)

### 3. 卡片語意分層（量化證據 / 事實更正 / 待確認避雷）
自動將報告卡片中的 `⚡ 事實更正` 與 `⚠️ 待確認` 抽離為獨立視覺警示條，避免創作者誤引用二手錯誤資訊，每張卡支援一鍵加入選題籃、複製單題 Markdown 企劃或淡化略過。

![卡片語意分層與標籤](docs/images/report-cards.png)

### 4. 創作者選題籃與手機版 RWD
右滑選題籃支援指定內容形式（Reels 短影音／IG 圖文輪播／限動快訊／YouTube 長片）、填寫排程備註並**一鍵匯出 Markdown 週排程**；手機版 390px 實測零水平溢出。

| 本週選題籃抽屜（支援匯出 Markdown） | 手機版 390px 響應式排版 |
| :---: | :---: |
| <img src="docs/images/report-shortlist-drawer.png" alt="本週選題籃抽屜" width="520" /> | <img src="docs/images/report-mobile.png" alt="手機版響應式排版" width="240" /> |

---

## 系統架構與設計理念

本專案採**「Skill 彈性採集 ＋ 自由撰寫 HTML ＋ 漸進增強前端外掛」**架構——不將報告綁死於僵化的 JSON 模板，讓總編輯與圖文作家保有 100% 針對當期大事（如退稅新制、颱風、大型連假）彈性編排的自由度，同時由共用工具確保品質與互動體驗一致：

```mermaid
flowchart LR
    subgraph Data["資料層（.claude/skills + .agents）"]
        SK["skillkit 共用套件<br/>HTTP 限流 / Retry-After / image_url / --compact"]
        S7["7 個資料來源 Skills<br/>PTT / YouTube / 步步日本 / MATCHA / Funliday / PR TIMES / Brave"]
        SK --> S7
    end
    subgraph Routine["研究與寫作（routine/daily_report.md）"]
        W1["第一波廣度掃描（7 位平行）"]
        W2["第二波深挖交叉查證"]
        W3["第三波總編輯 ＋ 圖文作家自由撰寫 HTML"]
        WL["reports/watchlist.json<br/>跨期必查待追蹤清單"]
        WL --> W1 --> W2 --> W3
    end
    subgraph Publish["健檢與發布（scripts/ + GitHub Pages）"]
        CK["scripts/check_report.py<br/>併發驗圖 / 錨點 / Watchlist 健檢"]
        BI["scripts/build_index.py<br/>產生 index.html + manifest.js + 自動掛載外掛"]
        GP["GitHub Pages<br/>index.html + reports/**"]
        W3 --> CK --> BI --> GP
    end
    S7 --> W1
```

---

## 資料來源 Skills（7 大平台 + `skillkit`）

所有資料來源工具集中於 `.claude/skills/`（共用單一 `uv` 專案環境與 `skillkit` 規範），並透過 `.agents/skills.json` 與 `.agents/rules/skills-env.md` 同步以**專案層級**註冊給 Antigravity，維持單一事實來源、零重複複製。

| Skill | 腳本 | 憑證 | 主要指令與核心能力 |
|---|---|---|---|
| **PTT** | `ptt/scripts/ptt.py` | 免金鑰 | `list`、`search`（支援 `--since`/`--until` 提早停止）、`article`（內文摘要、內文圖片、精確推／噓／→ 統計與熱門推文） |
| **YouTube** | `youtube/scripts/yt.py` | API Key / Service Account | `search`、`stats`（含 `image_url`、`views_per_day`）、`channels`（`UC...` 每 50 筆合併批次查＋`--from`）、`uploads`、`comments` |
| **步步日本** | `bubujp/scripts/bubujp.py` | 免金鑰 | `posts`、`popular`、`rising`（自動計算 7d/30d 瀏覽加速比與排序）、`terms` |
| **MATCHA** | `matcha/scripts/matcha.py` | 免金鑰 | `news`、`feed`、`home`、`sitemap`（含圖片、`--search` 與逐篇日期篩選）、`article`（含 `og:image`） |
| **Funliday** | `funliday/scripts/funliday.py` | 免金鑰 | `sitemap`（支援 `--max`）、`meta`（單篇容錯隔離＋直出 `og:image`） |
| **PR TIMES** | `prtimes/scripts/prtimes.py` | 免金鑰 | `search`（支援 `--title-only` 降噪、圖片與短摘要、單字逾時隔離不中斷整批） |
| **Brave** | `brave/scripts/brave.py` | `BRAVE_API_KEY` | `web`、`news`（支援國碼防呆避免 422、HTML 標籤清理、統一 `image_url`、台灣時區日期） |

> 所有 skill 皆支援共用參數 `--compact`（單行壓縮 JSON，節省約 15%–25% LLM context tokens）與統一輸出 envelope：`{"source", "command", "fetched_at", "params", "items", "errors"}`。詳細規範請見 [.claude/skills/skillkit/README.md](.claude/skills/skillkit/README.md)。

---

## 目錄結構

```text
MediaTopicExplorer/
├── index.html                        # 由 scripts/build_index.py 自動產生的三視圖首頁情報中心
├── reports/
│   ├── travel_topics_YYYY-MM-DD.html # 各期旅遊話題洞察報告（完整保留編輯內容）
│   ├── researched.json               # 已研究話題去重清單
│   ├── watchlist.json                # 跨期「有結果就要更新」待追蹤清單
│   └── assets/
│       ├── workbench.css             # 漸進增強互動工作台樣式（暖紙亮／暗色主題）
│       ├── workbench.js              # 篩選、日本子區、語意警示、選題籃與匯出邏輯
│       └── manifest.js               # 由 build_index.py 產生的各期導覽索引
├── scripts/
│   ├── build_index.py                # 掃描報告產生 index.html、manifest.js 並冪等掛載外掛
│   └── check_report.py               # 非侵入式報告健檢（Meta、錨點、Watchlist、併發驗圖）
├── routine/
│   └── daily_report.md               # 三波 AI 研究與產報執行指南
├── .claude/skills/                   # 7 個資料來源 skills + 共用 skillkit（uv 專案）
├── .agents/                          # Antigravity 專案範圍技能註冊與環境規則
├── tests/                            # 離線自動化單元測試（unittest + MockTransport）
├── docs/images/                      # README 展示截圖
└── .github/workflows/pages.yml       # 自動建置並部署至 GitHub Pages
```

---

## 快速開始

### 環境需求
- Python 3.12+
- [uv](https://docs.astral.sh/uv/)（管理 `.claude/skills/` 相依套件）

### 1. 本機預覽前端頁面
```bash
# 重新建置首頁、manifest.js，並確保所有報告已掛載互動外掛
python3 scripts/build_index.py

# 啟動本機伺服器（或直接用瀏覽器開啟 index.html）
python3 -m http.server 8765
# 開啟 http://127.0.0.1:8765/index.html
```

### 2. 執行報告品質健檢
```bash
# 檢查 Meta、錨點、卡片統計與 Watchlist 續追完整性
python3 scripts/check_report.py reports/travel_topics_2026-11-23.html --watchlist reports/watchlist.json

# 額外併發驗證整份報告所有外連圖片是否有效（帶瀏覽器 Header 避免 406 誤殺）
python3 scripts/check_report.py reports/travel_topics_2026-11-23.html --watchlist reports/watchlist.json --check-images
```

### 3. 呼叫資料來源 Skills
```bash
# 步步日本 7d/30d 加速竄升榜（免金鑰）
uv run --project .claude/skills .claude/skills/bubujp/scripts/bubujp.py rising --max 20 --compact

# PTT 看板搜尋（含日期篩選）與文章精確推噓統計（免金鑰）
uv run --project .claude/skills .claude/skills/ptt/scripts/ptt.py search Japan_Travel 退稅 --since 2026-11-01 --max-pages 5
uv run --project .claude/skills .claude/skills/ptt/scripts/ptt.py article https://www.ptt.cc/bbs/Japan_Travel/M.1794967369.A.D2A.html

# PR TIMES 僅比對標題降噪搜尋（免金鑰）
uv run --project .claude/skills .claude/skills/prtimes/scripts/prtimes.py search 紅葉 イルミネーション --since 2026-11-01 --title-only

# YouTube 搜尋後直接批次查詢頻道訂閱數（需設 YOUTUBE_API_KEY / YOUTUBE_CREDENTIALS 或放置 youtube-service-account.json）
uv run --project .claude/skills .claude/skills/youtube/scripts/yt.py search "東京 聖誕" --max 50 \
  | uv run --project .claude/skills .claude/skills/youtube/scripts/yt.py channels --from -
```

### 4. 憑證設定與安全提醒
- **YouTube**：依序讀取 `YOUTUBE_API_KEY` → `YOUTUBE_CREDENTIALS` → 專案根目錄 `youtube-service-account.json`（雲端 routine 可由 network secret 補上）。
- **Brave Search**：讀取 `BRAVE_API_KEY`（雲端 routine 可由 network secret 補上）。
- **其餘 5 個 skills**（PTT、步步日本、MATCHA、Funliday、PR TIMES）皆免金鑰。
- `.gitignore` 已排除 `*service-account*.json`、`.env`、`tmp/` 與 `.venv/`，請勿提交任何憑證。

### 5. 執行離線單元測試
全套 53 項測試採 `httpx.MockTransport` 離線模擬，不消耗 API 配額、1 秒內完成：
```bash
uv run --project .claude/skills python -m unittest discover -s tests -v
```

---

## 自動化部署（GitHub Pages）

每當 `main` 分支更新 `reports/**`、`scripts/build_index.py` 或 `.github/workflows/pages.yml` 時，GitHub Actions 會自動執行 `python3 scripts/build_index.py`，並將 `index.html` 與整個 `reports/`（含 `reports/assets/`、`researched.json`、`watchlist.json`）發布至 GitHub Pages，不會將 `.claude/skills/` 原始碼或測試檔暴露於靜態網站。
