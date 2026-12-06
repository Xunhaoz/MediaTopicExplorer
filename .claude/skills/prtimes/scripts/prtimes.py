"""PR TIMES（prtimes.jp）新聞稿關鍵字搜尋。

使用網站「もっと見る」按鈕呼叫的 /api/search_release.php（非官方、免金鑰）。

  prtimes.py search 紅葉 イルミネーション --since 2026-10-04
  prtimes.py search ちいかわ --title-only --max-pages 3
  prtimes.py search ちいかわ --max-pages 3 --text
"""
import time

import httpx

from skillkit import (Http, Item, JST, SkillError, add_command, add_max_pages, add_since_until, in_range,
                      new_parser, run, since_utc, strip_html, to_utc)

API = "https://prtimes.jp/api/search_release.php"
BASE = "https://prtimes.jp"
PAGE_SIZE = 50  # 超過約 60 筆時，伺服器每頁要 20 秒以上；50 筆通常較快，但仍常有慢頁
DESC_MAX_CHARS = 200
http = Http(delay=1, concurrency=4, timeout=60)  # 不同關鍵字平行查，同一關鍵字依序翻頁


class Release(Item):
    company: str
    keywords: list[str]
    matched_in_title: bool


def plain_text(raw):
    return strip_html(raw)


def _normalize_url(raw):
    if not raw:
        return None
    val = str(raw).strip()
    if not val:
        return None
    if val.startswith("//"):
        return "https:" + val
    if val.startswith("/"):
        return BASE + val
    return val


def extract_image(article):
    """擷取新聞稿代表圖（main_image 或 images[0]）。"""
    main_img = article.get("main_image")
    if isinstance(main_img, dict):
        main_img = main_img.get("url") or main_img.get("src")
    if isinstance(main_img, str) and main_img.strip():
        return _normalize_url(main_img)

    images = article.get("images")
    if isinstance(images, list) and images:
        first = images[0]
        if isinstance(first, dict):
            first = first.get("url") or first.get("src")
        if isinstance(first, str) and first.strip():
            return _normalize_url(first)
    return None


def short_description(article, max_chars=DESC_MAX_CHARS):
    """擷取精簡導言摘要（預設最多 200 字，避免輸出數 MB 全文）。"""
    raw = article.get("lead") or article.get("subtitle") or article.get("text")
    if not raw:
        return None
    cleaned = strip_html(str(raw), single_line=True)
    if not cleaned:
        return None
    if max_chars > 0 and len(cleaned) > max_chars:
        return cleaned[: max_chars - 1].rstrip() + "…"
    return cleaned


def fetch_page(keyword, page):
    params = {"type": "search", "v": keyword, "page": page, "limit": PAGE_SIZE,
              "sub": "", "lv2": "", "locate": "", "random": int(time.time() * 1000)}
    data = http.get(API, params=params).json()
    if not isinstance(data, dict) or "articles" not in data:
        raise SkillError(f"API 回應沒有 articles 欄位；格式可能改了（{keyword}）")
    return data["articles"] or []


def search_keyword(keyword, args):
    """由新到舊翻頁；遇到比 --since 舊的就停止。"""
    lo, out = since_utc(args), []
    kw_lower = keyword.lower()
    title_only = bool(getattr(args, "title_only", False))
    desc_max = getattr(args, "desc_max_chars", DESC_MAX_CHARS)
    has_range = bool(getattr(args, "since", None) or getattr(args, "until", None))

    for page in range(1, args.max_pages + 1):
        articles = fetch_page(keyword, page)
        for a in articles:
            published = to_utc(a["updated_at"]["origin"], assume=JST)
            if has_range and not in_range(published, args):
                continue
            title = a.get("title") or ""
            in_title = kw_lower in title.lower()
            if title_only and not in_title:
                continue
            rel_url = a["url"]
            full_url = rel_url if rel_url.startswith("http") else BASE + rel_url
            r = {
                "id": rel_url.rsplit("/", 1)[-1].removesuffix(".html"),
                "url": full_url,
                "title": title,
                "company": a["provider"]["name"],
                "published_at": published,
                "image_url": extract_image(a),
                "description": short_description(a, max_chars=desc_max),
                "matched_in_title": in_title,
            }
            if getattr(args, "text", False):
                r["text"] = plain_text(a.get("text"))
            out.append(r)
        if len(articles) < PAGE_SIZE or (
            lo and articles and to_utc(articles[-1]["updated_at"]["origin"], assume=JST) < lo
        ):
            break
    return out


def cmd_search(args):
    keywords = list(dict.fromkeys(args.keywords))

    def one(kw):
        try:
            return kw, search_keyword(kw, args), None
        except SkillError as e:
            return kw, [], str(e)
        except httpx.HTTPStatusError as e:
            return kw, [], f"HTTP {e.response.status_code}"
        except httpx.TransportError as e:
            return kw, [], f"連線錯誤 {type(e).__name__}"
        except ValueError as e:
            return kw, [], f"JSON 解析錯誤：{e}"

    merged, errors = {}, []
    for kw, rows, err in http.map(one, keywords):
        if err is not None:
            errors.append({"input": kw, "error": err})
            continue
        for r in rows:
            entry = merged.get(r["id"])
            if entry is None:
                merged[r["id"]] = {**r, "keywords": [kw]}
            else:
                if kw not in entry["keywords"]:
                    entry["keywords"].append(kw)
                entry["matched_in_title"] = entry["matched_in_title"] or r["matched_in_title"]

    items = sorted((Release(**r) for r in merged.values()), key=lambda r: r.published_at, reverse=True)
    return items, errors


def main():
    ap, sub = new_parser(__doc__)
    p = add_command(sub, "search", "關鍵字搜尋新聞稿（比對標題和內文，可加 --title-only 限標題）", cmd_search)
    p.add_argument("keywords", nargs="+", help="日文關鍵字，可多個")
    add_since_until(p)
    add_max_pages(p, 10, f"每個關鍵字的頁數上限，每頁 {PAGE_SIZE} 則")
    p.add_argument("--title-only", action="store_true", help="只保留關鍵字出現在標題的新聞稿")
    p.add_argument("--text", action="store_true", help="附上新聞稿全文（純文字）")
    run("prtimes", ap)


if __name__ == "__main__":
    main()
