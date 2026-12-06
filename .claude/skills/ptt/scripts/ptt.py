"""PTT（www.ptt.cc 網頁版）看板文章列表、站內搜尋與文章內頁解析。

  ptt.py list Japan_Travel --since 2026-09-27
  ptt.py search Japan_Travel esim --since 2026-09-27 --max-pages 3
  ptt.py article https://www.ptt.cc/bbs/Japan_Travel/M.1791703099.A.219.html
"""
import re
from datetime import datetime
from urllib.parse import urlencode

import httpx

from skillkit import (Http, Item, SkillError, TPE, add_command, add_from, add_max_pages, add_since_until, in_range,
                      new_parser, og_image, parse_html, refs, run, since_utc, to_utc)

BASE = "https://www.ptt.cc"
http = Http(delay=0.8, cookies={"over18": "1"}, timeout=20)

FILE_RE = re.compile(r"/M\.(\d+)\.A\.[0-9A-F]+\.html$")
BOARD_RE = re.compile(r"/bbs/([^/]+)/")
REPLY_RE = re.compile(r"^(Re:|Fw:)\s*", re.I)
TAG_RE = re.compile(r"^(?:(?:Re:|Fw:)\s*)*\[([^\]]+)\]", re.I)
IMG_EXT_RE = re.compile(r"\.(?:jpe?g|png|webp|gif)(?:[?#].*)?$", re.I)
IMGUR_RE = re.compile(r"^https?://(?:i\.)?imgur\.com/(?:a/|gallery/)?[A-Za-z0-9]+(?:\.(?:jpe?g|png|webp|gif))?$", re.I)


class Post(Item):
    board: str
    tag: str | None
    is_reply: bool
    nrec: int


class ArticleDetail(Item):
    board: str | None = None
    tag: str | None = None
    is_reply: bool = False
    push_count: int
    boo_count: int
    arrow_count: int
    net_score: int
    total_comments: int
    top_pushes: list[dict[str, str]]


def parse_nrec(text):
    """推減噓的淨值：爆＝100 以上記為 100；X1–X9＝噓多 10–90 記為 -10～-90；XX 記為 -100；空白記為 0。"""
    text = text.strip()
    if text == "爆":
        return 100
    if text.startswith("X"):
        return -100 if text == "XX" else -int(text[1:] or 1) * 10
    return int(text) if text.isdigit() else 0


def parse_title_flags(title):
    """回傳 (分類標籤, is_reply)；無方括號的 Re:/Fw: 標題亦正確判為 True。"""
    is_reply = bool(REPLY_RE.match(title))
    m = TAG_RE.match(title)
    return (m.group(1) if m else None), is_reply


def fetch(path, board):
    try:
        return http.get(BASE + path).text
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404 and "/search" not in path:
            raise SkillError(f"看板 {board} 不存在，或大小寫不對") from None
        raise


def parse_page(page, board):
    """回傳 (文章清單, 上一頁路徑)。置底公告（r-list-sep 之後）和已刪除文章不列入。"""
    tree = parse_html(page)
    container = tree.css_first("div.r-list-container")
    if container is None:
        raise SkillError("找不到文章列表區塊；網站結構可能改了")
    posts = []
    for node in container.iter():
        classes = (node.attributes.get("class") or "").split()
        if "r-list-sep" in classes:
            break
        if "r-ent" not in classes:
            continue
        link = node.css_first("div.title a")
        m = FILE_RE.search(link.attributes.get("href", "")) if link else None
        if not m:
            continue
        title = link.text(strip=True)
        tag, is_reply = parse_title_flags(title)
        posts.append(Post(
            id=link.attributes["href"].rsplit("/", 1)[-1].removesuffix(".html"),
            url=BASE + link.attributes["href"],
            title=title,
            author=node.css_first("div.author").text(strip=True),
            published_at=to_utc(int(m.group(1))),
            board=board,
            tag=tag,
            is_reply=is_reply,
            nrec=parse_nrec(node.css_first("div.nrec").text()),
        ))
    prev = next((a.attributes.get("href") for a in tree.css("div.btn-group-paging a")
                 if "上頁" in a.text() and a.attributes.get("href")), None)
    return posts, prev


def _extract_article_image(main, tree):
    for a in main.css("a[href]"):
        href = (a.attributes.get("href") or "").strip()
        if href and (IMG_EXT_RE.search(href) or IMGUR_RE.match(href)):
            return href
    for img in main.css("div.richcontent img[src], img[src]"):
        src = (img.attributes.get("src") or "").strip()
        if src:
            return src
    return og_image(tree)


def _parse_ptt_time(raw, url):
    if raw:
        normalized = re.sub(r"\s+", " ", raw.strip())
        try:
            return to_utc(datetime.strptime(normalized, "%a %b %d %H:%M:%S %Y"), assume=TPE)
        except ValueError:
            pass
    m = FILE_RE.search(url)
    return to_utc(int(m.group(1))) if m else None


def _summarize_body(raw_text, max_chars):
    body = re.split(r"\n--\s*(?:\n|$)|※\s*發信站:", raw_text, maxsplit=1)[0]
    lines = [re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in body.splitlines()]
    cleaned = "\n".join(ln for ln in lines if ln)
    if max_chars > 0 and len(cleaned) > max_chars:
        return cleaned[: max_chars - 1].rstrip() + "…"
    return cleaned


def parse_article(url, html, *, max_text_chars=800, max_top_pushes=10):
    """解析 PTT 文章內頁：回傳摘要、代表圖、精確推／噓／箭頭計數與前 N 則推文。"""
    tree = parse_html(html)
    main = tree.css_first("div#main-content")
    if main is None:
        raise SkillError("找不到文章內容區塊（#main-content）；網站結構可能改了")

    meta = {}
    for line in main.css("div.article-metaline, div.article-metaline-right"):
        tag_node = line.css_first("span.article-meta-tag")
        val_node = line.css_first("span.article-meta-value")
        if tag_node and val_node:
            meta[tag_node.text(strip=True)] = val_node.text(strip=True)

    push_count = boo_count = arrow_count = 0
    top_pushes = []
    for push in main.css("div.push"):
        ptag_node = push.css_first("span.push-tag")
        user_node = push.css_first("span.push-userid")
        content_node = push.css_first("span.push-content")
        time_node = push.css_first("span.push-ipdatetime")
        ptag = ptag_node.text(strip=True) if ptag_node else ""
        if ptag == "推":
            push_count += 1
        elif ptag == "噓":
            boo_count += 1
        elif ptag == "→":
            arrow_count += 1
        else:
            continue
        content = re.sub(r"^:\s*", "", content_node.text() if content_node else "").strip()
        if content and len(top_pushes) < max_top_pushes:
            entry = {"tag": ptag, "user": user_node.text(strip=True) if user_node else "", "content": content}
            if time_node and time_node.text(strip=True):
                entry["time"] = time_node.text(strip=True)
            top_pushes.append(entry)

    # 先移除推文區塊，確保代表圖與摘要只取自文章主體
    for push in main.css("div.push"):
        push.decompose()

    image_url = _extract_article_image(main, tree)

    for node in main.css("div.article-metaline, div.article-metaline-right, div.richcontent"):
        node.decompose()

    title = meta.get("標題") or ""
    tag, is_reply = parse_title_flags(title) if title else (None, False)
    raw_author = meta.get("作者")
    author = re.sub(r"\s*\([^)]*\)$", "", raw_author).strip() if raw_author else None
    board_match = BOARD_RE.search(url)
    board = meta.get("看板") or (board_match.group(1) if board_match else None)
    article_id = url.rsplit("/", 1)[-1].removesuffix(".html") if FILE_RE.search(url) else url

    return ArticleDetail(
        id=article_id,
        url=url,
        title=title or None,
        author=author,
        published_at=_parse_ptt_time(meta.get("時間"), url),
        board=board,
        tag=tag,
        is_reply=is_reply,
        text=_summarize_body(main.text(deep=True, separator="", strip=False), max_text_chars),
        image_url=image_url,
        push_count=push_count,
        boo_count=boo_count,
        arrow_count=arrow_count,
        net_score=push_count - boo_count,
        total_comments=push_count + boo_count + arrow_count,
        top_pushes=top_pushes,
    )


def cmd_list(args):
    path, out, seen, pages = f"/bbs/{args.board}/index.html", [], set(), 0
    lo = since_utc(args)
    while path and pages < args.max_pages:
        posts, path = parse_page(fetch(path, args.board), args.board)
        pages += 1
        for p in posts:
            if in_range(p.published_at, args) and p.id not in seen:
                seen.add(p.id)
                out.append(p)
        if lo and posts and all(p.published_at < lo for p in posts):  # 整頁都比 since 舊就停
            break
    return sorted(out, key=lambda p: p.published_at, reverse=True)


def cmd_search(args):
    out, seen = [], set()
    lo = since_utc(args)
    has_range = bool(getattr(args, "since", None) or getattr(args, "until", None))
    for page in range(1, args.max_pages + 1):
        try:
            posts, prev = parse_page(fetch(f"/bbs/{args.board}/search?{urlencode({'page': page, 'q': args.query})}",
                                           args.board), args.board)
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                if page == 1:
                    raise SkillError(f"看板 {args.board} 不存在，或大小寫不對") from None
                break  # 超過最後一頁
            raise
        for p in posts:
            if has_range and not in_range(p.published_at, args):
                continue
            if p.id not in seen:
                seen.add(p.id)
                out.append(p)
        if not posts or not prev:
            break
        if lo and all(p.published_at < lo for p in posts):  # 整頁都比 since 舊就提早停止翻頁
            break
    return sorted(out, key=lambda p: p.published_at, reverse=True)


def cmd_article(args):
    urls = refs(args, args.urls, "url")
    if not urls:
        raise SkillError("請給文章網址，或用 --from 指定檔案")
    max_chars = getattr(args, "max_chars", 800)
    top_pushes = getattr(args, "top_pushes", 10)

    def one(url):
        try:
            return parse_article(url, http.get(url).text, max_text_chars=max_chars, max_top_pushes=top_pushes)
        except SkillError as e:
            return {"input": url, "error": str(e)}
        except httpx.HTTPStatusError as e:
            return {"input": url, "error": f"HTTP {e.response.status_code}"}
        except httpx.TransportError as e:
            return {"input": url, "error": f"連線錯誤 {type(e).__name__}"}

    results = http.map(one, urls)
    return [r for r in results if isinstance(r, Item)], [r for r in results if isinstance(r, dict)]


def main():
    ap, sub = new_parser(__doc__)
    p = add_command(sub, "list", "看板最新文章列表，由新往舊翻頁", cmd_list)
    p.add_argument("board", help="看板英文名稱，大小寫要正確，例如 Japan_Travel")
    add_since_until(p)
    add_max_pages(p, 20, "頁數上限，每頁約 20 篇")

    p = add_command(sub, "search", "看板站內搜尋（支援 --since/--until 日期過濾與早停）", cmd_search)
    p.add_argument("board", help="看板英文名稱")
    p.add_argument("query", help="關鍵字（比對標題），或 PTT 搜尋語法：author:ID、recommend:N、thread:標題")
    add_since_until(p)
    add_max_pages(p, 1, "頁數上限，每頁約 20 篇")

    p = add_command(sub, "article", "文章內頁摘要、代表圖與精確推／噓／箭頭統計", cmd_article)
    p.add_argument("urls", nargs="*", help="PTT 文章網址")
    add_from(p, "url")
    p.add_argument("--max-chars", type=int, default=800, help="內文摘要字數上限（預設 800）")
    p.add_argument("--top-pushes", type=int, default=10, help="保留前 N 則推文（預設 10）")
    run("ptt", ap)


if __name__ == "__main__":
    main()
