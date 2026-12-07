#!/usr/bin/env python3
"""Build root index.html and reports/assets/manifest.js (read-only on report HTML).

Usage:
    python3 scripts/build_index.py

Standard library only (Python 3.12+ compatible). Safe for GitHub Pages and file://.

Reads (strictly read-only):
  - reports/travel_topics_YYYY-MM-DD.html (must embed assets/workbench.css, assets/manifest.js, assets/workbench.js)
  - reports/researched.json
  - reports/watchlist.json

Writes / Updates:
  - reports/assets/manifest.js (window.__INDEX_HREF__ + window.__REPORT_MANIFEST__)
  - index.html (3-tab Creator Intelligence Hub)
"""

from __future__ import annotations

from datetime import date
import html
import json
from pathlib import Path
import re
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
REPORTS_DIR = ROOT_DIR / "reports"
ASSETS_DIR = REPORTS_DIR / "assets"
RESEARCHED_PATH = REPORTS_DIR / "researched.json"
WATCHLIST_PATH = REPORTS_DIR / "watchlist.json"
MANIFEST_PATH = ASSETS_DIR / "manifest.js"
INDEX_PATH = ROOT_DIR / "index.html"

REPORT_NAME_RE = re.compile(r"travel_topics_(\d{4}-\d{2}-\d{2})\.html$")
WEEKDAYS = "一二三四五六日"
FACT_CHECK_RE = re.compile(r"已更正|誤傳|破解|其實是|先別|不是軌道")

REQUIRED_WORKBENCH_ASSETS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "assets/workbench.css",
        re.compile(
            r'<link\b(?=[^>]*\brel=["\']stylesheet["\'])(?=[^>]*\bhref=["\']assets/workbench\.css["\'])[^>]*>',
            re.I,
        ),
    ),
    (
        "assets/manifest.js",
        re.compile(r'<script\b[^>]*\bsrc=["\']assets/manifest\.js["\'][^>]*>', re.I),
    ),
    (
        "assets/workbench.js",
        re.compile(r'<script\b[^>]*\bsrc=["\']assets/workbench\.js["\'][^>]*>', re.I),
    ),
)
ARTICLE_CARD_OPEN_RE = re.compile(r'<article\b[^>]*\bclass=["\'][^"\']*\bcard\b[^"\']*["\'][^>]*>', re.I)
ARTICLE_CARD_BLOCK_RE = re.compile(
    r'<article\b[^>]*\bclass=["\'][^"\']*\bcard\b[^"\']*["\'][^>]*>.*?</article>',
    re.I | re.S,
)
TAG_SPAN_CLASS_RE = re.compile(r'<span\b[^>]*\bclass=["\']([^"\']*)["\']', re.I)
TAG_SPAN_FULL_RE = re.compile(
    r'<span\b[^>]*\bclass=["\']([^"\']*)["\'][^>]*>(.*?)</span>',
    re.I | re.S,
)


def _article_has_tag_class(article_html: str, target_cls: str) -> bool:
    """Return True if any <span> in article_html carries both 'tag' and target_cls."""
    for class_attr in TAG_SPAN_CLASS_RE.findall(article_html):
        tokens = class_attr.split()
        if "tag" in tokens and target_cls in tokens:
            return True
    return False


def find_missing_workbench_assets(content: str) -> list[str]:
    """Return list of required workbench assets missing from a report HTML."""
    return [
        asset
        for asset, pattern in REQUIRED_WORKBENCH_ASSETS
        if not pattern.search(content)
    ]


def strip_tags(raw: str) -> str:
    """Remove HTML tags and collapse whitespace."""
    text = re.sub(r"<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def safe_json_for_script(obj: Any) -> str:
    """Serialize JSON safely for embedding inside HTML <script> or .js files."""
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def extract_top_highlights(content: str, limit: int = 3) -> list[dict[str, str]]:
    """Extract Top N items (title, anchor id, status tag, due) from <section id="now">."""
    now_m = re.search(r'<section\s+id="now"[^>]*>(.*?)</section>', content, re.S)
    if not now_m:
        return []
    ol_m = re.search(r'<ol\s+class="top"[^>]*>(.*?)</ol>', now_m.group(1), re.S)
    if not ol_m:
        return []

    highlights: list[dict[str, str]] = []
    for li in re.findall(r"<li>(.*?)</li>", ol_m.group(1), re.S)[:limit]:
        anchor_m = re.search(r'<a\s+href="#([^"]+)"[^>]*>(.*?)</a>', li, re.S)
        if not anchor_m:
            continue
        target_id = anchor_m.group(1).strip()
        title = strip_tags(anchor_m.group(2))
        tag_cls = ""
        tag_text = ""
        for cls_raw, inner in TAG_SPAN_FULL_RE.findall(li):
            tokens = cls_raw.split()
            if "tag" not in tokens:
                continue
            for status_cls in ("new", "up", "cont"):
                if status_cls in tokens:
                    tag_cls = status_cls
                    tag_text = strip_tags(inner)
                    break
            if tag_cls:
                break
        due_m = re.search(r'<span\s+class="due"[^>]*>(.*?)</span>', li, re.S)
        due = strip_tags(due_m.group(1)) if due_m else ""
        highlights.append(
            {
                "id": target_id,
                "title": title,
                "tag_class": tag_cls,
                "tag_text": tag_text,
                "due": due,
            }
        )
    return highlights


def parse_report(path: Path, *, include_highlights: bool = False) -> dict[str, Any]:
    """Parse metadata, section counts, and optional Top-3 highlights from a report."""
    m = REPORT_NAME_RE.search(path.name)
    if not m:
        raise ValueError(f"Unexpected report filename: {path.name}")
    date_str = m.group(1)
    dt = date.fromisoformat(date_str)
    weekday = WEEKDAYS[dt.weekday()]

    content = path.read_text(encoding="utf-8", errors="ignore")
    missing_assets = find_missing_workbench_assets(content)
    if missing_assets:
        raise ValueError(
            f"{path.name}: missing required workbench asset(s): {', '.join(missing_assets)}"
        )

    title_m = re.search(r"<title>(.*?)</title>", content, re.S)
    desc_m = re.search(r'<meta\s+name="description"\s+content="(.*?)"', content, re.S)
    title = html.unescape(title_m.group(1).strip()) if title_m else f"旅遊話題洞察 {date_str}"
    description = html.unescape(desc_m.group(1).strip()) if desc_m else ""

    section_counts: dict[str, int] = {}
    for sid in ("candidates", "hot", "trend", "cycle"):
        sec_m = re.search(rf'<section\s+id="{sid}"[^>]*>(.*?)</section>', content, re.S)
        section_counts[sid] = (
            len(ARTICLE_CARD_OPEN_RE.findall(sec_m.group(1))) if sec_m else 0
        )

    articles = ARTICLE_CARD_BLOCK_RE.findall(content)
    total = len(articles)
    new_count = sum(1 for a in articles if _article_has_tag_class(a, "new"))
    up_count = sum(1 for a in articles if _article_has_tag_class(a, "up"))
    cont_count = sum(1 for a in articles if _article_has_tag_class(a, "cont"))
    fact_count = sum(1 for a in articles if FACT_CHECK_RE.search(strip_tags(a)))

    return {
        "date": date_str,
        "date_label": f"{dt:%Y/%m/%d}（{weekday}）",
        "weekday": weekday,
        "filename": path.name,
        "href": f"reports/{path.name}",
        "title": title,
        "description": description,
        "counts": {
            "total": total,
            "candidates": section_counts["candidates"],
            "hot": section_counts["hot"],
            "trend": section_counts["trend"],
            "cycle": section_counts["cycle"],
            "new_count": new_count,
            "up_count": up_count,
            "cont_count": cont_count,
            "fact_count": fact_count,
        },
        "top_highlights": extract_top_highlights(content, limit=3) if include_highlights else [],
    }


def scan_reports() -> list[dict[str, Any]]:
    """Scan all reports/travel_topics_*.html newest first (strictly read-only)."""
    paths = sorted(
        (p for p in REPORTS_DIR.glob("travel_topics_*.html") if REPORT_NAME_RE.search(p.name)),
        reverse=True,
    )
    reports: list[dict[str, Any]] = []
    errors: list[str] = []
    for i, path in enumerate(paths):
        try:
            reports.append(parse_report(path, include_highlights=(i == 0)))
        except ValueError as exc:
            errors.append(str(exc))
    if errors:
        detail = "\n  - ".join(errors)
        raise ValueError(
            "Cannot build index — report HTML must natively embed workbench assets "
            "(build_index.py is strictly read-only on reports/travel_topics_*.html):\n"
            f"  - {detail}"
        )
    return reports


def write_manifest(reports: list[dict[str, Any]]) -> Path:
    """Write reports/assets/manifest.js with sibling hrefs for prev/next report navigation."""
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    manifest = [
        {"date": r["date"], "href": r["filename"], "title": r["title"]}
        for r in reports
    ]
    manifest_json = safe_json_for_script(manifest)
    js_body = (
        'window.__INDEX_HREF__="../index.html";\n'
        f"window.__REPORT_MANIFEST__={manifest_json};\n"
    )
    MANIFEST_PATH.write_text(js_body, encoding="utf-8")
    return MANIFEST_PATH


def load_researched_topics() -> list[dict[str, str]]:
    """Load historical topics from reports/researched.json."""
    if not RESEARCHED_PATH.exists():
        return []
    raw = json.loads(RESEARCHED_PATH.read_text(encoding="utf-8"))
    topics = raw.get("topics", [])
    return [
        {
            "title": str(t.get("title", "")).strip(),
            "description": str(t.get("description", "")).strip(),
            "date": str(t.get("date", "")).strip(),
        }
        for t in topics
    ]


def load_watchlist(fallback_date: str) -> dict[str, Any]:
    """Load ongoing watchlist items from reports/watchlist.json (strict dict schema)."""
    if not WATCHLIST_PATH.exists():
        return {"updated": fallback_date, "items": []}
    raw = json.loads(WATCHLIST_PATH.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
        raise ValueError(
            f"{WATCHLIST_PATH.relative_to(ROOT_DIR)}: invalid schema — expected JSON object with an 'items' list"
        )
    return {
        "updated": raw.get("updated", fallback_date),
        "items": raw["items"],
    }


def render_hero_highlights(latest: dict[str, Any]) -> str:
    """Render static SSR markup for Top 3 highlights inside the latest report hero card."""
    items = []
    for idx, h in enumerate(latest.get("top_highlights", [])[:3], start=1):
        tag_html = ""
        if h.get("tag_text"):
            cls = html.escape(h.get("tag_class", "new"))
            tag_html = f' <span class="tag {cls}">{html.escape(h["tag_text"])}</span>'
        due_html = (
            f'<span class="hero-hl-due">{html.escape(h["due"])}</span>'
            if h.get("due")
            else ""
        )
        href = f'{html.escape(latest["href"])}#{html.escape(h["id"])}'
        items.append(
            f'<a class="hero-hl-item" href="{href}">'
            f'<span class="hero-hl-num">{idx:02d}</span>'
            f'<span class="hero-hl-main">'
            f'<span class="hero-hl-title">{html.escape(h["title"])}{tag_html}</span>'
            f"{due_html}"
            f"</span>"
            f'<span class="hero-hl-arrow" aria-hidden="true">↗</span>'
            f"</a>"
        )
    return "\n".join(items)


def build_index_html(
    reports: list[dict[str, Any]],
    topics: list[dict[str, str]],
    watchlist: dict[str, Any],
) -> Path:
    """Generate root index.html — 3-tab Creator Intelligence Hub."""
    if not reports:
        raise ValueError("No reports found in reports/")

    latest = reports[0]
    lc = latest["counts"]
    wl_items = watchlist.get("items", [])
    overdue_cnt = sum(1 for item in wl_items if item.get("status") == "overdue")
    watching_cnt = sum(1 for item in wl_items if item.get("status") == "watching")
    resolved_cnt = sum(1 for item in wl_items if item.get("status") == "resolved")

    hub_payload = {
        "latest_date": latest["date"],
        "reports": reports,
        "topics": topics,
        "watchlist": wl_items,
        "watchlist_updated": watchlist.get("updated", latest["date"]),
    }

    overdue_badge = (
        f'<span class="tab-alert" title="需優先補查項目">{overdue_cnt} 補查</span>'
        if overdue_cnt > 0
        else ""
    )

    replacements = {
        "{{REPORT_COUNT}}": str(len(reports)),
        "{{TOPIC_COUNT}}": str(len(topics)),
        "{{WATCHLIST_COUNT}}": str(len(wl_items)),
        "{{OVERDUE_COUNT}}": str(overdue_cnt),
        "{{OVERDUE_BADGE}}": overdue_badge,
        "{{WATCHING_COUNT}}": str(watching_cnt),
        "{{RESOLVED_COUNT}}": str(resolved_cnt),
        "{{LATEST_DATE}}": html.escape(latest["date"]),
        "{{LATEST_DATE_LABEL}}": html.escape(latest["date_label"]),
        "{{LATEST_HREF}}": html.escape(latest["href"]),
        "{{LATEST_TITLE}}": html.escape(latest["title"]),
        "{{LATEST_DESC}}": html.escape(latest["description"]),
        "{{LATEST_TOTAL}}": str(lc["total"]),
        "{{LATEST_CANDIDATES}}": str(lc["candidates"]),
        "{{LATEST_HOT}}": str(lc["hot"]),
        "{{LATEST_TREND}}": str(lc["trend"]),
        "{{LATEST_CYCLE}}": str(lc["cycle"]),
        "{{LATEST_NEW}}": str(lc["new_count"]),
        "{{LATEST_FACT}}": str(lc["fact_count"]),
        "{{HERO_HIGHLIGHTS}}": render_hero_highlights(latest),
        "{{HUB_DATA_JSON}}": safe_json_for_script(hub_payload),
    }

    output = INDEX_TEMPLATE
    for token, val in replacements.items():
        output = output.replace(token, val)

    INDEX_PATH.write_text(output, encoding="utf-8")
    return INDEX_PATH


INDEX_TEMPLATE = r"""<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>@chictrip.tw 選題情報中心</title>
<meta name="description" content="面向台灣人的日本旅遊主力選題情報中心（併收台灣國旅與跨國高門檻話題）：彙整各期週報、歷史話題庫與待追蹤雷達，快速篩選本週題材與避免重複選題。">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+TC:wght@400;500;700&family=Noto+Serif+TC:wght@700;900&display=swap" rel="stylesheet">
<script>
(function(){
  try {
    var raw = localStorage.getItem("mte_theme");
    if (raw) {
      var t = JSON.parse(raw);
      if (t === "dark" || t === "light") document.documentElement.setAttribute("data-theme", t);
    }
  } catch (e) {}
})();
</script>
<style>
:root {
  --bg: #f5f1ea;
  --paper: #fffdf9;
  --ink: #1e1b17;
  --muted: #6b645a;
  --line: #e3dccf;
  --accent: #b4441c;
  --accent-soft: #f6e3d8;
  --wk: #1f6f5c;
  --wk-soft: #dcefe8;
  --mo: #3b4f9a;
  --mo-soft: #e1e6f6;
  --warn-bg: #fdf1ef;
  --warn-border: #e6b4ac;
  --warn-ink: #9d2b1d;
  --fix-bg: #fef7e6;
  --fix-border: #ebd08c;
  --fix-ink: #8a5700;
  --ok-bg: #e7f4ee;
  --ok-border: #9fd1bd;
  --ok-ink: #165947;
  --shadow: 0 6px 24px rgba(30, 27, 23, 0.07);
  --shadow-lg: 0 14px 36px rgba(30, 27, 23, 0.12);
  --glass: rgba(245, 241, 234, 0.92);
}

@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg: #15130f;
    --paper: #1e1b17;
    --ink: #efe9df;
    --muted: #a59d90;
    --line: #35302a;
    --accent: #f08a5d;
    --accent-soft: #3a2419;
    --wk: #7fd1b9;
    --wk-soft: #1d332c;
    --mo: #a9b8f0;
    --mo-soft: #232a44;
    --warn-bg: #361d1b;
    --warn-border: #6e3530;
    --warn-ink: #f7a499;
    --fix-bg: #332914;
    --fix-border: #6e5520;
    --fix-ink: #f3ca6b;
    --ok-bg: #172e26;
    --ok-border: #2c6250;
    --ok-ink: #84d8be;
    --shadow: 0 6px 24px rgba(0, 0, 0, 0.35);
    --shadow-lg: 0 14px 36px rgba(0, 0, 0, 0.5);
    --glass: rgba(21, 19, 15, 0.92);
  }
}

:root[data-theme="dark"] {
  --bg: #15130f;
  --paper: #1e1b17;
  --ink: #efe9df;
  --muted: #a59d90;
  --line: #35302a;
  --accent: #f08a5d;
  --accent-soft: #3a2419;
  --wk: #7fd1b9;
  --wk-soft: #1d332c;
  --mo: #a9b8f0;
  --mo-soft: #232a44;
  --warn-bg: #361d1b;
  --warn-border: #6e3530;
  --warn-ink: #f7a499;
  --fix-bg: #332914;
  --fix-border: #6e5520;
  --fix-ink: #f3ca6b;
  --ok-bg: #172e26;
  --ok-border: #2c6250;
  --ok-ink: #84d8be;
  --shadow: 0 6px 24px rgba(0, 0, 0, 0.35);
  --shadow-lg: 0 14px 36px rgba(0, 0, 0, 0.5);
  --glass: rgba(21, 19, 15, 0.92);
}

* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font-family: "Noto Sans TC", system-ui, -apple-system, sans-serif;
  line-height: 1.6;
  font-size: 15px;
  overflow-wrap: anywhere;
}
a { color: inherit; }

.wrap {
  max-width: 1100px;
  margin: 0 auto;
  padding: 0 18px;
}

/* ---------- Sticky Top Bar ---------- */
.topbar {
  position: sticky;
  top: 0;
  z-index: 40;
  background: var(--glass);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--line);
}
.topbar-inner {
  max-width: 1100px;
  margin: 0 auto;
  padding: 10px 18px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.brand {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  text-decoration: none;
  min-width: 0;
}
.brand-mark {
  width: 30px;
  height: 30px;
  border-radius: 7px;
  background: var(--accent);
  color: var(--paper);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-family: "Noto Serif TC", serif;
  font-weight: 900;
  font-size: 15px;
  flex-shrink: 0;
}
.brand-text {
  font-family: "Noto Serif TC", serif;
  font-weight: 900;
  font-size: 16.5px;
  letter-spacing: 0.02em;
}
.top-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  font: inherit;
  font-size: 13px;
  font-weight: 700;
  text-decoration: none;
  color: var(--ink);
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 7px;
  padding: 6px 12px;
  cursor: pointer;
  white-space: nowrap;
  transition: border-color 0.15s, color 0.15s, background 0.15s, transform 0.12s;
}
.btn:hover {
  border-color: var(--accent);
  color: var(--accent);
}
.btn:active { transform: translateY(1px); }
.btn.primary {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--paper);
}
.btn.primary:hover {
  filter: brightness(1.07);
  color: var(--paper);
}
.btn.lg {
  font-size: 14.5px;
  padding: 10px 18px;
  border-radius: 8px;
}

/* ---------- Editorial Header & Hero Card ---------- */
.mast {
  padding: 32px 0 22px;
}
.kicker {
  font-size: 12px;
  letter-spacing: 0.18em;
  color: var(--accent);
  font-weight: 700;
  text-transform: uppercase;
}
.mast h1 {
  font-family: "Noto Serif TC", serif;
  font-weight: 900;
  font-size: clamp(28px, 4.8vw, 42px);
  line-height: 1.18;
  margin: 6px 0 8px;
  letter-spacing: 0.01em;
}
.mast-lede {
  margin: 0;
  color: var(--muted);
  font-size: 14.5px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  align-items: center;
}
.mast-lede b { color: var(--ink); }

.hero-card {
  margin-top: 22px;
  background: var(--paper);
  border: 1px solid var(--line);
  border-left: 5px solid var(--accent);
  border-radius: 12px;
  padding: 22px 24px;
  box-shadow: var(--shadow);
  position: relative;
}
.hero-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}
.hero-meta-tags {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 13px;
  font-weight: 700;
  color: var(--muted);
}
.badge-latest {
  background: var(--accent);
  color: var(--paper);
  font-size: 11.5px;
  padding: 2px 9px;
  border-radius: 999px;
  letter-spacing: 0.04em;
}
.badge-wb {
  background: var(--ok-bg);
  color: var(--ok-ink);
  border: 1px solid var(--ok-border);
  font-size: 11.5px;
  padding: 2px 9px;
  border-radius: 999px;
}
.hero-title {
  font-family: "Noto Serif TC", serif;
  font-weight: 900;
  font-size: clamp(21px, 3.2vw, 28px);
  line-height: 1.3;
  margin: 0 0 8px;
}
.hero-desc {
  margin: 0 0 16px;
  color: var(--muted);
  font-size: 14.5px;
  max-width: 86ch;
}

.stat-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  margin-bottom: 18px;
}
.stat-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12.5px;
  font-weight: 700;
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--bg);
  border: 1px solid var(--line);
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}
.stat-pill.emph {
  background: var(--accent-soft);
  border-color: transparent;
  color: var(--accent);
}
.stat-pill.fix {
  background: var(--fix-bg);
  border-color: var(--fix-border);
  color: var(--fix-ink);
}

.hero-highlights {
  border-top: 1px dashed var(--line);
  border-bottom: 1px dashed var(--line);
  padding: 14px 0;
  margin-bottom: 18px;
}
.hero-hl-label {
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.1em;
  color: var(--muted);
  margin-bottom: 10px;
}
.hero-hl-list {
  display: grid;
  gap: 8px;
}
.hero-hl-item {
  display: grid;
  grid-template-columns: 32px 1fr auto;
  gap: 4px 10px;
  align-items: center;
  text-decoration: none;
  padding: 8px 11px;
  border-radius: 8px;
  background: var(--bg);
  border: 1px solid transparent;
  transition: border-color 0.15s, background 0.15s;
}
.hero-hl-item:hover {
  border-color: var(--accent);
  background: var(--paper);
}
.hero-hl-num {
  font-family: "Noto Serif TC", serif;
  font-weight: 900;
  font-size: 18px;
  color: var(--accent);
  font-variant-numeric: tabular-nums;
}
.hero-hl-main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.hero-hl-title {
  font-weight: 700;
  font-size: 14px;
  line-height: 1.4;
}
.hero-hl-due {
  font-size: 12px;
  color: var(--wk);
  font-weight: 500;
}
.hero-hl-arrow {
  color: var(--muted);
  font-size: 14px;
  padding-left: 4px;
}

.tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.04em;
  padding: 2px 9px;
  line-height: 1.45;
  vertical-align: middle;
  white-space: nowrap;
  margin-left: 6px;
}
.tag.new {
  background: #b4441c;
  color: #fffdf9;
  border: 1px solid transparent;
  box-shadow: 0 1px 2px rgba(180, 68, 28, 0.18);
}
.tag.up {
  background: #fef3dc;
  color: #9a5b00;
  border: 1px solid #efd08d;
}
.tag.cont {
  background: var(--bg);
  color: var(--muted);
  border: 1px solid var(--line);
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) .tag.new {
    background: #e9875c;
    color: #15130f;
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.3);
  }
  :root:not([data-theme="light"]) .tag.up {
    background: #362912;
    color: #f4c96b;
    border-color: #6b521e;
  }
}
:root[data-theme="dark"] .tag.new {
  background: #e9875c;
  color: #15130f;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.3);
}
:root[data-theme="dark"] .tag.up {
  background: #362912;
  color: #f4c96b;
  border-color: #6b521e;
}

.hero-cta-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.hero-cta-left {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.hero-shortlist-badge {
  display: none;
  font-size: 12.5px;
  font-weight: 700;
  padding: 5px 11px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent);
}
.hero-shortlist-badge.show { display: inline-flex; align-items: center; gap: 5px; }
.hero-hint {
  font-size: 12.5px;
  color: var(--muted);
}

/* ---------- 3-Tab Navigation ---------- */
.tabs-shell {
  margin-top: 26px;
}
.tablist {
  display: flex;
  gap: 6px;
  border-bottom: 2px solid var(--line);
  padding-bottom: 0;
  overflow-x: auto;
  scrollbar-width: none;
}
.tablist::-webkit-scrollbar { display: none; }
.tab-btn {
  position: relative;
  bottom: -2px;
  font: inherit;
  font-size: 14.5px;
  font-weight: 700;
  color: var(--muted);
  background: transparent;
  border: 1px solid transparent;
  border-bottom: 3px solid transparent;
  border-radius: 8px 8px 0 0;
  padding: 11px 16px;
  cursor: pointer;
  white-space: nowrap;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  transition: color 0.15s, background 0.15s, border-color 0.15s;
}
.tab-btn:hover {
  color: var(--ink);
  background: rgba(180, 68, 28, 0.05);
}
.tab-btn[aria-selected="true"] {
  color: var(--accent);
  background: var(--paper);
  border-color: var(--line);
  border-bottom-color: var(--accent);
}
.tab-alert {
  font-size: 11px;
  font-weight: 700;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--warn-bg);
  color: var(--warn-ink);
  border: 1px solid var(--warn-border);
}

.tab-panel {
  display: none;
  padding-top: 20px;
}
.tab-panel.active { display: block; }

/* ---------- Shared Filter Toolbar ---------- */
.toolbar {
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 14px 16px;
  margin-bottom: 18px;
  display: flex;
  flex-direction: column;
  gap: 11px;
}
.toolbar-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.search-wrap {
  position: relative;
  flex: 1 1 260px;
  max-width: 480px;
}
.search-input {
  width: 100%;
  font: inherit;
  font-size: 14px;
  padding: 8px 34px 8px 34px;
  border-radius: 8px;
  border: 1px solid var(--line);
  background: var(--bg);
  color: var(--ink);
  outline: none;
  transition: border-color 0.15s, background 0.15s;
}
.search-input:focus {
  border-color: var(--accent);
  background: var(--paper);
}
.search-ico {
  position: absolute;
  left: 11px;
  top: 50%;
  transform: translateY(-50%);
  font-size: 14px;
  color: var(--muted);
  pointer-events: none;
}
.search-clear {
  position: absolute;
  right: 8px;
  top: 50%;
  transform: translateY(-50%);
  border: 0;
  background: transparent;
  color: var(--muted);
  cursor: pointer;
  font-size: 14px;
  padding: 2px 5px;
  display: none;
}
.search-clear.show { display: block; }

.toolbar-status {
  font-size: 13px;
  color: var(--muted);
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.toolbar-status b {
  color: var(--accent);
  font-variant-numeric: tabular-nums;
}

.chips {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.chip-label {
  font-size: 12px;
  font-weight: 700;
  color: var(--muted);
  margin-right: 2px;
}
.chip {
  font: inherit;
  font-size: 12.5px;
  font-weight: 700;
  padding: 4px 11px;
  border-radius: 999px;
  border: 1px solid var(--line);
  background: var(--bg);
  color: var(--ink);
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  transition: all 0.14s;
}
.chip:hover {
  border-color: var(--accent);
  color: var(--accent);
}
.chip.active {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--paper);
}
.chip.warn.active {
  background: var(--warn-ink);
  border-color: var(--warn-ink);
  color: var(--paper);
}
.chip.ok.active {
  background: var(--ok-ink);
  border-color: var(--ok-ink);
  color: var(--paper);
}
.chip .cnt {
  font-size: 11px;
  opacity: 0.78;
  font-variant-numeric: tabular-nums;
}
.chip.quick {
  font-weight: 500;
  font-size: 12px;
  padding: 2px 9px;
}

/* ---------- Tab 1: Reports Grid ---------- */
.reports-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 330px), 1fr));
  gap: 14px;
}
.rep-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 16px 18px;
  text-decoration: none;
  transition: border-color 0.15s, box-shadow 0.15s, transform 0.12s;
  min-width: 0;
}
.rep-card:hover {
  border-color: var(--accent);
  box-shadow: var(--shadow);
  transform: translateY(-1px);
}
.rep-card.latest {
  border-left: 4px solid var(--accent);
}
.rep-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.rep-date {
  font-size: 13px;
  font-weight: 700;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.rep-title {
  font-family: "Noto Serif TC", serif;
  font-weight: 700;
  font-size: 18px;
  line-height: 1.35;
  margin: 0;
}
.rep-desc {
  margin: 0;
  font-size: 13.5px;
  color: var(--muted);
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.rep-pills {
  margin-top: auto;
  padding-top: 8px;
  border-top: 1px dashed var(--line);
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}
.mini-pill {
  font-size: 11.5px;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 4px;
  background: var(--bg);
  border: 1px solid var(--line);
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.mini-pill.strong {
  color: var(--ink);
}
.mini-pill.newp {
  background: var(--accent-soft);
  border-color: transparent;
  color: var(--accent);
}

/* ---------- Tab 2: Historical Topics Timeline ---------- */
.timeline {
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.tl-group {
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 10px;
  overflow: hidden;
}
.tl-group-head {
  padding: 11px 16px;
  background: var(--bg);
  border-bottom: 1px solid var(--line);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.tl-date {
  font-family: "Noto Serif TC", serif;
  font-weight: 900;
  font-size: 16px;
  display: flex;
  align-items: center;
  gap: 8px;
}
.tl-count {
  font-family: "Noto Sans TC", sans-serif;
  font-size: 12px;
  font-weight: 700;
  padding: 1px 8px;
  border-radius: 999px;
  background: var(--paper);
  border: 1px solid var(--line);
  color: var(--muted);
}
.tl-report-link {
  font-size: 12.5px;
  font-weight: 700;
  color: var(--accent);
  text-decoration: none;
}
.tl-report-link:hover { text-decoration: underline; }

.tl-list {
  list-style: none;
  margin: 0;
  padding: 0;
}
.tl-item {
  padding: 12px 16px;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  border-bottom: 1px dashed var(--line);
}
.tl-item:last-child { border-bottom: 0; }
.tl-body {
  min-width: 0;
  flex: 1;
}
.tl-title {
  font-weight: 700;
  font-size: 15px;
  margin: 0 0 3px;
  line-height: 1.4;
}
.tl-desc {
  margin: 0;
  font-size: 13.5px;
  color: var(--muted);
}
.copy-btn {
  font: inherit;
  font-size: 12px;
  font-weight: 700;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid var(--line);
  background: var(--bg);
  color: var(--muted);
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
  transition: border-color 0.15s, color 0.15s, background 0.15s;
}
.copy-btn:hover {
  border-color: var(--accent);
  color: var(--accent);
  background: var(--paper);
}

mark {
  background: var(--fix-bg);
  color: var(--fix-ink);
  padding: 0 2px;
  border-radius: 3px;
}

/* ---------- Tab 3: Watchlist Radar ---------- */
.wl-summary {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}
.wl-stat {
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 9px;
  padding: 12px 14px;
  cursor: pointer;
  transition: border-color 0.15s, transform 0.12s;
}
.wl-stat:hover { border-color: var(--accent); transform: translateY(-1px); }
.wl-stat-k { font-size: 12px; font-weight: 700; color: var(--muted); }
.wl-stat-v {
  font-family: "Noto Serif TC", serif;
  font-size: 24px;
  font-weight: 900;
  line-height: 1.2;
  margin-top: 2px;
  font-variant-numeric: tabular-nums;
}
.wl-stat.overdue .wl-stat-v { color: var(--warn-ink); }
.wl-stat.watching .wl-stat-v { color: var(--mo); }
.wl-stat.resolved .wl-stat-v { color: var(--ok-ink); }

.wl-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 440px), 1fr));
  gap: 14px;
}
.wl-card {
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}
.wl-card.status-overdue {
  border-left: 4px solid var(--warn-ink);
}
.wl-card.status-watching {
  border-left: 4px solid var(--mo);
}
.wl-card.status-resolved {
  border-left: 4px solid var(--ok-ink);
  opacity: 0.9;
}
.wl-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.wl-badges {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.status-badge {
  font-size: 11.5px;
  font-weight: 700;
  padding: 2px 9px;
  border-radius: 999px;
  border: 1px solid transparent;
}
.status-badge.overdue {
  background: var(--warn-bg);
  border-color: var(--warn-border);
  color: var(--warn-ink);
}
.status-badge.watching {
  background: var(--mo-soft);
  color: var(--mo);
}
.status-badge.resolved {
  background: var(--ok-bg);
  border-color: var(--ok-border);
  color: var(--ok-ink);
}
.region-pill {
  font-size: 11.5px;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 4px;
  background: var(--accent-soft);
  color: var(--accent);
}
.wl-title {
  font-family: "Noto Serif TC", serif;
  font-weight: 700;
  font-size: 18px;
  line-height: 1.35;
  margin: 0;
}
.wl-dl {
  margin: 0;
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 6px 10px;
  font-size: 13.5px;
  border-top: 1px dashed var(--line);
  padding-top: 10px;
}
.wl-dl dt {
  font-weight: 700;
  color: var(--accent);
  white-space: nowrap;
}
.wl-dl dd { margin: 0; color: var(--ink); }
.wl-dl dd.muted { color: var(--muted); }
.wl-foot {
  margin-top: auto;
  padding-top: 8px;
  border-top: 1px dashed var(--line);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  color: var(--muted);
  flex-wrap: wrap;
}
.wl-foot a {
  color: var(--accent);
  font-weight: 700;
  text-decoration: none;
}
.wl-foot a:hover { text-decoration: underline; }

.empty-box {
  background: var(--paper);
  border: 1px dashed var(--line);
  border-radius: 10px;
  padding: 36px 20px;
  text-align: center;
  color: var(--muted);
}

/* ---------- Footer & Toast ---------- */
footer {
  margin-top: 52px;
  border-top: 3px double var(--ink);
  padding: 20px 0 48px;
  font-size: 13px;
  color: var(--muted);
}
footer p { margin: 4px 0; }

.toast {
  position: fixed;
  left: 50%;
  bottom: 24px;
  transform: translateX(-50%) translateY(16px);
  z-index: 80;
  background: var(--ink);
  color: var(--paper);
  padding: 9px 16px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 700;
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.2s, transform 0.2s;
  box-shadow: var(--shadow-lg);
}
.toast.show {
  opacity: 1;
  transform: translateX(-50%) translateY(0);
}

@media (max-width: 680px) {
  .topbar-inner { padding: 8px 14px; }
  .wrap { padding: 0 14px; }
  .hero-card { padding: 16px; }
  .hero-hl-item { grid-template-columns: 26px 1fr; }
  .hero-hl-arrow { display: none; }
  .wl-summary { grid-template-columns: 1fr; }
  .tab-btn { padding: 10px 12px; font-size: 13.5px; }
  .tl-item { flex-direction: column; gap: 8px; }
}
</style>
</head>
<body>

<header class="topbar">
  <div class="topbar-inner">
    <a class="brand" href="#top">
      <span class="brand-mark" aria-hidden="true">旅</span>
      <span class="brand-text">@chictrip.tw 選題情報中心</span>
    </a>
    <div class="top-actions">
      <a class="btn primary" href="{{LATEST_HREF}}">最新 {{LATEST_DATE}} 工作台 →</a>
      <button type="button" class="btn" id="hub-theme-btn" aria-label="切換亮色或暗色模式">🌙 暗色</button>
    </div>
  </div>
</header>

<main class="wrap" id="top">
  <section class="mast">
    <div class="kicker">@CHICTRIP.TW　CREATOR INTELLIGENCE HUB</div>
    <h1>旅遊選題情報中心</h1>
    <p class="mast-lede">
      <span>每週定期更新</span>
      <span>・共 <b>{{REPORT_COUNT}}</b> 期週報</span>
      <span>・歷史話題庫 <b>{{TOPIC_COUNT}}</b> 題</span>
      <span>・待追蹤雷達 <b>{{WATCHLIST_COUNT}}</b> 項</span>
      <span>・最新 <b>{{LATEST_DATE_LABEL}}</b></span>
    </p>

    <article class="hero-card" aria-label="最新一期週報焦點">
      <div class="hero-top">
        <div class="hero-meta-tags">
          <span class="badge-latest">最新一期</span>
          <span>{{LATEST_DATE_LABEL}}</span>
          <span class="badge-wb">互動選題工作台</span>
        </div>
      </div>
      <h2 class="hero-title">{{LATEST_TITLE}}</h2>
      <p class="hero-desc">{{LATEST_DESC}}</p>

      <div class="stat-pills" aria-label="本期統計">
        <span class="stat-pill emph">{{LATEST_TOTAL}} 張完整卡</span>
        <span class="stat-pill">候選 {{LATEST_CANDIDATES}}</span>
        <span class="stat-pill">熱門 {{LATEST_HOT}}</span>
        <span class="stat-pill">趨勢 {{LATEST_TREND}}</span>
        <span class="stat-pill">週期 {{LATEST_CYCLE}}</span>
        <span class="stat-pill emph">✨ NEW {{LATEST_NEW}}</span>
        <span class="stat-pill fix">⚡ 闢謠／更正 {{LATEST_FACT}}</span>
      </div>

      <div class="hero-highlights">
        <div class="hero-hl-label">本期 TOP 3 優先選題預覽</div>
        <div class="hero-hl-list">
          {{HERO_HIGHLIGHTS}}
        </div>
      </div>

      <div class="hero-cta-row">
        <div class="hero-cta-left">
          <a class="btn primary lg" href="{{LATEST_HREF}}">開啟互動選題工作台 →</a>
          <span class="hero-shortlist-badge" id="hero-shortlist-badge"></span>
        </div>
        <span class="hero-hint">內建日本 7 子區篩選・大中小級別與隱性規則篩選・精簡掃描模式・選題籃匯出 Markdown</span>
      </div>
    </article>
  </section>

  <section class="tabs-shell" aria-label="情報檢索分頁">
    <div class="tablist" role="tablist">
      <button type="button" class="tab-btn" role="tab" id="tab-btn-reports" aria-controls="panel-reports" aria-selected="true" data-tab="reports">
        📰 各期週報（{{REPORT_COUNT}} 期）
      </button>
      <button type="button" class="tab-btn" role="tab" id="tab-btn-topics" aria-controls="panel-topics" aria-selected="false" data-tab="topics">
        🗂️ 歷史話題庫（{{TOPIC_COUNT}} 題）
      </button>
      <button type="button" class="tab-btn" role="tab" id="tab-btn-watchlist" aria-controls="panel-watchlist" aria-selected="false" data-tab="watchlist">
        📡 待追蹤雷達（Watchlist）{{OVERDUE_BADGE}}
      </button>
    </div>

    <!-- Tab 1: Reports -->
    <div class="tab-panel active" role="tabpanel" id="panel-reports" aria-labelledby="tab-btn-reports">
      <div class="toolbar">
        <div class="toolbar-row">
          <div class="search-wrap">
            <span class="search-ico" aria-hidden="true">🔍</span>
            <input type="search" class="search-input" id="rep-search" placeholder="搜尋期別、關鍵字或摘要（例：退稅、Skyliner、北海道、跨年…）">
            <button type="button" class="search-clear" id="rep-clear" aria-label="清除搜尋">✕</button>
          </div>
          <div class="toolbar-status">
            <span>顯示 <b id="rep-vis-count">{{REPORT_COUNT}}</b> / {{REPORT_COUNT}} 期週報</span>
          </div>
        </div>
      </div>
      <div class="reports-grid" id="reports-grid"></div>
      <div class="empty-box" id="rep-empty" style="display:none">沒有符合搜尋條件的週報期別。</div>
    </div>

    <!-- Tab 2: Historical Topics -->
    <div class="tab-panel" role="tabpanel" id="panel-topics" aria-labelledby="tab-btn-topics">
      <div class="toolbar">
        <div class="toolbar-row">
          <div class="search-wrap">
            <span class="search-ico" aria-hidden="true">🔍</span>
            <input type="search" class="search-input" id="topic-search" placeholder="2 秒查是否已寫過（例：退稅、民泊、釜山、K-ETA、滑雪…）">
            <button type="button" class="search-clear" id="topic-clear" aria-label="清除搜尋">✕</button>
          </div>
          <div class="toolbar-status">
            <span>符合 <b id="topic-vis-count">{{TOPIC_COUNT}}</b> / {{TOPIC_COUNT}} 題</span>
            <button type="button" class="btn" id="topic-reset">重設</button>
          </div>
        </div>
        <div class="chips" id="topic-month-chips">
          <span class="chip-label">收錄月份</span>
        </div>
        <div class="chips" id="topic-quick-chips">
          <span class="chip-label">快查熱詞</span>
          <button type="button" class="chip quick" data-q="退稅">退稅</button>
          <button type="button" class="chip quick" data-q="大阪">大阪</button>
          <button type="button" class="chip quick" data-q="東京">東京</button>
          <button type="button" class="chip quick" data-q="北海道">北海道</button>
          <button type="button" class="chip quick" data-q="釜山">釜山</button>
          <button type="button" class="chip quick" data-q="跨年">跨年</button>
          <button type="button" class="chip quick" data-q="虎航">虎航</button>
        </div>
      </div>
      <div class="timeline" id="topics-timeline"></div>
      <div class="empty-box" id="topic-empty" style="display:none">歷史話題庫中找不到符合條件的題材，這可能是個全新切角！</div>
    </div>

    <!-- Tab 3: Watchlist Radar -->
    <div class="tab-panel" role="tabpanel" id="panel-watchlist" aria-labelledby="tab-btn-watchlist">
      <div class="wl-summary">
        <div class="wl-stat overdue" data-wl-jump="overdue">
          <div class="wl-stat-k">⚠️ 需優先補查（上週未更新）</div>
          <div class="wl-stat-v">{{OVERDUE_COUNT}} 項</div>
        </div>
        <div class="wl-stat watching" data-wl-jump="watching">
          <div class="wl-stat-k">📡 待追蹤（即將揭曉）</div>
          <div class="wl-stat-v">{{WATCHING_COUNT}} 項</div>
        </div>
        <div class="wl-stat resolved" data-wl-jump="resolved">
          <div class="wl-stat-k">✅ 本期已結案</div>
          <div class="wl-stat-v">{{RESOLVED_COUNT}} 項</div>
        </div>
      </div>

      <div class="toolbar">
        <div class="toolbar-row">
          <div class="search-wrap">
            <span class="search-ico" aria-hidden="true">🔍</span>
            <input type="search" class="search-input" id="wl-search" placeholder="搜尋追蹤主題、地區、檢查問題或備註…">
            <button type="button" class="search-clear" id="wl-clear" aria-label="清除搜尋">✕</button>
          </div>
          <div class="toolbar-status">
            <span>顯示 <b id="wl-vis-count">{{WATCHLIST_COUNT}}</b> / {{WATCHLIST_COUNT}} 項</span>
          </div>
        </div>
        <div class="chips" id="wl-status-chips">
          <span class="chip-label">追蹤狀態</span>
          <button type="button" class="chip active" data-status="all">全部 <span class="cnt">{{WATCHLIST_COUNT}}</span></button>
          <button type="button" class="chip" data-status="watching">📡 待追蹤 <span class="cnt">{{WATCHING_COUNT}}</span></button>
          <button type="button" class="chip ok" data-status="resolved">✅ 已結案 <span class="cnt">{{RESOLVED_COUNT}}</span></button>
          <button type="button" class="chip warn" data-status="overdue">⚠️ 需優先補查 <span class="cnt">{{OVERDUE_COUNT}}</span></button>
        </div>
      </div>

      <div class="wl-grid" id="wl-grid"></div>
      <div class="empty-box" id="wl-empty" style="display:none">沒有符合篩選條件的追蹤項目。</div>
    </div>
  </section>

  <footer>
    <p><strong>@chictrip.tw 旅遊話題洞察</strong>・每週定期更新（另含專題與歷史日更歸檔，共 {{REPORT_COUNT}} 期）。</p>
    <p>資料來源：PTT、YouTube、步步日本、MATCHA、Funliday、PR TIMES、Brave 搜尋與網路新聞。報告由 Claude 自動彙整，數據與日期以各報告內的原始來源為準。</p>
  </footer>
</main>

<div class="toast" id="hub-toast" role="status" aria-live="polite"></div>

<script id="hub-data" type="application/json">{{HUB_DATA_JSON}}</script>
<script>
(function () {
  "use strict";

  const DATA = JSON.parse(document.getElementById("hub-data").textContent);
  const THEME_KEY = "mte_theme";
  const WEEKDAYS = ["日", "一", "二", "三", "四", "五", "六"];

  const STATUS_META = {
    overdue: { label: "⚠️ 需優先補查", order: 0 },
    watching: { label: "📡 待追蹤", order: 1 },
    resolved: { label: "✅ 已結案", order: 2 },
  };

  const REPORT_BY_DATE = Object.fromEntries(DATA.reports.map((r) => [r.date, r]));

  function escapeHTML(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/\n/g, "&#10;");
  }

  function highlightHTML(text, query) {
    const safe = escapeHTML(text);
    const q = (query || "").trim();
    if (!q) return safe;
    const terms = q.split(/\s+/).filter(Boolean).map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    if (!terms.length) return safe;
    const re = new RegExp("(" + terms.join("|") + ")", "gi");
    return safe.replace(re, "<mark>$1</mark>");
  }

  function formatDateWithWeekday(iso) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) return iso;
    const [y, m, d] = iso.split("-").map(Number);
    const dt = new Date(y, m - 1, d);
    return `${y}/${String(m).padStart(2, "0")}/${String(d).padStart(2, "0")}（${WEEKDAYS[dt.getDay()]}）`;
  }

  let toastTimer = null;
  function showToast(msg) {
    const el = document.getElementById("hub-toast");
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), 2200);
  }

  async function copyText(text, okMsg) {
    try {
      await navigator.clipboard.writeText(text);
      showToast(okMsg);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
      showToast(okMsg);
    }
  }

  /* ---------- Theme Toggle (synced with workbench.js via JSON-encoded mte_theme) ---------- */
  function readSavedTheme() {
    try {
      const raw = localStorage.getItem(THEME_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed === "dark" || parsed === "light" ? parsed : null;
    } catch {
      return null;
    }
  }

  function isCurrentlyDark() {
    const attr = document.documentElement.getAttribute("data-theme");
    if (attr === "dark") return true;
    if (attr === "light") return false;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  }

  function applyTheme(theme, persist) {
    if (theme === "dark" || theme === "light") {
      document.documentElement.setAttribute("data-theme", theme);
      if (persist) {
        try {
          localStorage.setItem(THEME_KEY, JSON.stringify(theme));
        } catch {}
      }
    } else {
      document.documentElement.removeAttribute("data-theme");
    }
    const btn = document.getElementById("hub-theme-btn");
    if (btn) btn.textContent = isCurrentlyDark() ? "☀️ 亮色" : "🌙 暗色";
  }

  applyTheme(readSavedTheme(), false);
  document.getElementById("hub-theme-btn").addEventListener("click", () => {
    applyTheme(isCurrentlyDark() ? "light" : "dark", true);
  });

  /* ---------- Show saved shortlist count from latest workbench if any ---------- */
  try {
    const rawSl = localStorage.getItem("mte_shortlist_" + DATA.latest_date);
    if (rawSl) {
      const arr = JSON.parse(rawSl);
      if (Array.isArray(arr) && arr.length > 0) {
        const badge = document.getElementById("hero-shortlist-badge");
        badge.textContent = `📋 選題籃已存 ${arr.length} 題`;
        badge.classList.add("show");
      }
    }
  } catch {}

  /* ---------- 3-Tab Switching ---------- */
  const tabBtns = Array.from(document.querySelectorAll(".tab-btn"));
  const tabPanels = {
    reports: document.getElementById("panel-reports"),
    topics: document.getElementById("panel-topics"),
    watchlist: document.getElementById("panel-watchlist"),
  };

  function activateTab(tabName) {
    if (!tabPanels[tabName]) return;
    tabBtns.forEach((btn) => {
      btn.setAttribute("aria-selected", String(btn.dataset.tab === tabName));
    });
    Object.entries(tabPanels).forEach(([k, panel]) => {
      panel.classList.toggle("active", k === tabName);
    });
  }

  tabBtns.forEach((btn) => {
    btn.addEventListener("click", () => activateTab(btn.dataset.tab));
  });

  const initHash = location.hash.replace(/^#/, "");
  if (tabPanels[initHash]) activateTab(initHash);

  /* ---------- Tab 1: Reports List ---------- */
  const repSearch = document.getElementById("rep-search");
  const repClear = document.getElementById("rep-clear");
  const repGrid = document.getElementById("reports-grid");
  const repEmpty = document.getElementById("rep-empty");
  const repVisCount = document.getElementById("rep-vis-count");

  function renderReports() {
    const q = repSearch.value.trim().toLowerCase();
    repClear.classList.toggle("show", !!q);
    const terms = q ? q.split(/\s+/).filter(Boolean) : [];

    const filtered = DATA.reports.filter((r) => {
      if (!terms.length) return true;
      const hay = `${r.date} ${r.date_label} ${r.title} ${r.description}`.toLowerCase();
      return terms.every((t) => hay.includes(t));
    });

    repVisCount.textContent = filtered.length;
    repEmpty.style.display = filtered.length ? "none" : "block";

    repGrid.innerHTML = filtered
      .map((r) => {
        const c = r.counts;
        const isLatest = r.date === DATA.latest_date;
        const badge = isLatest
          ? '<span class="badge-latest">最新一期</span>'
          : '<span class="mini-pill">互動工作台</span>';
        const newPill = c.new_count ? `<span class="mini-pill newp">NEW ${c.new_count}</span>` : "";
        const factPill = c.fact_count ? `<span class="mini-pill">⚡ 闢謠 ${c.fact_count}</span>` : "";
        return `
          <a class="rep-card${isLatest ? " latest" : ""}" href="${escapeHTML(r.href)}">
            <div class="rep-head">
              <span class="rep-date">${escapeHTML(r.date_label)}</span>
              ${badge}
            </div>
            <h3 class="rep-title">${highlightHTML(r.title, repSearch.value)}</h3>
            <p class="rep-desc">${highlightHTML(r.description || "無摘要說明。", repSearch.value)}</p>
            <div class="rep-pills">
              <span class="mini-pill strong">共 ${c.total} 張</span>
              <span class="mini-pill">候選 ${c.candidates}</span>
              <span class="mini-pill">熱門 ${c.hot}</span>
              <span class="mini-pill">趨勢 ${c.trend}</span>
              <span class="mini-pill">週期 ${c.cycle}</span>
              ${newPill}
              ${factPill}
            </div>
          </a>
        `;
      })
      .join("");
  }

  repSearch.addEventListener("input", renderReports);
  repClear.addEventListener("click", () => {
    repSearch.value = "";
    renderReports();
    repSearch.focus();
  });

  /* ---------- Tab 2: Historical Topics (from reports/researched.json) ---------- */
  const topicSearch = document.getElementById("topic-search");
  const topicClear = document.getElementById("topic-clear");
  const topicReset = document.getElementById("topic-reset");
  const topicVisCount = document.getElementById("topic-vis-count");
  const topicMonthWrap = document.getElementById("topic-month-chips");
  const topicsTimeline = document.getElementById("topics-timeline");
  const topicEmpty = document.getElementById("topic-empty");

  const topicState = { q: "", month: "all" };

  const monthCounts = {};
  DATA.topics.forEach((t) => {
    const m = (t.date || "").slice(0, 7);
    if (m) monthCounts[m] = (monthCounts[m] || 0) + 1;
  });
  const sortedMonths = Object.keys(monthCounts).sort().reverse();

  function addMonthChip(val, label, count) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "chip" + (val === "all" ? " active" : "");
    btn.dataset.month = val;
    btn.innerHTML = `${escapeHTML(label)} <span class="cnt">${count}</span>`;
    btn.addEventListener("click", () => {
      topicState.month = val;
      topicMonthWrap.querySelectorAll(".chip").forEach((b) => {
        b.classList.toggle("active", b.dataset.month === val);
      });
      renderTopics();
    });
    topicMonthWrap.appendChild(btn);
  }

  addMonthChip("all", "全部月份", DATA.topics.length);
  sortedMonths.forEach((m) => {
    const [yy, mm] = m.split("-");
    addMonthChip(m, `${yy} 年 ${Number(mm)} 月`, monthCounts[m]);
  });

  document.querySelectorAll("#topic-quick-chips .chip.quick").forEach((btn) => {
    btn.addEventListener("click", () => {
      topicSearch.value = btn.dataset.q;
      topicState.q = btn.dataset.q.toLowerCase();
      renderTopics();
    });
  });

  function renderTopics() {
    const rawQ = topicSearch.value.trim();
    topicState.q = rawQ.toLowerCase();
    topicClear.classList.toggle("show", !!rawQ);
    const terms = topicState.q ? topicState.q.split(/\s+/).filter(Boolean) : [];

    const filtered = DATA.topics.filter((t) => {
      if (topicState.month !== "all" && !t.date.startsWith(topicState.month)) return false;
      if (terms.length) {
        const hay = `${t.title} ${t.description} ${t.date}`.toLowerCase();
        if (!terms.every((term) => hay.includes(term))) return false;
      }
      return true;
    });

    topicVisCount.textContent = filtered.length;
    topicEmpty.style.display = filtered.length ? "none" : "block";

    const grouped = new Map();
    filtered.forEach((t) => {
      const d = t.date || "未知日期";
      if (!grouped.has(d)) grouped.set(d, []);
      grouped.get(d).push(t);
    });
    const dates = Array.from(grouped.keys()).sort().reverse();

    topicsTimeline.innerHTML = dates
      .map((d) => {
        const list = grouped.get(d);
        const rep = REPORT_BY_DATE[d];
        const repLink = rep
          ? `<a class="tl-report-link" href="${escapeHTML(rep.href)}">開啟該期週報 ↗</a>`
          : "";
        const rows = list
          .map((t, idx) => {
            const copyPayload = `【${t.title}】${t.description}（收錄於 ${t.date} 週報）`;
            return `
              <li class="tl-item">
                <div class="tl-body">
                  <div class="tl-title">${highlightHTML(t.title, rawQ)}</div>
                  <p class="tl-desc">${highlightHTML(t.description, rawQ)}</p>
                </div>
                <button type="button" class="copy-btn" data-copy="${escapeHTML(copyPayload)}" aria-label="複製話題 ${idx + 1}">複製</button>
              </li>
            `;
          })
          .join("");
        return `
          <div class="tl-group">
            <div class="tl-group-head">
              <div class="tl-date">
                <span>${escapeHTML(formatDateWithWeekday(d))}</span>
                <span class="tl-count">${list.length} 題</span>
              </div>
              ${repLink}
            </div>
            <ul class="tl-list">${rows}</ul>
          </div>
        `;
      })
      .join("");
  }

  topicSearch.addEventListener("input", renderTopics);
  topicClear.addEventListener("click", () => {
    topicSearch.value = "";
    renderTopics();
    topicSearch.focus();
  });
  topicReset.addEventListener("click", () => {
    topicSearch.value = "";
    topicState.q = "";
    topicState.month = "all";
    topicMonthWrap.querySelectorAll(".chip").forEach((b) => {
      b.classList.toggle("active", b.dataset.month === "all");
    });
    renderTopics();
  });

  /* ---------- Tab 3: Watchlist Radar ---------- */
  const wlSearch = document.getElementById("wl-search");
  const wlClear = document.getElementById("wl-clear");
  const wlGrid = document.getElementById("wl-grid");
  const wlEmpty = document.getElementById("wl-empty");
  const wlVisCount = document.getElementById("wl-vis-count");
  const wlChips = Array.from(document.querySelectorAll("#wl-status-chips .chip"));

  const wlState = { status: "all", q: "" };

  function setWatchlistStatus(status) {
    wlState.status = status;
    wlChips.forEach((b) => b.classList.toggle("active", b.dataset.status === status));
    renderWatchlist();
  }

  wlChips.forEach((btn) => {
    btn.addEventListener("click", () => setWatchlistStatus(btn.dataset.status));
  });
  document.querySelectorAll(".wl-stat[data-wl-jump]").forEach((card) => {
    card.addEventListener("click", () => setWatchlistStatus(card.dataset.wlJump));
  });

  function renderWatchlist() {
    const rawQ = wlSearch.value.trim();
    wlState.q = rawQ.toLowerCase();
    wlClear.classList.toggle("show", !!rawQ);
    const terms = wlState.q ? wlState.q.split(/\s+/).filter(Boolean) : [];

    const filtered = DATA.watchlist
      .filter((item) => {
        if (wlState.status !== "all" && item.status !== wlState.status) return false;
        if (terms.length) {
          const hay = `${item.topic} ${item.region} ${item.check_question} ${item.expected_date} ${item.check_after || ""} ${item.latest_note}`.toLowerCase();
          if (!terms.every((t) => hay.includes(t))) return false;
        }
        return true;
      })
      .sort((a, b) => {
        const oa = (STATUS_META[a.status] || { order: 9 }).order;
        const ob = (STATUS_META[b.status] || { order: 9 }).order;
        return oa - ob;
      });

    wlVisCount.textContent = filtered.length;
    wlEmpty.style.display = filtered.length ? "none" : "block";

    wlGrid.innerHTML = filtered
      .map((item) => {
        const meta = STATUS_META[item.status] || { label: item.status };
        const srcRep = REPORT_BY_DATE[item.source_report];
        const srcLink = srcRep
          ? `<a href="${escapeHTML(srcRep.href)}">來源：${escapeHTML(item.source_report)} 週報 ↗</a>`
          : `<span>來源：${escapeHTML(item.source_report)}</span>`;
        const checkAfterLine = item.check_after ? `\n下次查核：${item.check_after} 起` : "";
        const checkAfterRow = item.check_after
          ? `<dt>下次查核</dt><dd><span class="mini-pill strong">${highlightHTML(item.check_after, rawQ)} 起</span></dd>`
          : "";
        const copyPayload = `[${meta.label}] ${item.topic}（${item.region}）\n待確認：${item.check_question}\n預計時間：${item.expected_date}${checkAfterLine}\n最新進度：${item.latest_note}`;
        return `
          <article class="wl-card status-${escapeHTML(item.status)}">
            <div class="wl-top">
              <div class="wl-badges">
                <span class="status-badge ${escapeHTML(item.status)}">${escapeHTML(meta.label)}</span>
                <span class="region-pill">${escapeHTML(item.region)}</span>
              </div>
              <button type="button" class="copy-btn" data-copy="${escapeHTML(copyPayload)}">複製追蹤項</button>
            </div>
            <h3 class="wl-title">${highlightHTML(item.topic, rawQ)}</h3>
            <dl class="wl-dl">
              <dt>查證問題</dt>
              <dd>${highlightHTML(item.check_question, rawQ)}</dd>
              <dt>預計揭曉</dt>
              <dd><strong>${highlightHTML(item.expected_date, rawQ)}</strong></dd>
              ${checkAfterRow}
              <dt>最新進度</dt>
              <dd class="muted">${highlightHTML(item.latest_note, rawQ)}</dd>
            </dl>
            <div class="wl-foot">
              <span>最後檢查：${escapeHTML(item.last_checked)}</span>
              ${srcLink}
            </div>
          </article>
        `;
      })
      .join("");
  }

  wlSearch.addEventListener("input", renderWatchlist);
  wlClear.addEventListener("click", () => {
    wlSearch.value = "";
    renderWatchlist();
    wlSearch.focus();
  });

  /* ---------- Delegated Copy Buttons ---------- */
  document.body.addEventListener("click", (e) => {
    const btn = e.target.closest(".copy-btn[data-copy]");
    if (!btn) return;
    copyText(btn.dataset.copy, "已複製到剪貼簿！");
  });

  /* ---------- Initial Render ---------- */
  renderReports();
  renderTopics();
  renderWatchlist();
})();
</script>
</body>
</html>
"""


def main() -> None:
    try:
        reports = scan_reports()
        if not reports:
            raise SystemExit("No reports found in reports/travel_topics_*.html")
        topics = load_researched_topics()
        watchlist = load_watchlist(fallback_date=reports[0]["date"])
    except ValueError as exc:
        raise SystemExit(f"Error: {exc}") from None

    manifest_out = write_manifest(reports)
    index_out = build_index_html(reports, topics, watchlist)

    latest = reports[0]
    lc = latest["counts"]
    print(
        f"{index_out.name}：{len(reports)} 期週報"
        f"（最新 {latest['date']}：{lc['total']} 張卡／候選 {lc['candidates']}・熱門 {lc['hot']}・趨勢 {lc['trend']}・週期 {lc['cycle']}・NEW {lc['new_count']}・↑ {lc['up_count']}・延續 {lc['cont_count']}），"
        f"話題庫 {len(topics)} 題，追蹤 {len(watchlist['items'])} 項；"
        f"{manifest_out.relative_to(ROOT_DIR)} 已更新"
    )


if __name__ == "__main__":
    main()
