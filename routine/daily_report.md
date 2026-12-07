# 每日旅遊話題洞察報告：routine 執行說明

給 Claude routine 讀的任務說明。routine 的 prompt 只要寫「依照 routine/daily_report.md 執行」。

## 基本設定

- 服務對象：台灣旅遊社群 @chictrip.tw 的創作者。核心定位為**面向台灣人的日本旅遊圖文**——日本為主戰場（不設佔比上限，深挖剛需與 IP／生活攻略），台灣國旅與韓、泰、越、港澳、歐洲採高門檻機會制（有強剛需、突發危機或破圈爆點才收錄，不為湊國家數灌水）。
- 日期一律用台灣時間（`TZ=Asia/Taipei date +%F`）。以下 `TODAY` 是今天，「下週」是今天之後的下一個週一到週日，「下月」是下一個日曆月。
- 研究過程的原始資料放在 `tmp/TODAY/`（已在 .gitignore，不 commit）。
- 只 commit `reports/travel_topics_TODAY.html`、`reports/researched.json`、`reports/watchlist.json`、`reports/assets/manifest.js` 和 `index.html`，直接 push 到 `main`，不要開 `claude/` 分支或 PR。
- `reports/researched.json` 是研究過的話題清單（`topics` 陣列，每則有 `title`、50 字內的 `description`、首次研究的 `date`）。產出報告時盡量減少與清單重複的話題。
- `reports/watchlist.json` 是跨期「待追蹤雷達」清單（`items` 陣列，含 `id`、`topic`、`region`、`check_question`、`expected_date`、選填 `check_after` [`"YYYY-MM-DD"`]、`status` [`"watching"`｜`"resolved"`｜`"overdue"`]、`last_checked`、`latest_note`、`source_report`）。第一波啟動前先讀取所有 `watching`（且未設 `check_after` 或 `check_after <= TODAY`）與 `overdue` 項目，交給對應研究員補查，避免跨期漏追。
- 不要修改 `.claude/skills/`、`scripts/`、`.github/`、`routine/`。

## 資料來源與規範（skills）

都在 `.claude/skills/`，用法看各自的 SKILL.md。其中 7 個資料來源腳本在專案根目錄執行 `uv run --project .claude/skills .claude/skills/<name>/scripts/<name>.py ...`（YouTube 是 `youtube/scripts/yt.py`）。各資料源 skill 已直接回傳 `image_url`（優先直接採用，減少手動抓頁），並可加 `--compact` 輸出單行 JSON 節省 token。

- **選題與命名規範（`.claude/skills/editorial/SKILL.md`）**：所有研究員、總編輯與圖文作家**必讀**。規範 `@chictrip.tw` 團隊的大／中／小三級分類、日本優先／非日本高門檻機會制配置、`[鉤子]｜/！[攻略模組]` 話題命名慣例、單卡單主軸紅線，以及 7 大選題規則（含硬核事實查證 4 問與 Watchlist 保守結案）與卡片標記（`.tag.tier` 與 `.rules`）。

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
- 每則話題都要寫：類別、**選題級別（大／中／小）**、適用時段、**隱性選題規則訊號／警訊**（依 `.claude/skills/editorial/SKILL.md`）、一句洞察、量化證據、來源。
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
   - **必跑低配額固定頻道掃描**：先用 `yt.py uploads --from routine/yt_channels.json --since <14天前> --max 10 --compact` 搭配 `yt.py stats --from -` 與 `yt.py channels --from -` 一次掌握 30 個核心旅日／跨區頻道的最新發片與爆量黑馬（不扣 search 100 配額！）。
   - search 配額最多 14 次，以日本（自由行、季節、退稅／交通／雪況／IP）為主力，搭配當週高熱度或剛需的台／韓／泰／越／港澳／歐關鍵字（不必每個冷門地區硬湊配額）。
   - 指標：觀看數、發布天數內的日均觀看、頻道訂閱規模對比（找出「小頻道爆量」的影片）；排除 0–2 留言疑似投放或農場片。
   - 挑 3–5 支高觀看影片抓 comments，整理觀眾真正在問什麼（需求缺口與法規／避坑盲區）。
3. **日本媒體分析師** → `tmp/TODAY/w1_jp_media.md`
   - 步步日本優先用 `bubujp rising`（自動比對 last7days 與 last30days，算出 7d/30d 比值與 `acceleration` 加速倍數，必要時再補查其他 popular 區間）；MATCHA 用 news／feed／home 與 `matcha sitemap --search` 看台灣讀者近期在看什麼；Funliday sitemap 找近期更新與新文章。
4. **日本新聞稿分析師** → `tmp/TODAY/w1_prtimes.md`
   - PR TIMES 至少 10 組關鍵字（開幕、限定、期間限定、聯名、新幹線、樂園、溫泉、機場、咖啡、甜點、燈飾、祭典等；高量詞可用 `prtimes --title-only` 聚焦標題命中），找下週到下月的新設施、活動、限定商品。
   - 對每一項用 `bubujp posts --search` 與 `matcha sitemap --search` 確認台灣媒體是否已報導，輸出「已報導／未報導」對照表（註明查過哪些媒體）。
5. **行銷企劃（檔期、制度與匯率）** → `tmp/TODAY/w1_calendar.md`
   - WebSearch／WebFetch：檔期行事曆（台灣連假／離島與雙鐵搶票、購物節、日本與重點市場節日／季節活動、紅葉／花季／雪況預測、旅展、航空促銷與燃油費變動）、新航線與航空合併、日本 A 軌硬核制度（入境卡 ED Card、退稅／住宿稅、ETC／周遊券改制、天災停駛退票、資安停業）。
   - **必附台銀主要旅遊幣別匯率快照與換匯策略**（以 JPY 為主，輔以 KRW、THB、EUR、HKD、VND，標明查詢日期與掛牌基準）。
   - 候選話題要附公布日期；制度與設施異動必須依 `editorial`「硬核事實查證 4 問」核對官網或主流媒體，來源衝突時兩邊都寫並標「待確認」。
6. **行銷企劃（非日本市場高門檻雷達）** → `tmp/TODAY/w1_nonjp.md`
   - WebSearch／WebFetch：掃描台灣國旅、韓國、泰國、越南、港澳、歐洲近兩週的**高剛需、突發危機、重大制度／管制或破圈爆點**（如罷工、國葬封路、簽證免簽變更、機場異動、跨年煙火、離島搶票、頂級 IP 海外首店、貴賓室與跨國刷卡改制）。
   - **高門檻機會制**：不強制每個地區湊滿固定篇數；當週沒有強題的地區直接註明「本週無高剛需／破圈題」即可，把版面與深挖力氣留給日本主戰場與真正必看的非日大題。
7. **搜尋引擎分析師** → `tmp/TODAY/w1_search.md`
   - 用 `brave` skill 的 news（`--freshness pw`／`pm`）與 web（`--since` 限近兩週）搜尋，以日本（繁中＋日文原名 `--country JP --lang jp` 查在地一手資訊與危機／休場／資安／改制）為主力，並補查當週有強訊號之台／韓／泰／越／港澳／歐事件與全部到期 watchlist 項目。
   - 指標：同一話題被多少不同網站報導、發布時間集中在哪幾天（近期爆量）、台灣媒體與在地媒體的報導落差（在地已有、台灣少見 = 候選熱門線索）。
   - 用 `site:` 或排除運算子比對官方網站與主流媒體，確認制度、事件、開幕日期等事實；要如實標註結果是 Brave 排序後的樣本，不是完整清單。

### 第二波：深挖（3–6 位，平行）

第一波全部回報後，由主 agent 讀完七份檔案，**自己整理出「值得深挖的題目清單」**，依下列標準挑 6–10 個題目，再分給 3–6 位深挖研究員（一位可負責 2 個相關題目）：

- `reports/watchlist.json` 中狀態為 `watching` 或 `overdue`、且第一波仍未查到確切進度的追蹤項目；
- 第一波裡多個來源都提到、但證據還薄的題目；
- 第一波「我沒查到但值得追的線索」；
- 候選熱門裡爆紅可能性高、但缺少切角或最佳時機的題目；
- 為了內容豐富度補位：確保日本同時涵蓋 **A 軌（天災雪場／交通自駕／入境稅費／資安／省錢）** 與 **B 軌（S 級 IP／季節體驗／購物美食）**，涵蓋至少 4 種內容類型，且不漏掉非日本地區的突發大剛需。

深挖研究員的任務：對自己的題目做交叉驗證與延伸——換不同關鍵字與來源再查、找去年同期的對照、抓留言或討論串看真實需求、找出台灣創作者尚未做過的切角、確認時間窗口。YouTube search 每位最多 3 次（全 routine 合計仍不得超過 40 次，第一波已用的要扣掉）。輸出到 `tmp/TODAY/w2_<題目簡稱>.md`，每個題目一節：
- 發現（含量化證據與來源）
- 為什麼現在值得做／時間窗口
- 建議切角（至少 2 個不同角度）與最佳發文時間
- 風險或待確認

第一波資料已經充足、沒有值得深挖的題目時，至少仍要啟動 3 位深挖研究員處理候選熱門前幾名。

### 第三波：整合與寫作

1. **總編輯**（1 位）→ `tmp/TODAY/editor_brief.md`
   - 開始前必讀 `.claude/skills/editorial/SKILL.md`。讀完第一、二波所有檔案，輸出：①跨檔重複話題的合併清單（保留各來源的證據）；②「這週先做」前 5 名與排序理由（納入硬期限 × 需求證據 × 繁中缺口 × `editorial` 隱性規則，兼顧 A 軌硬核剛需與 B 軌 S 級 IP／高互動攻略，並遵守季節同質題配額上限）；③候選熱門依爆紅可能性排序，強制遵守**單卡單主軸（禁止把 3–4 個無關話題用 `＋` 拼成大雜燴卡）**，為每張卡片定案符合團隊命名慣例的標題（`[鉤子]｜/！[攻略模組]`，具旅遊 App 行程綁定視角）、**大／中／小級別**與**隱性規則標籤**；④來源衝突與「硬核事實查證 4 問」核實清單（標待確認）；⑤題材雙軌檢核：日本不設佔比上限（檢核大／中／小與 A/B 軌是否均衡），非日本僅留高門檻強題；⑥對照 `reports/researched.json` 與 `reports/watchlist.json`：無明顯新進展的舊題剔除或一行帶過，所有到期 `watching`／`overdue` 追蹤項必須更新狀態，未定案項採保守結案並補 `check_after`。
   - 不加入研究檔裡沒有的事實。
2. **圖文作家**（1 位，總編輯完成後）→ `reports/travel_topics_TODAY.html`
   - 依 `editor_brief.md`、`.claude/skills/editorial/SKILL.md` 和各研究檔整合成一個 HTML 檔，跨檔案重複的話題合併成一張卡（但不把無關話題硬拼在同一張卡）。不加入研究檔裡沒有的事實。
   - **標題與選題標記強制檢核**：每張卡片的 `<h3>` 與 `#now ol.top` 標題都須符合 `editorial` skill 的團隊命名慣例與單卡單主軸原則（禁止平淡新聞原標與 `>= 3` 個 `＋` 的拼盤標）；每張卡片必含 1 個級別標籤（`<span class="tag tier tier-l|m|s">大題|中題|小題</span>`）與 `<div class="rules">` 隱性選題規則標籤（正向 `.tag.rule` 1–3 個，觸發風險時加 `.tag.rule-warn`）。
   - **版面、CSS 與互動工作台外掛直接內嵌（沿用 `reports/` 裡最新一份報告）**：區塊順序、卡片樣式、深色模式（`prefers-color-scheme: dark`／`data-theme`）、手機寬度單欄都照舊（並納入 `.tag.tier-*` 與 `.rules` 基礎樣式）；HTML 必須**直接寫入** 3 個標準外掛標籤——`<head>` 內放 `<link rel="stylesheet" href="assets/workbench.css">`，`</body>` 前放 `<script src="assets/manifest.js"></script>` 與 `<script src="assets/workbench.js" defer></script>`（`build_index.py` 對報告 HTML 嚴格唯讀，不再回寫外掛，寫完即可直接通過 `check_report.py`）。區塊順序是：這週先做 → 檔期行事曆（含台銀主要幣別匯率快照表） → ⭐候選熱門 → 熱門 → 趨勢 → 週期 → 方法與限制。
   - 候選熱門每則要有：爆紅可能性（高／中高／中）、為何會紅、建議切角、最佳發文時間。
   - 跟前一份報告比較，每張卡片都須加上標準狀態標籤 CSS class：新出現標 `<span class="tag new">NEW</span>`、明顯升溫標 `<span class="tag up">↑ 升溫</span>`、跨期追蹤延續標 `<span class="tag cont">延續</span>`。
   - `<head>` 必須有 `<title>旅遊話題洞察 TODAY</title>` 和 `<meta name="description" content="一句話總結今天最重要的 2–3 個題目">`，首頁列表會用到這兩個欄位。
   - 「方法與限制」要如實列出：各來源實際查詢數量、查不到或回傳 0 筆的項目、本期各地區收錄分佈（說明非日本市場採高門檻機會制，無強題地區不硬湊）、來源衝突與硬核查證 4 問修正紀錄。
   - 圖片外連，加上 `loading="lazy" referrerpolicy="no-referrer"`，並設 onerror 讓失效的圖片變成色塊佔位。
   - 完成後執行 `python3 scripts/check_report.py reports/travel_topics_TODAY.html --watchlist reports/watchlist.json --check-images` 一次驗證中繼資料、外掛 3 標籤、頁內錨點、卡片數一致、編輯護欄（`.tag.tier`／`.rules`／狀態標籤）、待追蹤覆蓋與所有圖片網址（取代逐一手動 `curl`）；失效的圖片換掉或移除，修到 0 error、0 warning。

## 收尾

1. 更新 `reports/researched.json`：把今天報告裡候選熱門、熱門、趨勢、週期的每則新話題附加到 `topics` 尾端（`title` 用卡片標題，`description` 50 字內，`date` 填 TODAY）。清單裡已有的話題不重複新增。保持合法 JSON、UTF-8、不轉義中文。
2. 更新 `reports/watchlist.json`：把已有定論的項目標為 `resolved` 並更新 `latest_note`／`last_checked`；促銷未結束或官方細則未公告者保守維持 `watching`／`overdue`（遠期追蹤項可補 `check_after: "YYYY-MM-DD"`）；補入本期「有結果就要更新」的新追蹤項目。保持合法 JSON、UTF-8、不轉義中文。
3. 執行 `python3 scripts/build_index.py`（以唯讀方式驗證所有報告已內嵌 `assets/workbench.css`／`assets/manifest.js`／`assets/workbench.js`，更新 `reports/assets/manifest.js` 並重建根目錄 `index.html`），再跑 `python3 scripts/check_report.py reports/travel_topics_TODAY.html --watchlist reports/watchlist.json` 確認 exit 0（0 error、0 warning）。
4. 確認 `git status` 只有 `reports/travel_topics_TODAY.html`、`reports/researched.json`、`reports/watchlist.json`、`reports/assets/manifest.js` 和 `index.html` 有變更，而且沒有任何憑證或 `tmp/` 檔案。
5. `git add reports/travel_topics_TODAY.html reports/researched.json reports/watchlist.json reports/assets/manifest.js index.html`，commit 訊息寫 `report: TODAY`，push 到 `main`。
6. 最後回覆五行內的摘要：今天的前三名題目、各區塊的話題數、缺漏的資料來源。
