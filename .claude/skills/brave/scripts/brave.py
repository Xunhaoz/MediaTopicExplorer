"""Brave Search API 唯讀查詢。

授權：
  1. 環境變數 BRAVE_API_KEY
  2. 沒有：不帶憑證送出，交給雲端環境的 network secret 在 proxy 補上 X-Subscription-Token

  brave.py web "京都 紅葉 2026" --max 40 --country JP --lang jp --since 2026-10-01
  brave.py news "京都 紅葉" --max 50 --freshness pw
"""
import base64
import html
import os
from datetime import date, datetime, timedelta, timezone

from skillkit import (Http, Item, SkillError, TPE, add_command, add_max, add_since_until, in_range, new_parser, run,
                      strip_html, to_utc)

BASE = "https://api.search.brave.com/res/v1/"
MAX_OFFSET = 9  # offset 是頁碼（0 起算），API 上限 9
# Brave Search API 官方支援的 country 代碼（不含 TH、VN、SG 等，直接傳送會回 422）
SUPPORTED_COUNTRIES = frozenset({
    "ALL", "AR", "AT", "AU", "BE", "BR", "CA", "CH", "CL", "CN",
    "DE", "DK", "ES", "FI", "FR", "GB", "GR", "HK", "ID", "IN",
    "IT", "JP", "KR", "MX", "MY", "NL", "NO", "NZ", "PH", "PL",
    "PT", "RU", "SA", "SE", "TR", "TW", "US", "ZA",
})
http = Http(delay=1.0, concurrency=1)  # 免費方案每秒 1 次


# ---------- 輸出欄位 ----------

class Result(Item):
    site: str | None
    site_name: str | None
    snippets: list[str] | None = None


class NewsResult(Result):
    breaking: bool


# ---------- API ----------

def validate_country(country):
    """檢查 country 是否在 Brave 支援清單內；不支援時回傳 (None, warning) 以免觸發 422。"""
    if not country or not str(country).strip():
        return None, None
    code = str(country).strip().upper()
    if code in SUPPORTED_COUNTRIES:
        return code, None
    return None, f"Brave Search 不支援 country={country!r}（已省略 country 參數改採不限國家，避免 422 錯誤）"


def api(endpoint, **params):
    key = os.environ.get("BRAVE_API_KEY")
    headers = {"Accept": "application/json", **({"X-Subscription-Token": key} if key else {})}
    resp = http.get(BASE + endpoint, params=params, headers=headers, check=False)
    if resp.is_error:
        try:
            err = resp.json().get("error", {})
        except ValueError:
            err = {}
        message = f"{resp.status_code} {err.get('code', '')}：{err.get('detail', resp.text[:200])}"
        if resp.status_code in (401, 403, 422) and not key:
            message += "（沒有設定 BRAVE_API_KEY，network secret 也沒有生效：請設定 BRAVE_API_KEY，"\
                       "或在雲端環境替 api.search.brave.com 加上 X-Subscription-Token 的 network secret）"
        raise SkillError(f"Brave API 錯誤 {message}")
    return resp.json()


def freshness(args, *, now=None):
    """--since／--until（台灣時間）轉成 Brave 的日期範圍；前後各放寬一天，預設上界採 TPE 時區今天。"""
    if args.freshness:
        if args.since or args.until:
            raise SkillError("--freshness 不能和 --since／--until 一起用")
        return args.freshness
    if not (args.since or args.until):
        return None
    today_tpe = (now or datetime.now(timezone.utc)).astimezone(TPE).date()
    lo = args.since - timedelta(days=1) if args.since else date(2000, 1, 1)
    hi = args.until + timedelta(days=1) if args.until else today_tpe + timedelta(days=1)
    return f"{lo.isoformat()}to{hi.isoformat()}"


def _decode_brave_proxy_url(url: str) -> str:
    """若為 imgs.search.brave.com 的 /g:ce/<base64url> 代理縮圖，解碼還原高解析度原圖網址。"""
    if "imgs.search.brave.com/" not in url or "/g:ce/" not in url:
        return url
    b64 = url.split("/g:ce/", 1)[1].replace("/", "").strip()
    if not b64:
        return url
    try:
        padded = b64 + "=" * ((4 - len(b64) % 4) % 4)
        decoded = html.unescape(base64.urlsafe_b64decode(padded).decode("utf-8")).strip()
        if decoded.startswith(("http://", "https://")):
            return decoded
    except Exception:
        pass
    return url


def _extract_thumbnail(r):
    thumb = r.get("thumbnail")
    raw = None
    if isinstance(thumb, dict):
        # 優先取 original 原圖；Brave 代理網址 imgs.search.brave.com 對圖片健檢常回 text/plain
        raw = (thumb.get("original") or thumb.get("src") or "").strip() or None
    elif isinstance(thumb, str) and thumb.strip():
        raw = thumb.strip()
    return _decode_brave_proxy_url(raw) if raw else None


def search(endpoint, key, page_size, args, *, now=None):
    """翻頁直到 --max、沒有更多結果，或 offset 到上限；以網址去重。回傳 (rows, warnings)。"""
    valid_country, warning = validate_country(args.country)
    warnings = [warning] if warning else []
    params = dict(q=args.query, country=valid_country, search_lang=args.lang, safesearch=args.safesearch,
                  freshness=freshness(args, now=now), extra_snippets="true" if args.snippets else None)
    results, seen = [], set()
    count = min(page_size, args.max)  # offset 是頁碼，每頁筆數要固定
    for offset in range(MAX_OFFSET + 1):
        body = api(endpoint, count=count, offset=offset, **params)
        page = (body.get(key) or {}).get("results", []) if key else body.get("results", [])
        for r in page:
            if r.get("url") and r["url"] not in seen:
                seen.add(r["url"])
                results.append(r)
        more = body.get("query", {}).get("more_results_available")
        if len(results) >= args.max or not page or more is False:
            break
    return results, warnings


def common(r, args):
    # page_age 沒有時區（例如 2026-01-15T14:30:00），視為 UTC
    published = to_utc(r.get("page_age"), assume=timezone.utc)
    thumb = _extract_thumbnail(r)
    fields = dict(
        id=r["url"],
        url=r["url"],
        title=strip_html(r.get("title", ""), single_line=True),
        description=strip_html(r.get("description", ""), single_line=True),
        published_at=published,
        image_url=thumb,
        site=(r.get("meta_url") or {}).get("hostname"),
        site_name=(r.get("profile") or {}).get("name"),
    )
    if args.snippets:
        fields["snippets"] = [strip_html(s, single_line=True) for s in r.get("extra_snippets", [])]
    return fields


def keep(item, args):
    """沒有發布時間的結果無法判斷，保留；有的才用 --since／--until 精確篩選。"""
    return item.published_at is None or not (args.since or args.until) or in_range(item.published_at, args)


# ---------- web ----------

def cmd_web(args):
    rows, warnings = search("web/search", "web", 20, args)
    items = [Result(**common(r, args)) for r in rows]
    kept = [it for it in items if keep(it, args)][:args.max]
    return (kept, [], warnings) if warnings else kept


# ---------- news ----------

def cmd_news(args):
    rows, warnings = search("news/search", None, 50, args)
    items = [NewsResult(**common(r, args), breaking=bool(r.get("breaking"))) for r in rows]
    kept = [it for it in items if keep(it, args)][:args.max]
    return (kept, [], warnings) if warnings else kept


# ---------- main ----------

def add_search_args(p, max_default, page_size):
    p.add_argument("query", help="關鍵字；可用 site:、-排除、\"完整詞組\" 等搜尋運算子")
    add_max(p, max_default, f"筆數上限，每 {page_size} 筆一頁、最多 10 頁")
    p.add_argument("--country", help="2 碼國家代碼，例如 TW、JP；不支援代碼會自動省略並提示警告")
    p.add_argument("--lang", help="search_lang，內容語言，例如 zh-hant、jp、en；不給就不限")
    p.add_argument("--freshness", choices=["pd", "pw", "pm", "py"], help="過去 1 天／7 天／31 天／1 年")
    add_since_until(p)
    p.add_argument("--safesearch", choices=["off", "moderate", "strict"], help="不給就用 API 預設")
    p.add_argument("--snippets", action="store_true", help="每筆多回傳最多 5 段摘錄（snippets 欄位）")


def main():
    ap, sub = new_parser(__doc__)
    p = add_command(sub, "web", "網頁搜尋（web/search，每 20 筆 1 次請求）", cmd_web)
    add_search_args(p, 20, 20)
    p = add_command(sub, "news", "新聞搜尋（news/search，每 50 筆 1 次請求）", cmd_news)
    add_search_args(p, 50, 50)
    run("brave", ap)


if __name__ == "__main__":
    main()
