"""步步日本（www.bubu-jp.com）文章、瀏覽數排行、竄升榜與分類標籤。

網站是 WordPress，文章與分類取自公開 REST API（/wp-json/wp/v2/），
瀏覽數取自 WordPress Popular Posts 外掛的公開 API（/wp-json/wordpress-popular-posts/v1/）。

  bubujp.py posts --since 2026-10-01 --search 紅葉 --max 100
  bubujp.py popular --range last7days --max 100
  bubujp.py rising --min-views 100 --max 50
  bubujp.py terms categories
"""
import html
from datetime import timezone

from skillkit import (Http, Item, add_command, add_max, add_since_until, new_parser, run, since_utc, strip_html,
                      to_utc, until_utc)

BASE = "https://www.bubu-jp.com/wp-json"
WPP_MAX_LIMIT = 100  # WordPress Popular Posts REST API 單次 limit 上限（超過 100 會回 HTTP 400）
http = Http(delay=0.5, timeout=60)


class Post(Item):
    category_ids: list[str]
    tag_ids: list[str]


class PopularPost(Item):
    category_ids: list[str]
    tag_ids: list[str]
    pageviews: int


class RisingPost(Item):
    category_ids: list[str]
    tag_ids: list[str]
    views_7d: int
    views_30d: int
    ratio_7d_30d: float
    acceleration: float


class Term(Item):
    name: str
    parent_id: str | None
    count: int


def plain(rendered):
    return strip_html(rendered, single_line=True)


def gmt(s):
    return to_utc(s, assume=timezone.utc)  # WordPress 的 *_gmt 沒有時區標記，但就是 UTC


def ids(xs):
    return [str(x) for x in xs or []]


def paged(path, max_items, **params):
    """WordPress 標準分頁：per_page 最多 100，總頁數在 X-WP-TotalPages。"""
    rows, page, total = [], 1, 1
    while page <= total and len(rows) < max_items:
        resp = http.get(f"{BASE}{path}", params={"per_page": min(100, max_items - len(rows)), "page": page, **params})
        rows += resp.json()
        total = int(resp.headers.get("X-WP-TotalPages", 1))
        page += 1
    return rows[:max_items]


def wp_time(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def fetch_popular(rng, max_items, *, days=None, fresh=False, category=None):
    extra = {}
    if days:
        rng, extra = "custom", {"time_unit": "day", "time_quantity": days}
    clamped = min(WPP_MAX_LIMIT, max(1, int(max_items)))
    data = http.get(f"{BASE}/wordpress-popular-posts/v1/popular-posts", params={
        "range": rng, "limit": clamped, "freshness": 1 if fresh else None,
        "taxonomy": "category" if category else None, "term_id": category,
        "_fields": "id,date_gmt,link,title,categories,tags,pageviews", **extra}).json()
    return [PopularPost(id=str(p["id"]), url=p["link"],
                        title=plain(p["title"]["rendered"] if isinstance(p.get("title"), dict) else p.get("title")),
                        published_at=gmt(p.get("date_gmt")), category_ids=ids(p.get("categories")),
                        tag_ids=ids(p.get("tags")), pageviews=int(p["pageviews"])) for p in data]


def _coerce_popular(item):
    if isinstance(item, PopularPost):
        return item
    return PopularPost(
        id=str(item["id"]), url=item.get("url") or item.get("link"), title=item.get("title"),
        published_at=item.get("published_at"),
        category_ids=ids(item.get("category_ids") or item.get("categories")),
        tag_ids=ids(item.get("tag_ids") or item.get("tags")), pageviews=int(item["pageviews"]),
    )


def compute_rising(last7, last30, min_views=100):
    """比對 last7days 與 last30days 排行，計算 7d/30d 佔比與加速倍率並依 acceleration 降冪排序。"""
    posts_30 = {p.id: p for p in (_coerce_popular(x) for x in last30)}
    baseline = 7.0 / 30.0
    out, seen = [], set()
    for raw in last7:
        p7 = _coerce_popular(raw)
        if p7.id in seen or p7.pageviews < min_views:
            continue
        p30 = posts_30.get(p7.id)
        if p30 is None or p30.pageviews <= 0:
            continue
        seen.add(p7.id)
        raw_ratio = p7.pageviews / p30.pageviews
        out.append(RisingPost(
            id=p7.id, url=p7.url or p30.url, title=p7.title or p30.title,
            published_at=p7.published_at or p30.published_at,
            category_ids=p7.category_ids or p30.category_ids,
            tag_ids=p7.tag_ids or p30.tag_ids,
            views_7d=p7.pageviews, views_30d=p30.pageviews,
            ratio_7d_30d=round(raw_ratio, 4),
            acceleration=round(raw_ratio / baseline, 2),
        ))
    return sorted(out, key=lambda r: (r.acceleration, r.views_7d), reverse=True)


def cmd_posts(args):
    rows = paged("/wp/v2/posts", args.max, search=args.search, after=wp_time(since_utc(args)),
                 before=wp_time(until_utc(args)), categories=args.category, tags=args.tag,
                 _fields="id,date_gmt,modified_gmt,link,title,excerpt,categories,tags")
    return [Post(id=str(p["id"]), url=p["link"], title=plain(p["title"]["rendered"]),
                 published_at=gmt(p["date_gmt"]), modified_at=gmt(p["modified_gmt"]),
                 category_ids=ids(p["categories"]), tag_ids=ids(p["tags"]),
                 description=plain(p["excerpt"]["rendered"])) for p in rows]


def cmd_popular(args):
    return fetch_popular(args.range, args.max, days=args.days, fresh=args.fresh, category=args.category)


def cmd_rising(args):
    limit = min(WPP_MAX_LIMIT, max(args.fetch_limit, args.max))
    last7 = fetch_popular("last7days", limit, category=args.category)
    last30 = fetch_popular("last30days", limit, category=args.category)
    return compute_rising(last7, last30, min_views=args.min_views)[:args.max]


def cmd_terms(args):
    rows = paged(f"/wp/v2/{args.kind}", 10_000, _fields="id,name,parent,count")
    return [Term(id=str(r["id"]), name=html.unescape(r["name"]),
                 parent_id=str(r["parent"]) if r.get("parent") else None, count=r["count"]) for r in rows]


def main():
    ap, sub = new_parser(__doc__)
    p = add_command(sub, "posts", "文章清單（/wp/v2/posts），由新到舊", cmd_posts)
    add_max(p, 100, "篇數上限，每 100 篇一頁")
    p.add_argument("--search", help="站內搜尋關鍵字（比對標題和內文）")
    add_since_until(p)
    p.add_argument("--category", help="分類 ID，多個用逗號分隔")
    p.add_argument("--tag", help="標籤 ID，多個用逗號分隔")

    p = add_command(sub, "popular", "瀏覽數排行（WordPress Popular Posts），依 pageviews 由高到低", cmd_popular)
    p.add_argument("--range", choices=["last24hours", "last7days", "last30days", "all"], default="last7days")
    p.add_argument("--days", type=int, help="改用自訂區間：最近 N 天（會覆蓋 --range）")
    add_max(p, WPP_MAX_LIMIT, f"篇數上限（WPP API 上限 {WPP_MAX_LIMIT}）")
    p.add_argument("--fresh", action="store_true", help="只列在統計區間內發布的文章")
    p.add_argument("--category", help="分類 ID，多個用逗號分隔；前面加 - 代表排除")

    p = add_command(sub, "rising", "竄升榜（比對 last7days 與 last30days 加速倍率），依 acceleration 由高到低",
                    cmd_rising)
    p.add_argument("--min-views", type=int, default=100, help="7 日最低瀏覽數門檻（預設 100）")
    add_max(p, 50, "篇數上限")
    p.add_argument("--fetch-limit", type=int, default=WPP_MAX_LIMIT,
                   help=f"各排行抓取上限（預設 {WPP_MAX_LIMIT}，WPP API 上限 {WPP_MAX_LIMIT}）")
    p.add_argument("--category", help="分類 ID，多個用逗號分隔；前面加 - 代表排除")

    p = add_command(sub, "terms", "分類或標籤清單", cmd_terms)
    p.add_argument("kind", choices=["categories", "tags"])
    run("bubujp", ap)


if __name__ == "__main__":
    main()
