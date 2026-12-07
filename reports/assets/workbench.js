/* MediaTopicExplorer — Progressive Enhancement Workbench JS
   Zero dependencies. Works over both file:// and http(s)://.
   Automatically enhances any existing reports/travel_topics_YYYY-MM-DD.html DOM. */

(function () {
  "use strict";
  if (window.__WB_INITIALIZED__) return;
  window.__WB_INITIALIZED__ = true;

  const THEME_KEY = "mte_theme";
  const REPORT_DATE = (document.title.match(/\d{4}-\d{2}-\d{2}/) || ["unknown"])[0];
  const SHORTLIST_KEY = "mte_shortlist_" + REPORT_DATE;
  const DISMISSED_KEY = "mte_dismissed_" + REPORT_DATE;
  const VIEW_KEY = "mte_view_mode";
  const FORMATS = ["Reels 短影音", "IG 圖文輪播", "限動快訊", "YouTube 長片"];

  const JP_SUBREGIONS = [
    { id: "jp-all", label: "日本全部" },
    { id: "tokyo", label: "東京・關東", re: /東京|台場|橫濱|横浜|丸之內|丸の内|品川|渋谷|澀谷|新宿|淺草|浅草|千葉|幕張|埼玉|川越|秩父|富士山|鎌倉|箱根|關東|関東|羽田|成田|晴空塔|麻布台|八重洲|代代木|濱離宮|皇居/ },
    { id: "kansai", label: "大阪・京都・關西", re: /大阪|京都|神戶|神戸|嵐山|宇治|關西|関西|奈良|近鐵|萬博|USJ|梅田|心齋橋|道頓堀|嵯峨野|京瓷/ },
    { id: "hokkaido", label: "北海道", re: /北海道|札幌|小樽|釧路|函館|富良野|新千歲|新千歳|ニセコ|Niseko|雪祭|洞爺|旭川/ },
    { id: "okinawa", label: "沖繩", re: /沖繩|沖縄|那霸|那覇|首里城|石垣|宮古/ },
    { id: "tohoku", label: "東北・北陸・中部", re: /東北|山形|米澤|仙台|銀山|青森|秋田|北陸|金澤|白川鄉|名古屋|靜岡|静岡|長野|白馬|輕井澤|河口湖|高山|立山|越前/ },
    { id: "kyushu", label: "九州・西日本", re: /九州|福岡|北九州|宮崎|高千穗|鹿兒島|熊本|長崎|豪斯登堡|別府|由布院|下關|山口|長門|廣島|四國|山陰|岡山/ },
    { id: "jp-national", label: "全國制度・購物", re: /退稅|免稅|住宿稅|自駕|伴手禮|新幹線|暖冬|滑雪|Suica|訪日|吉伊卡哇|星巴克|日銀|日圓|楓|紅葉|銀杏|初詣|福袋/ },
  ];

  const MARKETS = [
    { id: "all", label: "全部" },
    { id: "jp", label: "🇯🇵 日本", re: /日本|東京|大阪|京都|關西|北海道|沖繩|九州|東北|橫濱|羽田|富士山|小樽|長門|秩父|淺草|近鐵|北陸|山形/ },
    { id: "kr", label: "🇰🇷 韓國", re: /韓國|首爾|釜山|濟州|大邱|江原道|韓元|韓圜|K-ETA|KORAIL|仁川/ },
    { id: "tw", label: "🇹🇼 台灣國旅", re: /台灣|國旅|台北|高雄|台中|阿里山|台鐵|合歡山|太魯閣|國道|草嶺/ },
    { id: "th", label: "🇹🇭 泰國", re: /泰國|曼谷|清邁|芭達雅|鄭王廟|普吉/ },
    { id: "vn", label: "🇻🇳 越南", re: /越南|峴港|會安|河內|胡志明|北越|富國島/ },
    { id: "hkmo", label: "🇭🇰 港澳", re: /香港|澳門|維港|港迪|皇岗|深圳|灣區/ },
    { id: "eu", label: "🇪🇺 歐洲", re: /歐洲|倫敦|巴黎|布拉格|維也納|德國|義大利|西班牙|比利時|荷蘭|阿爾卑斯|ETIAS|EES/ },
  ];

  function loadJSON(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch {
      return fallback;
    }
  }
  function saveJSON(key, val) {
    try {
      localStorage.setItem(key, JSON.stringify(val));
    } catch {}
  }

  let toastTimer = null;
  function toast(msg) {
    let el = document.querySelector(".wb-toast");
    if (!el) {
      el = document.createElement("div");
      el.className = "wb-toast";
      document.body.appendChild(el);
    }
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), 2200);
  }

  function applyTheme(theme) {
    const root = document.documentElement;
    if (theme === "dark" || theme === "light") {
      root.setAttribute("data-theme", theme);
      saveJSON(THEME_KEY, theme);
    } else {
      root.removeAttribute("data-theme");
    }
    const btn = document.getElementById("wb-theme-btn");
    if (btn) {
      const isDark =
        root.getAttribute("data-theme") === "dark" ||
        (!root.getAttribute("data-theme") && window.matchMedia("(prefers-color-scheme: dark)").matches);
      btn.textContent = isDark ? "☀️ 亮色" : "🌙 暗色";
    }
  }

  function toggleTheme() {
    const root = document.documentElement;
    const isDark =
      root.getAttribute("data-theme") === "dark" ||
      (!root.getAttribute("data-theme") && window.matchMedia("(prefers-color-scheme: dark)").matches);
    applyTheme(isDark ? "light" : "dark");
  }

  function classifyCard(el) {
    const title = (el.querySelector("h3")?.textContent || "").trim();
    const destTag = (el.querySelector(".tag.dest")?.textContent || "").trim();
    const allTags = Array.from(el.querySelectorAll(".tag")).map((t) => t.textContent.trim()).join(" ");
    const fullText = el.textContent || "";
    const regionSource = destTag + " " + title;

    const markets = [];
    MARKETS.slice(1).forEach((m) => {
      if (m.re.test(regionSource)) markets.push(m.id);
    });
    if (!markets.length) markets.push("jp");

    const jpSubs = [];
    if (markets.includes("jp")) {
      JP_SUBREGIONS.slice(1, -1).forEach((s) => {
        if (s.re.test(regionSource)) jpSubs.push(s.id);
      });
      if (!jpSubs.length || JP_SUBREGIONS[JP_SUBREGIONS.length - 1].re.test(regionSource)) {
        jpSubs.push("jp-national");
      }
    }

    let status = "cont";
    if (el.querySelector(".tag.new")) status = "new";
    else if (el.querySelector(".tag.up")) status = "up";

    let tier = "";
    let tierLabel = "";
    const tierEl = el.querySelector(".tag.tier");
    if (tierEl) {
      tierLabel = tierEl.textContent.trim();
      if (tierEl.classList.contains("tier-l")) tier = "l";
      else if (tierEl.classList.contains("tier-m")) tier = "m";
      else if (tierEl.classList.contains("tier-s")) tier = "s";
    }

    const rules = Array.from(el.querySelectorAll(".tag.rule")).map((t) => t.textContent.trim()).filter(Boolean);
    const ruleWarns = Array.from(el.querySelectorAll(".tag.rule-warn")).map((t) => t.textContent.trim()).filter(Boolean);

    let level = "";
    if (el.querySelector(".lv-h")) level = "h";
    else if (el.querySelector(".lv-mh")) level = "mh";
    else if (el.querySelector(".lv-m")) level = "m";

    const timing = [];
    if (/本週/.test(allTags)) timing.push("this-week");
    if (/下週/.test(allTags)) timing.push("next-week");

    const factCheck = /已更正|誤傳|破解|其實是|先別|不是軌道/.test(fullText);

    // Extract best publish time & angle for shortlist export
    let bestTime = "";
    let angle = "";
    el.querySelectorAll("dl dt").forEach((dt) => {
      const k = dt.textContent.trim();
      const dd = dt.nextElementSibling;
      if (!dd) return;
      if (k.includes("最佳發文")) bestTime = dd.textContent.trim();
      if (k.includes("建議切角")) angle = dd.textContent.trim();
    });

    const insight = (el.querySelector(".insight")?.textContent || "").trim();
    const sources = Array.from(el.querySelectorAll(".src a")).map((a) => ({
      name: a.textContent.trim(),
      url: a.href,
    }));

    return {
      id: el.id || "card-" + Math.random().toString(36).slice(2, 7),
      el,
      title,
      destTag,
      markets,
      jpSubs,
      status,
      tier,
      tierLabel,
      rules,
      ruleWarns,
      level,
      timing,
      factCheck,
      bestTime,
      angle,
      insight,
      sources,
      warnings: [],
      corrections: [],
      searchText: fullText.toLowerCase(),
    };
  }

  function enhanceCardDOM(card) {
    const el = card.el;
    const body = el.querySelector(".body");
    if (!body) return;

    // 1. Parse ul.stats into semantic callouts (已更正 / 待確認 / 資料等級)
    const statsList = el.querySelector("ul.stats");
    let gradeText = "";
    if (statsList) {
      const items = Array.from(statsList.querySelectorAll("li"));
      const calloutWrap = document.createDocumentFragment();
      items.forEach((li) => {
        const txt = li.textContent.trim();
        if (txt.startsWith("資料等級：")) {
          gradeText = txt.replace(/^資料等級：/, "").trim();
          li.remove();
        } else if (txt.startsWith("已更正：")) {
          const val = txt.replace(/^已更正：/, "").trim();
          card.corrections.push(val);
          const box = document.createElement("p");
          box.className = "wb-callout fix";
          box.innerHTML = "<strong>⚡ 事實更正</strong><span></span>";
          box.querySelector("span").textContent = val;
          calloutWrap.appendChild(box);
          li.remove();
        } else if (txt.startsWith("待確認：")) {
          const val = txt.replace(/^待確認：/, "").trim();
          card.warnings.push(val);
          const box = document.createElement("p");
          box.className = "wb-callout warn";
          box.innerHTML = "<strong>⚠️ 待確認</strong><span></span>";
          box.querySelector("span").textContent = val;
          calloutWrap.appendChild(box);
          li.remove();
        } else if (txt.startsWith("相對 ") && /報告：/.test(txt)) {
          // Redundant with NEW / ↑ tag unless it has parenthetical context
          if (!txt.includes("（")) li.remove();
        }
      });
      statsList.parentNode.insertBefore(calloutWrap, statsList);
      if (!statsList.children.length) statsList.style.display = "none";
    }

    // 2. Beautify placeholder media when no <img> exists
    const media = el.querySelector(".media");
    if (media && !media.querySelector("img")) {
      media.classList.add("wb-no-img");
      const m0 = card.markets[0];
      const regClass =
        m0 === "jp" ? "wb-reg-jp"
        : m0 === "kr" ? "wb-reg-kr"
        : m0 === "tw" ? "wb-reg-tw"
        : m0 === "eu" ? "wb-reg-eu"
        : m0 === "hkmo" ? "wb-reg-hk"
        : "wb-reg-sea";
      media.classList.add(regClass);
      const ph = media.querySelector(".ph");
      if (ph && card.destTag) {
        const sub = document.createElement("small");
        sub.textContent = card.destTag.split("｜")[0];
        ph.appendChild(sub);
      }
    }

    // 3. Inject card toolbar (Grade + Shortlist / Copy / Dismiss)
    const toolbar = document.createElement("div");
    toolbar.className = "wb-card-toolbar";

    const left = document.createElement("div");
    left.className = "wb-card-meta-left";
    const existingRow = body.querySelector(":scope > .row");
    if (existingRow) {
      while (existingRow.firstChild) left.appendChild(existingRow.firstChild);
      existingRow.remove();
    }
    if (gradeText) {
      const g = document.createElement("span");
      g.className = "wb-grade" + (gradeText.includes("單點") ? " single" : "");
      g.textContent = gradeText.replace(/（.*?）/g, "");
      g.title = gradeText;
      left.appendChild(g);
    }

    const right = document.createElement("div");
    right.className = "wb-card-btns";

    const btnAdd = document.createElement("button");
    btnAdd.type = "button";
    btnAdd.className = "wb-mini-btn wb-add-btn";
    btnAdd.dataset.cardId = card.id;
    btnAdd.textContent = "＋ 選題";

    const btnCopy = document.createElement("button");
    btnCopy.type = "button";
    btnCopy.className = "wb-mini-btn";
    btnCopy.textContent = "複製";
    btnCopy.title = "複製此題 Markdown 企劃摘要";
    btnCopy.addEventListener("click", () => copySingleCard(card));

    const btnSkip = document.createElement("button");
    btnSkip.type = "button";
    btnSkip.className = "wb-mini-btn wb-skip-btn";
    btnSkip.dataset.cardId = card.id;
    btnSkip.textContent = "略過";
    btnSkip.title = "淡化標記此題為先不考慮";

    right.append(btnAdd, btnCopy, btnSkip);
    toolbar.append(left, right);
    body.insertBefore(toolbar, body.firstChild);

    // 4. Expand button for compact scan mode
    const expandBtn = document.createElement("button");
    expandBtn.type = "button";
    expandBtn.className = "wb-mini-btn wb-expand-toggle";
    expandBtn.textContent = "展開細節 ▾";
    expandBtn.addEventListener("click", () => {
      const expanded = el.classList.toggle("wb-expanded");
      expandBtn.textContent = expanded ? "收合細節 ▴" : "展開細節 ▾";
    });
    const insightEl = body.querySelector(".insight");
    if (insightEl) insightEl.after(expandBtn);
  }

  function formatCardMarkdown(card, meta) {
    const lines = [`### ${card.title}`];
    if (meta?.format) lines.push(`- **預計形式**：${meta.format}`);
    if (card.tierLabel) lines.push(`- **選題級別**：${card.tierLabel}`);
    if (card.destTag) lines.push(`- **類別與地區**：${card.destTag}`);
    if (card.rules?.length || card.ruleWarns?.length) {
      const mergedRules = [...(card.rules || []), ...(card.ruleWarns || [])].join(" / ");
      lines.push(`- **隱性選題規則**：${mergedRules}`);
    }
    if (card.bestTime) lines.push(`- **最佳發文**：${card.bestTime}`);
    if (card.insight) lines.push(`- **核心洞察**：${card.insight}`);
    if (card.angle) lines.push(`- **建議切角**：${card.angle}`);
    if (card.corrections.length) lines.push(`- **⚡ 事實更正**：${card.corrections.join("；")}`);
    if (card.warnings.length) lines.push(`- **⚠️ 待確認**：${card.warnings.join("；")}`);
    if (meta?.note) lines.push(`- **編輯備註**：${meta.note}`);
    if (card.sources.length) {
      lines.push(`- **來源**：${card.sources.map((s) => `[${s.name}](${s.url})`).join(" / ")}`);
    }
    return lines.join("\n");
  }

  async function copyText(text, okMsg) {
    try {
      await navigator.clipboard.writeText(text);
      toast(okMsg);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
      toast(okMsg);
    }
  }

  function copySingleCard(card) {
    copyText(formatCardMarkdown(card), "已複製單題企劃 Markdown！");
  }

  function buildTopBar() {
    const manifest = window.__REPORT_MANIFEST__ || [];
    const idx = manifest.findIndex((r) => r.date === REPORT_DATE);
    const prev = idx >= 0 && idx + 1 < manifest.length ? manifest[idx + 1] : null;
    const next = idx > 0 ? manifest[idx - 1] : null;
    const indexHref = window.__INDEX_HREF__ || "../index.html";

    const bar = document.createElement("div");
    bar.className = "wb-topbar";
    bar.innerHTML = `
      <div class="wb-topbar-inner">
        <div class="wb-top-left">
          <a class="wb-back" href="${indexHref}">← 情報中心</a>
          <div class="wb-pager">
            ${prev ? `<a href="${prev.href}" title="上一期 ${prev.date}">‹ ${prev.date.slice(5)}</a>` : `<span class="disabled">‹ 上期</span>`}
            ${next ? `<a href="${next.href}" title="下一期 ${next.date}">${next.date.slice(5)} ›</a>` : `<span class="disabled">下期 ›</span>`}
          </div>
        </div>
        <nav class="wb-top-nav" aria-label="章節快速導覽">
          <a class="wb-nav-link" href="#now">這週先做</a>
          <a class="wb-nav-link" href="#calendar">檔期</a>
          <a class="wb-nav-link" href="#wb-filter-anchor">🔍 篩選</a>
          <a class="wb-nav-link" href="#candidates">⭐ 候選</a>
          <a class="wb-nav-link" href="#hot">熱門</a>
          <a class="wb-nav-link" href="#trend">趨勢</a>
          <a class="wb-nav-link" href="#cycle">週期</a>
          <a class="wb-nav-link" href="#method">方法與衝突</a>
        </nav>
        <div class="wb-top-right">
          <button type="button" class="wb-btn" id="wb-view-btn" title="切換完整卡片或精簡掃描模式">☰ 精簡掃描</button>
          <button type="button" class="wb-btn primary" id="wb-open-drawer-top">📋 選題籃 <span class="wb-count-pill" id="wb-top-count">0</span></button>
          <button type="button" class="wb-btn wb-btn-icon" id="wb-theme-btn" title="切換亮色 / 暗色模式">🌙 暗色</button>
        </div>
      </div>
    `;
    document.body.insertBefore(bar, document.body.firstChild);
    document.getElementById("wb-theme-btn").addEventListener("click", toggleTheme);
  }

  function buildExecutiveStrip(cards, applyQuickFilter) {
    const mastWrap = document.querySelector("header.mast .wrap");
    if (!mastWrap) return;

    const total = cards.length;
    const newCount = cards.filter((c) => c.status === "new").length;
    const factCount = cards.filter((c) => c.factCheck).length;
    const jpCards = cards.filter((c) => c.markets.includes("jp"));
    const highCount = cards.filter((c) => c.level === "h").length;

    const jpDist = [
      { id: "tokyo", label: "東京", color: "#b4441c", count: jpCards.filter((c) => c.jpSubs.includes("tokyo")).length },
      { id: "kansai", label: "關西", color: "#d4792a", count: jpCards.filter((c) => c.jpSubs.includes("kansai")).length },
      { id: "hokkaido", label: "北海道", color: "#2d7d69", count: jpCards.filter((c) => c.jpSubs.includes("hokkaido")).length },
      { id: "other", label: "其他/全國", color: "#4e62a8", count: jpCards.filter((c) => !c.jpSubs.some((s) => ["tokyo", "kansai", "hokkaido"].includes(s))).length },
    ];

    const strip = document.createElement("div");
    strip.className = "wb-kpi-strip";
    strip.innerHTML = `
      <div class="wb-kpi clickable" data-qf="jp" title="點擊篩選日本主力話題">
        <span class="wb-kpi-label">🇯🇵 日本主力話題</span>
        <span class="wb-kpi-val">${jpCards.length}<em>/ ${total} 張</em></span>
        <div class="wb-jp-bar">${jpDist
          .filter((d) => d.count > 0)
          .map((d) => `<span style="flex:${d.count};background:${d.color}" title="${d.label} ${d.count} 張"></span>`)
          .join("")}</div>
        <span class="wb-kpi-sub">東京 ${jpDist[0].count}・關西 ${jpDist[1].count}・北海道 ${jpDist[2].count}・其他 ${jpDist[3].count}</span>
      </div>
      <div class="wb-kpi clickable" data-qf="new" title="點擊只看 NEW 全新話題">
        <span class="wb-kpi-label">✨ 本期 NEW 新題</span>
        <span class="wb-kpi-val">${newCount}<em>(${Math.round((newCount / Math.max(total, 1)) * 100)}%)</em></span>
        <span class="wb-kpi-sub">點此一鍵篩選首次上榜題目</span>
      </div>
      <div class="wb-kpi clickable" data-qf="high" title="點擊只看高爆紅候選">
        <span class="wb-kpi-label">🔥 高爆紅候選</span>
        <span class="wb-kpi-val">${highCount}<em>題優先</em></span>
        <span class="wb-kpi-sub">具硬期限＋台日資訊差紅利</span>
      </div>
      <div class="wb-kpi clickable" data-qf="fact" title="點擊只看闢謠／事實更正題">
        <span class="wb-kpi-label">⚡ 闢謠／更正雷達</span>
        <span class="wb-kpi-val">${factCount}<em>題高轉發</em></span>
        <span class="wb-kpi-sub">破除二手誤傳、搶佔權威切角</span>
      </div>
    `;

    strip.querySelectorAll(".wb-kpi[data-qf]").forEach((k) => {
      k.addEventListener("click", () => applyQuickFilter(k.dataset.qf));
    });

    mastWrap.appendChild(strip);
  }

  function enhanceTopSection(cardsById, toggleShortlist) {
    const nowSec = document.getElementById("now");
    if (!nowSec) return;

    // Enhance Top 5 list items with inline title+tag row, quick shortlist & smooth pulse jump
    nowSec.querySelectorAll("ol.top li").forEach((li) => {
      const link = li.querySelector("a[href^='#']");
      if (!link) return;
      const targetId = link.getAttribute("href").slice(1);
      link.addEventListener("click", () => {
        const t = document.getElementById(targetId);
        if (t) {
          t.classList.remove("wb-pulse");
          void t.offsetWidth;
          t.classList.add("wb-pulse");
        }
      });

      if (!link.parentElement.classList.contains("wb-top-title-row")) {
        const titleRow = document.createElement("div");
        titleRow.className = "wb-top-title-row";
        const directTags = Array.from(li.querySelectorAll(":scope > .tag"));
        li.insertBefore(titleRow, link);
        titleRow.appendChild(link);
        directTags.forEach((tag) => titleRow.appendChild(tag));
      }

      const actions = document.createElement("div");
      actions.className = "wb-top-actions";
      if (cardsById[targetId]) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "wb-mini-btn wb-add-btn";
        b.dataset.cardId = targetId;
        b.textContent = "＋ 納入選題籃";
        actions.appendChild(b);
      }
      const jump = document.createElement("a");
      jump.href = "#" + targetId;
      jump.className = "wb-mini-btn";
      jump.style.textDecoration = "none";
      jump.textContent = "看完整卡片 ↓";
      actions.appendChild(jump);
      li.appendChild(actions);
    });

    // Collapse verbose "相對 ... 報告" & "有結果就要更新" watch boxes into clean <details>
    nowSec.querySelectorAll(":scope > .watch").forEach((box) => {
      const h3 = box.querySelector("h3");
      if (!h3) return;
      const heading = h3.textContent.trim();
      if (heading.startsWith("相對 ") || heading.includes("有結果就要更新")) {
        const det = document.createElement("details");
        det.className = "wb-details";
        const sum = document.createElement("summary");
        sum.textContent = heading;
        const body = document.createElement("div");
        body.className = "wb-details-body";
        h3.remove();
        while (box.firstChild) body.appendChild(box.firstChild);
        det.append(sum, body);
        box.replaceWith(det);
      }
    });
  }

  function enhanceCalendar() {
    const calSec = document.getElementById("calendar");
    if (!calSec) return;

    const cats = [
      { id: "all", label: "全部檔期" },
      { id: "sale", label: "🎟️ 搶票・促銷", re: /搶票|促銷|開賣|開訂|截止|早割|早鳥|黑五|旅展|優惠/ },
      { id: "open", label: "✨ 開幕・展覽", re: /開幕|開展|開業|展覽|聯名|購物|開滑|滑雪/ },
      { id: "fest", label: "🎆 節慶・祭典", re: /節慶|祭典|聖誕|跨年|花火|煙火|燈飾|演唱會|文化/ },
      { id: "policy", label: "🚆 交通・制度", re: /交通|制度|天氣|罷工|首航|開航|包機|預算|簽證|免稅/ },
    ];

    const filterRow = document.createElement("div");
    filterRow.className = "wb-cal-filters";
    filterRow.innerHTML = `<span class="wb-filter-label">篩選類別</span>`;

    const mainItems = Array.from(calSec.querySelectorAll(".cal > div:not(.later) li"));
    let activeCat = "all";

    cats.forEach((c) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "wb-chip" + (c.id === "all" ? " active" : "");
      btn.textContent = c.label;
      btn.addEventListener("click", () => {
        activeCat = c.id;
        filterRow.querySelectorAll(".wb-chip").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        mainItems.forEach((li) => {
          const match = activeCat === "all" || c.re.test(li.textContent);
          li.classList.toggle("wb-cal-hidden", !match);
        });
      });
      filterRow.appendChild(btn);
    });

    const firstCal = calSec.querySelector(".cal");
    if (firstCal) firstCal.parentNode.insertBefore(filterRow, firstCal);

    // Upgrade dense .later inline text wall into clean collapsible timeline cards
    const later = calSec.querySelector(".cal .later");
    if (later) {
      const items = Array.from(later.querySelectorAll("ul li"));
      const noteP = later.querySelector("p");
      const titleText = (later.querySelector("b")?.textContent || "後續檔期預告").replace(/：$/, "");

      const det = document.createElement("details");
      det.className = "wb-details";
      const sum = document.createElement("summary");
      sum.textContent = `📅 ${titleText}（共 ${items.length} 項重要時間點）`;
      const body = document.createElement("div");
      body.className = "wb-details-body";

      const ul = document.createElement("ul");
      ul.className = "wb-later-grid";
      items.forEach((li) => {
        const clone = document.createElement("li");
        clone.innerHTML = li.innerHTML;
        ul.appendChild(clone);
      });
      body.appendChild(ul);
      if (noteP) {
        noteP.style.marginTop = "12px";
        body.appendChild(noteP);
      }
      det.append(sum, body);
      later.parentNode.replaceWith(det);
    }
  }

  function enhanceMethodFooter() {
    const footer = document.getElementById("method");
    if (!footer) return;
    const ul = footer.querySelector("ul");
    if (!ul) return;

    const lis = Array.from(ul.querySelectorAll(":scope > li"));
    const grid = document.createElement("div");
    grid.className = "wb-method-grid";

    const sourceItems = [];
    const limitItems = [];
    let conflictItem = null;

    lis.forEach((li) => {
      const head = (li.querySelector("b")?.textContent || "").trim();
      if (head.includes("來源衝突")) {
        conflictItem = li;
      } else if (/YouTube|Brave|PTT|PR TIMES|步步日本|圖片/.test(head)) {
        sourceItems.push(li);
      } else {
        limitItems.push(li);
      }
    });

    // 1. Searchable Conflicts Accordion
    if (conflictItem) {
      const raw = conflictItem.textContent.trim();
      const parts = raw.split(/(?=[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳㉑㉒㉓㉔㉕㉖㉗㉘㉙㉚㉛㉜㉝㉞㉟㊱㊲㊳㊴㊵㊶㊷㊸㊹㊺])/);
      const intro = parts[0].replace(/：$/, "");
      const entries = parts.slice(1).map((s) => s.replace(/；$/, "").trim()).filter(Boolean);

      const det = document.createElement("details");
      det.className = "wb-details";
      const sum = document.createElement("summary");
      sum.textContent = `⚖️ ${intro}（可搜尋檢索 ${entries.length} 項）`;
      const body = document.createElement("div");
      body.className = "wb-details-body";

      const search = document.createElement("input");
      search.type = "search";
      search.className = "wb-conflict-search";
      search.placeholder = "搜尋來源衝突關鍵字（例如：退稅、民泊、清邁、ETIAS…）";

      const list = document.createElement("ul");
      list.className = "wb-conflict-list";
      const entryEls = entries.map((e) => {
        const item = document.createElement("li");
        item.textContent = e;
        list.appendChild(item);
        return item;
      });

      search.addEventListener("input", () => {
        const q = search.value.trim().toLowerCase();
        entryEls.forEach((el) => {
          el.classList.toggle("hidden", !!q && !el.textContent.toLowerCase().includes(q));
        });
      });

      body.append(search, list);
      det.append(sum, body);
      grid.appendChild(det);
    }

    // 2. Data Sources & Quota Accordion
    if (sourceItems.length) {
      const det = document.createElement("details");
      det.className = "wb-details";
      const sum = document.createElement("summary");
      sum.textContent = `📊 資料來源查詢配額與驗圖記錄（${sourceItems.length} 項）`;
      const body = document.createElement("div");
      body.className = "wb-details-body";
      const list = document.createElement("ul");
      sourceItems.forEach((li) => list.appendChild(li));
      body.appendChild(list);
      det.append(sum, body);
      grid.appendChild(det);
    }

    // 3. Limitations & Blocked Sources Accordion
    if (limitItems.length) {
      const det = document.createElement("details");
      det.className = "wb-details";
      const sum = document.createElement("summary");
      sum.textContent = `🚧 官方未公告、搜尋 0 筆與研究限制（${limitItems.length} 項）`;
      const body = document.createElement("div");
      body.className = "wb-details-body";
      const list = document.createElement("ul");
      limitItems.forEach((li) => list.appendChild(li));
      body.appendChild(list);
      det.append(sum, body);
      grid.appendChild(det);
    }

    ul.replaceWith(grid);
  }

  function init() {
    const cardEls = Array.from(document.querySelectorAll("article.card"));
    if (!cardEls.length) return;

    document.body.classList.add("wb-enhanced");
    const savedTheme = loadJSON(THEME_KEY, null);
    if (savedTheme) document.documentElement.setAttribute("data-theme", savedTheme);

    const cards = cardEls.map(classifyCard);
    const cardsById = Object.fromEntries(cards.map((c) => [c.id, c]));
    cards.forEach(enhanceCardDOM);

    // State
    let shortlist = loadJSON(SHORTLIST_KEY, []); // [{id, format, note}]
    let dismissed = new Set(loadJSON(DISMISSED_KEY, []));
    const state = {
      q: "",
      market: "all",
      jpSub: "jp-all",
      status: "all",
      level: "all",
      tier: "all",
      rule: "all",
      timing: "all",
      factOnly: false,
      hideDismissed: false,
    };

    buildTopBar();
    applyTheme(savedTheme);

    // Build Filter Panel before #candidates
    const filterHost = document.getElementById("candidates");
    const panel = document.createElement("div");
    panel.className = "wb-filter-panel";
    panel.id = "wb-filter-anchor";

    const emptyState = document.createElement("div");
    emptyState.className = "wb-empty-state";
    emptyState.innerHTML = `<p>沒有符合目前篩選條件的話題卡片。</p><button type="button" class="wb-btn" id="wb-empty-reset">重設所有篩選</button>`;

    panel.innerHTML = `
      <div class="wb-filter-head">
        <div class="wb-search-wrap">
          <span class="wb-search-ico">🔍</span>
          <input type="search" class="wb-search" id="wb-search-input" placeholder="搜尋標題、景點、切角、數據、來源（例：退稅、羽田、滑雪…）">
          <button type="button" class="wb-search-clear" id="wb-search-clear" aria-label="清除搜尋">✕</button>
        </div>
        <div class="wb-filter-status">
          <span>顯示 <b id="wb-vis-count">${cards.length}</b> / ${cards.length} 張卡片</span>
          <label style="display:inline-flex;align-items:center;gap:4px;cursor:pointer;font-size:12.5px">
            <input type="checkbox" id="wb-hide-dismissed"> 隱藏已略過
          </label>
          <button type="button" class="wb-btn" id="wb-reset-filters">重設篩選</button>
        </div>
      </div>
      <div class="wb-filter-row" id="wb-market-row"><span class="wb-filter-label">主力地區</span></div>
      <div class="wb-filter-row sub-row" id="wb-jpsub-row"><span class="wb-filter-label">日本子區</span></div>
      <div class="wb-filter-row" id="wb-status-row"><span class="wb-filter-label">狀態等級</span></div>
      <div class="wb-filter-row" id="wb-editorial-row"><span class="wb-filter-label">選題規則</span></div>
    `;

    if (filterHost) {
      filterHost.parentNode.insertBefore(panel, filterHost);
      filterHost.parentNode.insertBefore(emptyState, filterHost);
    }

    // Populate Market Chips
    const marketRow = document.getElementById("wb-market-row");
    MARKETS.forEach((m) => {
      const cnt = m.id === "all" ? cards.length : cards.filter((c) => c.markets.includes(m.id)).length;
      if (m.id !== "all" && cnt === 0) return;
      const b = document.createElement("button");
      b.type = "button";
      b.className = "wb-chip" + (m.id === "all" ? " active" : "");
      b.dataset.market = m.id;
      b.innerHTML = `${m.label} <span class="c">${cnt}</span>`;
      b.addEventListener("click", () => {
        state.market = m.id;
        if (m.id !== "jp") state.jpSub = "jp-all";
        renderFilters();
      });
      marketRow.appendChild(b);
    });

    // Populate Japan Sub-Region Chips
    const jpSubRow = document.getElementById("wb-jpsub-row");
    const jpCards = cards.filter((c) => c.markets.includes("jp"));
    JP_SUBREGIONS.forEach((s) => {
      const cnt = s.id === "jp-all" ? jpCards.length : jpCards.filter((c) => c.jpSubs.includes(s.id)).length;
      if (s.id !== "jp-all" && cnt === 0) return;
      const b = document.createElement("button");
      b.type = "button";
      b.className = "wb-chip" + (s.id === "jp-all" ? " active" : "");
      b.dataset.jpsub = s.id;
      b.innerHTML = `${s.label} <span class="c">${cnt}</span>`;
      b.addEventListener("click", () => {
        state.market = "jp";
        state.jpSub = s.id;
        renderFilters();
      });
      jpSubRow.appendChild(b);
    });

    // Populate Status / Level / Fact-Check / Timing Chips
    const statusRow = document.getElementById("wb-status-row");
    const statusDefs = [
      { type: "status", val: "new", label: "✨ NEW 新題", count: cards.filter((c) => c.status === "new").length },
      { type: "status", val: "up", label: "↑ 升溫", count: cards.filter((c) => c.status === "up").length },
      { type: "fact", val: "fact", label: "⚡ 闢謠／更正", count: cards.filter((c) => c.factCheck).length, cls: "fact" },
      { type: "level", val: "h", label: "🔥 爆紅高", count: cards.filter((c) => c.level === "h").length },
      { type: "level", val: "mh", label: "爆紅中高", count: cards.filter((c) => c.level === "mh").length },
      { type: "timing", val: "this-week", label: "⏰ 本週急迫", count: cards.filter((c) => c.timing.includes("this-week")).length },
      { type: "timing", val: "next-week", label: "下週窗口", count: cards.filter((c) => c.timing.includes("next-week")).length },
    ];
    statusDefs.forEach((d) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "wb-chip " + (d.cls || "");
      b.dataset.ftype = d.type;
      b.dataset.fval = d.val;
      b.innerHTML = `${d.label} <span class="c">${d.count}</span>`;
      b.addEventListener("click", () => {
        if (d.type === "fact") state.factOnly = !state.factOnly;
        else state[d.type] = state[d.type] === d.val ? "all" : d.val;
        renderFilters();
      });
      statusRow.appendChild(b);
    });

    // Populate Editorial Tier & Implicit Rule Chips
    const editorialRow = document.getElementById("wb-editorial-row");
    if (editorialRow) {
      const tierDefs = [
        { val: "l", label: "大題" },
        { val: "m", label: "中題" },
        { val: "s", label: "小題" },
      ];
      tierDefs.forEach((td) => {
        const cnt = cards.filter((c) => c.tier === td.val).length;
        if (!cnt) return;
        const b = document.createElement("button");
        b.type = "button";
        b.className = "wb-chip";
        b.dataset.etype = "tier";
        b.dataset.eval = td.val;
        b.innerHTML = `${td.label} <span class="c">${cnt}</span>`;
        b.addEventListener("click", () => {
          state.tier = state.tier === td.val ? "all" : td.val;
          renderFilters();
        });
        editorialRow.appendChild(b);
      });

      const ruleCounts = new Map();
      cards.forEach((c) => {
        c.rules.forEach((r) => ruleCounts.set(r, (ruleCounts.get(r) || 0) + 1));
      });
      Array.from(ruleCounts.entries())
        .sort((a, b) => b[1] - a[1])
        .forEach(([ruleText, cnt]) => {
          const b = document.createElement("button");
          b.type = "button";
          b.className = "wb-chip";
          b.dataset.etype = "rule";
          b.dataset.eval = ruleText;
          b.innerHTML = `${ruleText} <span class="c">${cnt}</span>`;
          b.addEventListener("click", () => {
            state.rule = state.rule === ruleText ? "all" : ruleText;
            renderFilters();
          });
          editorialRow.appendChild(b);
        });

      const warnCnt = cards.filter((c) => c.ruleWarns.length > 0).length;
      if (warnCnt) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "wb-chip fact";
        b.dataset.etype = "rule";
        b.dataset.eval = "__warn__";
        b.innerHTML = `⚠️ 避雷警訊 <span class="c">${warnCnt}</span>`;
        b.addEventListener("click", () => {
          state.rule = state.rule === "__warn__" ? "all" : "__warn__";
          renderFilters();
        });
        editorialRow.appendChild(b);
      }
    }

    const searchInput = document.getElementById("wb-search-input");
    const searchClear = document.getElementById("wb-search-clear");
    searchInput.addEventListener("input", () => {
      state.q = searchInput.value.trim().toLowerCase();
      searchClear.classList.toggle("show", !!state.q);
      renderFilters();
    });
    searchClear.addEventListener("click", () => {
      searchInput.value = "";
      state.q = "";
      searchClear.classList.remove("show");
      renderFilters();
    });

    document.getElementById("wb-hide-dismissed").addEventListener("change", (e) => {
      state.hideDismissed = e.target.checked;
      renderFilters();
    });

    function resetAll() {
      state.q = "";
      state.market = "all";
      state.jpSub = "jp-all";
      state.status = "all";
      state.level = "all";
      state.tier = "all";
      state.rule = "all";
      state.timing = "all";
      state.factOnly = false;
      state.hideDismissed = false;
      searchInput.value = "";
      searchClear.classList.remove("show");
      document.getElementById("wb-hide-dismissed").checked = false;
      renderFilters();
    }
    document.getElementById("wb-reset-filters").addEventListener("click", resetAll);
    document.getElementById("wb-empty-reset").addEventListener("click", resetAll);

    function applyQuickFilter(kind) {
      resetAll();
      if (kind === "jp") state.market = "jp";
      if (kind === "new") state.status = "new";
      if (kind === "high") state.level = "h";
      if (kind === "fact") state.factOnly = true;
      renderFilters();
      panel.scrollIntoView({ behavior: "smooth", block: "start" });
    }

    function renderFilters() {
      // Update chip states
      marketRow.querySelectorAll(".wb-chip").forEach((b) => {
        b.classList.toggle("active", b.dataset.market === state.market);
      });
      jpSubRow.style.display = state.market === "all" || state.market === "jp" ? "flex" : "none";
      jpSubRow.querySelectorAll(".wb-chip").forEach((b) => {
        b.classList.toggle("active", state.market === "jp" && b.dataset.jpsub === state.jpSub);
      });
      statusRow.querySelectorAll(".wb-chip").forEach((b) => {
        const t = b.dataset.ftype;
        const v = b.dataset.fval;
        const on = t === "fact" ? state.factOnly : state[t] === v;
        b.classList.toggle("active", on);
      });
      if (editorialRow) {
        editorialRow.querySelectorAll(".wb-chip").forEach((b) => {
          const t = b.dataset.etype;
          const v = b.dataset.eval;
          const on = t === "tier" ? state.tier === v : state.rule === v;
          b.classList.toggle("active", on);
        });
      }

      let visible = 0;
      const terms = state.q ? state.q.split(/\s+/).filter(Boolean) : [];
      cards.forEach((c) => {
        let ok = true;
        if (state.market !== "all" && !c.markets.includes(state.market)) ok = false;
        if (ok && state.market === "jp" && state.jpSub !== "jp-all" && !c.jpSubs.includes(state.jpSub)) ok = false;
        if (ok && state.status !== "all" && c.status !== state.status) ok = false;
        if (ok && state.level !== "all" && c.level !== state.level) ok = false;
        if (ok && state.tier !== "all" && c.tier !== state.tier) ok = false;
        if (ok && state.rule !== "all") {
          if (state.rule === "__warn__") ok = c.ruleWarns.length > 0;
          else ok = c.rules.includes(state.rule);
        }
        if (ok && state.timing !== "all" && !c.timing.includes(state.timing)) ok = false;
        if (ok && state.factOnly && !c.factCheck) ok = false;
        if (ok && state.hideDismissed && dismissed.has(c.id)) ok = false;
        if (ok && terms.length && !terms.every((t) => c.searchText.includes(t))) ok = false;

        c.el.classList.toggle("wb-hidden", !ok);
        if (ok) visible++;
      });

      document.getElementById("wb-vis-count").textContent = visible;
      emptyState.classList.toggle("show", visible === 0);

      // Hide card sections that have 0 visible cards
      ["candidates", "hot", "trend", "cycle"].forEach((sid) => {
        const sec = document.getElementById(sid);
        if (!sec) return;
        const hasAny = !!sec.querySelector("article.card:not(.wb-hidden)");
        sec.classList.toggle("wb-sec-empty", !hasAny);
      });
    }

    // View mode toggle (Magazine vs Compact Scan)
    const viewBtn = document.getElementById("wb-view-btn");
    function setViewMode(compact) {
      document.body.classList.toggle("wb-compact", compact);
      viewBtn.classList.toggle("active", compact);
      viewBtn.textContent = compact ? "▦ 雜誌卡片" : "☰ 精簡掃描";
      saveJSON(VIEW_KEY, compact ? "compact" : "magazine");
    }
    setViewMode(loadJSON(VIEW_KEY, "magazine") === "compact");
    viewBtn.addEventListener("click", () => setViewMode(!document.body.classList.contains("wb-compact")));

    // Shortlist & Dismiss Management
    function syncCardStates() {
      const slIds = new Set(shortlist.map((s) => s.id));
      cards.forEach((c) => {
        c.el.classList.toggle("wb-shortlisted", slIds.has(c.id));
        c.el.classList.toggle("wb-dismissed", dismissed.has(c.id));
      });
      document.querySelectorAll(".wb-add-btn").forEach((btn) => {
        const on = slIds.has(btn.dataset.cardId);
        btn.classList.toggle("selected", on);
        btn.textContent = on ? "✓ 已入選" : btn.closest("ol.top") ? "＋ 納入選題籃" : "＋ 選題";
      });
      document.querySelectorAll(".wb-skip-btn").forEach((btn) => {
        const on = dismissed.has(btn.dataset.cardId);
        btn.classList.toggle("dismissed", on);
        btn.textContent = on ? "已略過" : "略過";
      });
      document.getElementById("wb-top-count").textContent = shortlist.length;
      const fabCount = document.getElementById("wb-fab-count");
      if (fabCount) fabCount.textContent = shortlist.length;
      renderDrawer();
    }

    function toggleShortlist(id) {
      const idx = shortlist.findIndex((s) => s.id === id);
      if (idx >= 0) {
        shortlist.splice(idx, 1);
        toast("已從選題籃移除");
      } else {
        shortlist.push({ id, format: FORMATS[0], note: "" });
        dismissed.delete(id);
        saveJSON(DISMISSED_KEY, Array.from(dismissed));
        toast("已加入本週選題籃！");
      }
      saveJSON(SHORTLIST_KEY, shortlist);
      syncCardStates();
    }

    function toggleDismiss(id) {
      if (dismissed.has(id)) dismissed.delete(id);
      else dismissed.add(id);
      saveJSON(DISMISSED_KEY, Array.from(dismissed));
      syncCardStates();
      renderFilters();
    }

    // Build Drawer & Floating Action Buttons
    const backdrop = document.createElement("div");
    backdrop.className = "wb-backdrop";
    const drawer = document.createElement("aside");
    drawer.className = "wb-drawer";
    drawer.setAttribute("aria-label", "本週選題籃");
    drawer.innerHTML = `
      <div class="wb-drawer-head">
        <h2>📋 本週選題籃（${REPORT_DATE}）</h2>
        <button type="button" class="wb-btn wb-btn-icon" id="wb-close-drawer">✕</button>
      </div>
      <div class="wb-drawer-body" id="wb-drawer-body"></div>
      <div class="wb-drawer-foot">
        <button type="button" class="wb-btn primary" id="wb-export-copy">📋 複製 Markdown 週排程</button>
        <button type="button" class="wb-btn" id="wb-export-dl">⬇️ 下載 .md</button>
        <button type="button" class="wb-btn" id="wb-export-clear" style="flex:0 0 auto">清空</button>
      </div>
    `;

    const fabStack = document.createElement("div");
    fabStack.className = "wb-fab-stack";
    fabStack.innerHTML = `
      <button type="button" class="wb-fab wb-fab-top" id="wb-back-top">↑ 回頂部</button>
      <button type="button" class="wb-fab" id="wb-fab-drawer">📋 選題籃 <span class="wb-count-pill" id="wb-fab-count">0</span></button>
    `;
    document.body.append(backdrop, drawer, fabStack);

    function openDrawer() {
      backdrop.classList.add("open");
      drawer.classList.add("open");
    }
    function closeDrawer() {
      backdrop.classList.remove("open");
      drawer.classList.remove("open");
    }
    backdrop.addEventListener("click", closeDrawer);
    document.getElementById("wb-close-drawer").addEventListener("click", closeDrawer);
    document.getElementById("wb-open-drawer-top").addEventListener("click", openDrawer);
    document.getElementById("wb-fab-drawer").addEventListener("click", openDrawer);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeDrawer();
    });

    function buildExportMarkdown() {
      const header = `# @chictrip.tw 本週選題排程（${REPORT_DATE}）\n\n共選定 ${shortlist.length} 題：\n`;
      const body = shortlist
        .map((item, i) => {
          const card = cardsById[item.id];
          return card ? `## ${i + 1}. ` + formatCardMarkdown(card, item).replace(/^### /, "") : "";
        })
        .filter(Boolean)
        .join("\n\n---\n\n");
      return header + "\n" + body + "\n";
    }

    document.getElementById("wb-export-copy").addEventListener("click", () => {
      if (!shortlist.length) return toast("選題籃目前是空的");
      copyText(buildExportMarkdown(), `已複製 ${shortlist.length} 題 Markdown 週排程！`);
    });
    document.getElementById("wb-export-dl").addEventListener("click", () => {
      if (!shortlist.length) return toast("選題籃目前是空的");
      const blob = new Blob([buildExportMarkdown()], { type: "text/markdown;charset=utf-8" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `chictrip_shortlist_${REPORT_DATE}.md`;
      a.click();
      URL.revokeObjectURL(a.href);
      toast("已下載 Markdown 企劃檔！");
    });
    document.getElementById("wb-export-clear").addEventListener("click", () => {
      shortlist = [];
      saveJSON(SHORTLIST_KEY, shortlist);
      syncCardStates();
      toast("已清空選題籃");
    });

    function renderDrawer() {
      const container = document.getElementById("wb-drawer-body");
      if (!shortlist.length) {
        container.innerHTML = `<div class="wb-drawer-empty">尚未加入選題。<br>點擊任一卡片右上角「＋ 選題」，即可集中管理本週要拍／要寫的題目，並一鍵匯出給團隊！</div>`;
        return;
      }
      container.innerHTML = "";
      shortlist.forEach((item, idx) => {
        const card = cardsById[item.id];
        if (!card) return;
        const box = document.createElement("div");
        box.className = "wb-sl-item";

        const titleRow = document.createElement("div");
        titleRow.className = "wb-sl-title";
        const a = document.createElement("a");
        a.href = "#" + card.id;
        a.textContent = `${idx + 1}. ${card.title}`;
        a.style.textDecoration = "none";
        a.addEventListener("click", () => closeDrawer());
        const rm = document.createElement("button");
        rm.type = "button";
        rm.className = "wb-mini-btn";
        rm.textContent = "移除";
        rm.addEventListener("click", () => toggleShortlist(item.id));
        titleRow.append(a, rm);

        const meta = document.createElement("div");
        meta.className = "wb-sl-meta";
        meta.textContent = [card.destTag, card.bestTime ? `建議發文：${card.bestTime}` : ""].filter(Boolean).join("｜");

        const fmts = document.createElement("div");
        fmts.className = "wb-sl-formats";
        FORMATS.forEach((f) => {
          const b = document.createElement("button");
          b.type = "button";
          b.className = "wb-mini-btn" + (item.format === f ? " selected" : "");
          b.textContent = f;
          b.addEventListener("click", () => {
            item.format = f;
            saveJSON(SHORTLIST_KEY, shortlist);
            renderDrawer();
          });
          fmts.appendChild(b);
        });

        const note = document.createElement("input");
        note.type = "text";
        note.className = "wb-sl-note";
        note.value = item.note || "";
        note.placeholder = "排程備註（例如：週三 20:00 發、找去年實拍素材…）";
        note.addEventListener("input", () => {
          item.note = note.value;
          saveJSON(SHORTLIST_KEY, shortlist);
        });

        box.append(titleRow, meta, fmts, note);
        container.appendChild(box);
      });
    }

    // Event delegation for shortlist/dismiss buttons
    document.body.addEventListener("click", (e) => {
      const addBtn = e.target.closest(".wb-add-btn");
      if (addBtn) {
        toggleShortlist(addBtn.dataset.cardId);
        return;
      }
      const skipBtn = e.target.closest(".wb-skip-btn");
      if (skipBtn) {
        toggleDismiss(skipBtn.dataset.cardId);
      }
    });

    // Enhance remaining sections
    buildExecutiveStrip(cards, applyQuickFilter);
    enhanceTopSection(cardsById, toggleShortlist);
    enhanceCalendar();
    enhanceMethodFooter();
    syncCardStates();
    renderFilters();

    // Back-to-top + ScrollSpy
    const topBtn = document.getElementById("wb-back-top");
    topBtn.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
    const spySections = ["now", "calendar", "candidates", "hot", "trend", "cycle", "method"]
      .map((id) => document.getElementById(id))
      .filter(Boolean);
    const navLinks = Array.from(document.querySelectorAll(".wb-nav-link"));

    window.addEventListener(
      "scroll",
      () => {
        topBtn.classList.toggle("show", window.scrollY > 420);
        let current = spySections[0]?.id || "";
        const y = window.scrollY + 120;
        for (const s of spySections) {
          if (s.offsetTop <= y && !s.classList.contains("wb-sec-empty")) current = s.id;
        }
        navLinks.forEach((a) => {
          a.classList.toggle("active", a.getAttribute("href") === "#" + current);
        });
      },
      { passive: true }
    );
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
