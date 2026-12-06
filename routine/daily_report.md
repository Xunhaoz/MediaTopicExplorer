# 每日旅遊話題洞察報告：routine 執行說明

給 Claude routine 讀的任務說明。routine 的 prompt 只要寫「依照 routine/daily_report.md 執行」。

## 基本設定

- 服務對象：台灣旅遊社群 @chictrip.tw 的創作者。受眾是台灣自由行旅客，主力日本、韓國，也有泰國、越南、港澳、歐洲、台灣國旅。
- 日期一律用台灣時間（`TZ=Asia/Taipei date +%F`）。以下 `TODAY` 是今天，「下週」是今天之後的下一個週一到週日，「下月」是下一個日曆月。
- 研究過程的原始資料放在 `tmp/TODAY/`（已在 .gitignore，不 commit）。
- 只 commit `reports/travel_topics_TODAY.html`、`reports/researched.json`、`reports/watchlist.json`、`reports/assets/manifest.js` 和 `index.html`，直接 push 到 `main`，不要開 `claude/` 分支或 PR。
- `reports/researched.json` 是研究過的話題清單（`topics` 陣列，每則有 `title`、50 字內的 `description`、首次研究的 `date`）。產出報告時盡量減少與清單重複的話題。
- `reports/watchlist.json` 是跨期「待追蹤雷達」清單（`items` 陣列，含 `id`、`topic`、`region`、`check_question`、`expected_date`、`status` [`"watching"`｜`"resolved"`｜`"overdue"`]、`last_checked`、`latest_note`、`source_report`）。第一波啟動前先讀取所有 `watching` 與 `overdue` 項目，交給對應研究員補查，避免跨期漏追。
- 不要修改 `.claude/skills/`、`scripts/`、`.github/`、`routine/`。

## 資料來源（skills）

都在 `.claude/skills/`，用法看各自的 SKILL.md。在專案根目錄執行 `uv run --project .claude/skills .claude/skills/<name>/scripts/<name>.py ...`（YouTube 是 `youtube/scripts/yt.py`）。各 skill 已直接回傳 `image_url`（優先直接採用，減少手動抓頁），並可加 `--compact` 輸出單行 JSON 節省 token。

- YouTube 不需要在環境裡找金鑰。雲端環境的 network secret 會自動補上，直接呼叫即可。如果回 403，就在報告頁尾註明「YouTube 資料缺漏」，其他部分照常完成。
- YouTube search 一次扣 100 配額，**整個 routine（所有 subagent 合計）控制在 40 次以內**。配額分配見下方各研究員；用不完的不能轉讓，用完就改用 stats／uploads／comments（成本低很多）。
- PTT 存在的旅遊看板：Japan_Travel、Korea_Travel、Travel、Thailand、Hong_Kong、EuropeTravel。
- 無頭瀏覽器：雲端環境預裝 Chromium 與 Playwright（`PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers`，不要執行 `playwright install`）。WebFetch／curl 打不開的官方頁（例如觀光庁、國稅庁、EC ETIAS），可用 Playwright 以 `executablePath: '/opt/pw-browsers/chromium'`、`args: ['--no-sandbox']` 開啟後讀取頁面文字。遇到反爬或驗證頁（如 Challenge Validation）就放棄並標「待確認」，不要用偽裝瀏覽器特徵或解驗證的方式繞過；可改用該網站公開提供的下載（如 CSV）或其他來源。
- Brave 搜尋（`brave` skill，web／news）不需要找金鑰，network secret 會自動補上；回 401／422 代表 secret 沒設好，就在「方法與限制」註明「Brave 資料缺漏」。每頁算 1 次請求、額度有限，第一波搜尋員合計控制在 30 頁以內，深挖研究員每位 5 頁以內。
- 搜尋回傳 0 筆時，換關鍵字（去掉修飾詞、換繁簡／日文原名／英文）至少重試兩次，再判斷是真的沒有供給；不要直接當作「內容缺口」。

## 團隊分工

資料量不足是這個 routine 最常見的問題，所以採「三波」流程：**第一波廣度掃描 → 第二波深挖 → 第三波整合與寫作**。每一波都用 Agent 工具平行啟動（背景執行），該波全部回報後才進下一波。

每位 subagent 的 prompt 都要帶入：TODAY、下週和下月的具體日期、服務對象、輸出路徑、配額，以及以下共同規則：

- 只用真實抓到的資料，不要捏造數字；查不到就標「待確認」。
- 每個話題附 1–3 個來源網址，盡量附一張真實圖片網址（優先直接採用 skill 輸出的 `image_url`，其次來源頁的 og:image，YouTube 用 `https://i.ytimg.com/vi/<id>/hqdefault.jpg`）。
- 每則話題都要寫：類別、適用時段、一句洞察、量化證據、來源。
- 每份研究檔要有「原始資料」小節，列出實際跑過的查詢（關鍵字、看板、日期區間）和回傳筆數，方便事後檢查覆蓋度。
- 每個話題旁邊註明資料等級：【量化】有數字證據、【單點】只有一則來源、【推測】分析師的判斷。
- 回報時最後附「我沒查到但值得追的線索」清單（至少 3 條），給第二波用。
- 避免重複：開始前先讀 `reports/researched.json`，優先找清單裡沒有的話題。清單裡已有的話題，只有出現明顯的新進展（新日期、新政策、數據大幅升溫）才收錄，並在該則註明「重複：新進展是 …」。

四類話題的定義（所有研究員通用）：
- 熱門：當下廣泛討論的景點、玩法、購物、文化、特殊體驗。
- 趨勢：近兩週和前兩週相比，討論量正在上升的主題。
- 週期：去年同期、上個月同期、上次同一個假日大家在討論什麼。
- 候選熱門（重點）：還沒熱門，但很可能爆紅。

### 第一波：廣度掃描（7 位，平行）

每位至少要產出：熱門 5、趨勢 4、週期 4、候選 5 則（資料真的不夠時寫明原因，不要灌水湊數）。

1. **PTT 分析師** → `tmp/TODAY/w1_ptt.md`
   - 掃 Japan_Travel、Korea_Travel、Travel、Thailand、Hong_Kong、EuropeTravel 全部六個看板，每板 list 至少抓 3 頁。
   - 用 `ptt search --since/--until` 查去年同期（TODAY 前後各兩週）與上個月同期的關鍵字文章，至少 8 組關鍵字；重點高推文貼文可用 `ptt article` 抓內文、`image_url` 與精確的 `push_count`／`boo_count`／`net_score`。
   - 指標：推文數、文章數、標題關鍵字出現次數（近兩週 vs 前兩週）。列表頁推文數與內文留言行數口徑不同，趨勢倍數是標題比對，要如實標註樣本大小與口徑。
2. **YouTube 分析師** → `tmp/TODAY/w1_youtube.md`
   - search 配額最多 14 次，涵蓋日本、韓國、泰國、越南、港澳、歐洲、台灣國旅，每個地區至少 1 次；其餘用 `stats`（含 `image_url` 與 `views_per_day`）、`yt channels --from`（批次查頻道資訊）、`uploads` 追蹤台灣旅遊頻道的最新上傳與觀看數。
   - 指標：觀看數、發布天數內的日均觀看、頻道訂閱規模對比（找出「小頻道爆量」的影片）。
   - 挑 3–5 支高觀看影片抓 comments，整理觀眾真正在問什麼（需求缺口）。
3. **日本媒體分析師** → `tmp/TODAY/w1_jp_media.md`
   - 步步日本優先用 `bubujp rising`（自動比對 last7days 與 last30days，算出 7d/30d 比值與 `acceleration` 加速倍數，必要時再補查其他 popular 區間）；MATCHA 用 news／feed／home 與 `matcha sitemap --search` 看台灣讀者近期在看什麼；Funliday sitemap 找近期更新與新文章。
4. **日本新聞稿分析師** → `tmp/TODAY/w1_prtimes.md`
   - PR TIMES 至少 10 組關鍵字（開幕、限定、期間限定、聯名、新幹線、樂園、溫泉、機場、咖啡、甜點、燈飾、祭典等；高量詞可用 `prtimes --title-only` 聚焦標題命中），找下週到下月的新設施、活動、限定商品。
   - 對每一項用 `bubujp posts --search` 與 `matcha sitemap --search` 確認台灣媒體是否已報導，輸出「已報導／未報導」對照表（註明查過哪些媒體）。
5. **行銷企劃（檔期與制度）** → `tmp/TODAY/w1_calendar.md`
   - WebSearch／WebFetch：檔期行事曆（台灣連假與補假、購物節、日韓泰的節日與季節活動、紅葉／花季預測、旅展、航空促銷）、新航線、入境與免稅新制、匯率（附來源與時間）。
   - 候選話題要附公布日期；制度類資訊必須查官方或主流媒體，來源衝突時兩邊都寫並標「待確認」。
6. **行銷企劃（非日本市場與新聞）** → `tmp/TODAY/w1_nonjp.md`
   - WebSearch／WebFetch：韓國、泰國、越南、港澳、歐洲、台灣國旅各至少 4 則近兩週的話題（新景點、交通、簽證、事件、價格變動、安全提醒、天災）。
   - 這是補齊 PTT／日本媒體覆蓋不到的地區，每個地區都要有結果；真的查不到才寫「待確認」並說明查過什麼。
7. **搜尋引擎分析師** → `tmp/TODAY/w1_search.md`
   - 用 `brave` skill 的 news（`--freshness pw`／`pm`）與 web（`--since` 限近兩週）搜尋，涵蓋日本、韓國、泰國、越南、港澳、歐洲、台灣國旅，每個地區至少 3 組關鍵字（繁中為主，日本另用日文原名／`--country JP --lang jp` 查在地一手資訊）。
   - 指標：同一話題被多少不同網站報導、發布時間集中在哪幾天（近期爆量）、台灣媒體與在地媒體的報導落差（在地已有、台灣少見 = 候選熱門線索）。
   - 用 `site:` 或排除運算子比對官方網站與主流媒體，確認制度、事件、開幕日期等事實；要如實標註結果是 Brave 排序後的樣本，不是完整清單。

### 第二波：深挖（3–6 位，平行）

第一波全部回報後，由主 agent 讀完七份檔案，**自己整理出「值得深挖的題目清單」**，依下列標準挑 6–10 個題目，再分給 3–6 位深挖研究員（一位可負責 2 個相關題目）：

- `reports/watchlist.json` 中狀態為 `watching` 或 `overdue`、且第一波仍未查到確切進度的追蹤項目；
- 第一波裡多個來源都提到、但證據還薄的題目；
- 第一波「我沒查到但值得追的線索」；
- 候選熱門裡爆紅可能性高、但缺少切角或最佳時機的題目；
- 為了多樣性補位：確保最後涵蓋至少 4 個國家／地區、至少 4 種內容類型（交通、美食、住宿、購物、體驗、文化、制度、安全…）。

深挖研究員的任務：對自己的題目做交叉驗證與延伸——換不同關鍵字與來源再查、找去年同期的對照、抓留言或討論串看真實需求、找出台灣創作者尚未做過的切角、確認時間窗口。YouTube search 每位最多 3 次（全 routine 合計仍不得超過 40 次，第一波已用的要扣掉）。輸出到 `tmp/TODAY/w2_<題目簡稱>.md`，每個題目一節：
- 發現（含量化證據與來源）
- 為什麼現在值得做／時間窗口
- 建議切角（至少 2 個不同角度）與最佳發文時間
- 風險或待確認

第一波資料已經充足、沒有值得深挖的題目時，至少仍要啟動 3 位深挖研究員處理候選熱門前幾名。

### 第三波：整合與寫作

1. **總編輯**（1 位）→ `tmp/TODAY/editor_brief.md`
   - 讀完第一、二波所有檔案，輸出：①跨檔重複話題的合併清單（保留各來源的證據）；②「這週先做」前 5 名與排序理由；③候選熱門依爆紅可能性排序；④來源之間的衝突清單（標待確認）；⑤覆蓋度檢查：各國家／地區、各內容類型的話題數，缺口要寫出來；⑥對照 `reports/researched.json` 的重複清單與 `reports/watchlist.json` 的待追蹤項目：沒有明顯新進展的重複話題要剔除或降為一行帶過，讓新話題佔多數，並確認所有 `watching`／`overdue` 追蹤項目都有更新或註明狀態。
   - 不加入研究檔裡沒有的事實。
2. **圖文作家**（1 位，總編輯完成後）→ `reports/travel_topics_TODAY.html`
   - 依 `editor_brief.md` 和各研究檔整合成一個 HTML 檔，跨檔案重複的話題合併成一張卡。不加入研究檔裡沒有的事實。
   - **版面與 CSS 完全沿用 `reports/` 裡最新一份報告**：區塊順序、卡片樣式、深色模式、手機寬度單欄都照舊。區塊順序是：這週先做 → 檔期行事曆 → ⭐候選熱門 → 熱門 → 趨勢 → 週期 → 方法與限制。
   - 候選熱門每則要有：爆紅可能性（高／中高／中）、為何會紅、建議切角、最佳發文時間。
   - 跟前一份報告比較，在新出現或明顯升溫的話題上標「NEW」或「↑」。
   - `<head>` 必須有 `<title>旅遊話題洞察 TODAY</title>` 和 `<meta name="description" content="一句話總結今天最重要的 2–3 個題目">`，首頁列表會用到這兩個欄位。
   - 「方法與限制」要如實列出：各來源實際查詢數量、查不到或回傳 0 筆的項目、地區覆蓋缺口、來源衝突。
   - 圖片外連，加上 `loading="lazy" referrerpolicy="no-referrer"`，並設 onerror 讓失效的圖片變成色塊佔位。
   - 完成後執行 `python3 scripts/check_report.py reports/travel_topics_TODAY.html --watchlist reports/watchlist.json --check-images` 一次驗證中繼資料、頁內錨點、卡片數一致、待追蹤覆蓋與所有圖片網址（取代逐一手動 `curl`）；失效的圖片換掉或移除，必要時修到 0 error。

## 收尾

1. 更新 `reports/researched.json`：把今天報告裡候選熱門、熱門、趨勢、週期的每則新話題附加到 `topics` 尾端（`title` 用卡片標題，`description` 50 字內，`date` 填 TODAY）。清單裡已有的話題不重複新增。保持合法 JSON、UTF-8、不轉義中文。
2. 更新 `reports/watchlist.json`：把已有定論的項目標為 `resolved` 並更新 `latest_note`／`last_checked`；仍待觀察或逾期未公告者維持 `watching`／`overdue`；補入本期「有結果就要更新」的新追蹤項目。保持合法 JSON、UTF-8、不轉義中文。
3. 執行 `python3 scripts/build_index.py`（會自動為報告掛載 `assets/workbench.css`／`assets/workbench.js`、更新 `reports/assets/manifest.js` 並重建根目錄 `index.html`），再跑 `python3 scripts/check_report.py reports/travel_topics_TODAY.html --watchlist reports/watchlist.json` 確認 exit 0。
4. 確認 `git status` 只有 `reports/travel_topics_TODAY.html`、`reports/researched.json`、`reports/watchlist.json`、`reports/assets/manifest.js` 和 `index.html` 有變更，而且沒有任何憑證或 `tmp/` 檔案。
5. `git add reports/travel_topics_TODAY.html reports/researched.json reports/watchlist.json reports/assets/manifest.js index.html`，commit 訊息寫 `report: TODAY`，push 到 `main`。
6. 最後回覆五行內的摘要：今天的前三名題目、各區塊的話題數、缺漏的資料來源。
