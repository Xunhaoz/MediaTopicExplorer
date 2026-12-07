"""MediaTopicExplorer 正式 `.claude/skills/` 離線單元測試套件。

全程使用 unittest + httpx.MockTransport，零真實網路請求，直接測試正式環境的
`skillkit` 與 7 支資料來源腳本（ptt、youtube、bubujp、funliday、matcha、prtimes、brave）。
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from pydantic import ValidationError

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = REPO_ROOT / ".claude" / "skills"

# 確保可從任何目錄執行（包含 unittest discover -s tests）
if str(SKILLS_DIR) not in sys.path:
    sys.path.insert(0, str(SKILLS_DIR))

from skillkit import (  # noqa: E402
    Http,
    Item,
    SkillError,
    add_command,
    dump_envelope,
    new_parser,
    og_image,
    parse_retry_after,
    strip_html,
)


def _load_skill(skill: str, script: str | None = None):
    mod_name = f"mte_skill_{skill}"
    if mod_name in sys.modules:
        return sys.modules[mod_name]
    path = SKILLS_DIR / skill / "scripts" / f"{script or skill}.py"
    spec = importlib.util.spec_from_file_location(mod_name, path)
    assert spec and spec.loader, f"Cannot load {path}"
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


ptt = _load_skill("ptt")
yt = _load_skill("youtube", "yt")
bubujp = _load_skill("bubujp")
funliday = _load_skill("funliday")
matcha = _load_skill("matcha")
prtimes = _load_skill("prtimes")
brave = _load_skill("brave")


def _mock_http(handler, *, concurrency: int = 1, max_attempts: int = 3, max_retry_after: float = 60.0, sleep=None):
    return Http(
        delay=0.0,
        concurrency=concurrency,
        transport=httpx.MockTransport(handler),
        max_attempts=max_attempts,
        max_retry_after=max_retry_after,
        sleep=sleep or (lambda _s: None),
    )


# =====================================================================
# 1. skillkit 核心測試
# =====================================================================

class TestSkillkit(unittest.TestCase):
    def test_item_image_url_and_extra_forbid(self):
        unset = Item(id="1", title="無圖")
        self.assertNotIn("image_url", unset.dump())

        with_img = Item(id="2", title="有圖", image_url="https://example.com/a.jpg")
        self.assertEqual(with_img.dump()["image_url"], "https://example.com/a.jpg")

        explicit_none = Item(id="3", image_url=None)
        self.assertIn("image_url", explicit_none.dump())
        self.assertIsNone(explicit_none.dump()["image_url"])

        with self.assertRaises(ValidationError):
            Item(id="4", unknown_field="oops")

    def test_og_image_priority_and_fallback(self):
        html_both = """
        <html><head>
          <meta property="og:image" content="https://cdn.example.com/og.jpg">
          <meta name="twitter:image" content="https://cdn.example.com/tw.jpg">
        </head></html>
        """
        self.assertEqual(og_image(html_both), "https://cdn.example.com/og.jpg")

        html_tw_only = """
        <html><head>
          <meta property="og:image" content="   ">
          <meta name="twitter:image" content="https://cdn.example.com/tw.jpg">
        </head></html>
        """
        self.assertEqual(og_image(html_tw_only), "https://cdn.example.com/tw.jpg")
        self.assertIsNone(og_image("<html><head><title>no image</title></head></html>"))

    def test_strip_html_cleans_tags_entities_and_scripts(self):
        self.assertEqual(strip_html("<strong>東京</strong>紅葉 &amp; 櫻花"), "東京紅葉 & 櫻花")
        self.assertEqual(strip_html("Hello <strong>world</strong> &amp; <em>friends</em>!"), "Hello world & friends!")
        self.assertEqual(strip_html("<p>第一段</p><p>第二段</p>"), "第一段\n第二段")
        self.assertEqual(strip_html("<p>第一段</p><p>第二段</p>", single_line=True), "第一段 第二段")
        self.assertEqual(strip_html("<div>正文<script>evil()</script><style>.x{}</style>結束</div>"), "正文結束")
        self.assertEqual(strip_html(None), "")
        self.assertEqual(strip_html(""), "")

    def test_http_respects_retry_after_on_429_and_context_manager(self):
        calls = 0
        sleeps: list[float] = []

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            if calls == 1:
                return httpx.Response(429, headers={"Retry-After": "4"}, text="rate limited")
            return httpx.Response(200, json={"ok": True})

        with _mock_http(handler, sleep=sleeps.append) as client:
            resp = client.get("https://example.test/api")
            self.assertEqual(resp.json(), {"ok": True})
            self.assertFalse(client.client.is_closed)

        self.assertTrue(client.client.is_closed)
        self.assertEqual(calls, 2)
        self.assertEqual(sleeps, [4.0])

    def test_http_retry_after_zero_cap_and_404_no_retry(self):
        self.assertEqual(parse_retry_after("0"), 0.0)
        self.assertEqual(parse_retry_after(" 12 "), 12.0)
        self.assertIsNone(parse_retry_after("invalid"))

        attempts = 0
        sleeps: list[float] = []

        def h_zero(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                return httpx.Response(429, headers={"Retry-After": "0"})
            return httpx.Response(200, text="ok")

        with _mock_http(h_zero, sleep=sleeps.append) as client:
            self.assertEqual(client.get("https://example.test/z").text, "ok")
        self.assertEqual(sleeps, [0.0])

        cap_attempts = 0
        cap_sleeps: list[float] = []

        def h_cap(request: httpx.Request) -> httpx.Response:
            nonlocal cap_attempts
            cap_attempts += 1
            if cap_attempts == 1:
                return httpx.Response(429, headers={"Retry-After": "999"})
            return httpx.Response(200, text="capped")

        with _mock_http(h_cap, max_retry_after=30.0, sleep=cap_sleeps.append) as client:
            self.assertEqual(client.get("https://example.test/cap").text, "capped")
        self.assertEqual(cap_sleeps, [30.0])

        n404 = 0

        def h_404(request: httpx.Request) -> httpx.Response:
            nonlocal n404
            n404 += 1
            return httpx.Response(404, text="missing")

        with _mock_http(h_404) as client:
            with self.assertRaises(httpx.HTTPStatusError):
                client.get("https://example.test/missing")
        self.assertEqual(n404, 1)

    def test_dump_envelope_compact_and_cli_flag_positions(self):
        fixed_now = datetime(2026, 11, 23, 12, 0, 0, tzinfo=timezone.utc)
        items = [
            Item(
                id=f"item-{i}",
                url=f"https://example.com/articles/{i}",
                title=f"東京紅葉與機票趨勢分析 #{i}",
                author="chictrip",
                published_at=fixed_now,
                categories=["tokyo", "autumn"],
                tags=["紅葉", "機票", "自由行"],
                description="日本旅遊話題摘要與最新現場情報。",
                image_url=f"https://cdn.example.com/img/{i}.jpg",
            )
            for i in range(15)
        ]
        pretty = dump_envelope("demo", "list", items, params={"max": 15}, compact=False, fetched_at=fixed_now)
        compact = dump_envelope("demo", "list", items, params={"max": 15}, compact=True, fetched_at=fixed_now)

        self.assertIn("\n", pretty)
        self.assertNotIn("\n", compact)
        self.assertEqual(json.loads(pretty), json.loads(compact))
        self.assertNotIn("warnings", json.loads(compact))

        savings = 1.0 - (len(compact) / len(pretty))
        self.assertGreaterEqual(savings, 0.15, f"Expected >=15% savings, got {savings:.1%}")

        with_warn = dump_envelope("demo", "list", items[:1], compact=True, warnings=["note"])
        self.assertEqual(json.loads(with_warn)["warnings"], ["note"])

        # 驗證 --compact 放在指令前或後皆生效
        ap, sub = new_parser("doc")
        add_command(sub, "go", "go", lambda a: [])
        self.assertFalse(ap.parse_args(["go"]).compact)
        self.assertTrue(ap.parse_args(["go", "--compact"]).compact)
        self.assertTrue(ap.parse_args(["--compact", "go"]).compact)


# =====================================================================
# 2. ptt.py 測試
# =====================================================================

class TestPtt(unittest.TestCase):
    def test_is_reply_bug_fixed_for_bracketless_re_and_fw(self):
        page = """
        <div class="r-list-container action-bar-margin bbs-screen">
          <div class="r-ent">
            <div class="nrec"><span class="hl f3">12</span></div>
            <div class="title"><a href="/bbs/Japan_Travel/M.1763800100.A.001.html">Re: 無方括號回覆標題</a></div>
            <div class="meta"><div class="author">alice</div></div>
          </div>
          <div class="r-ent">
            <div class="nrec"><span class="hl f2">5</span></div>
            <div class="title"><a href="/bbs/Japan_Travel/M.1763800200.A.002.html">Fw: 轉錄無括號文章</a></div>
            <div class="meta"><div class="author">bob</div></div>
          </div>
          <div class="r-ent">
            <div class="nrec"><span class="hl f1">爆</span></div>
            <div class="title"><a href="/bbs/Japan_Travel/M.1763800300.A.003.html">re: [問題] 小寫回覆含標籤</a></div>
            <div class="meta"><div class="author">carol</div></div>
          </div>
          <div class="r-ent">
            <div class="nrec"><span class="hl f3">28</span></div>
            <div class="title"><a href="/bbs/Japan_Travel/M.1763800400.A.004.html">[遊記] 東京秋季銀杏散策</a></div>
            <div class="meta"><div class="author">dave</div></div>
          </div>
          <div class="r-list-sep"></div>
          <div class="r-ent">
            <div class="nrec"></div>
            <div class="title"><a href="/bbs/Japan_Travel/M.1760000000.A.999.html">[公告] 置底不應收錄</a></div>
            <div class="meta"><div class="author">mod</div></div>
          </div>
        </div>
        """
        posts, _ = ptt.parse_page(page, "Japan_Travel")
        self.assertEqual(len(posts), 4)
        by_id = {p.id: p for p in posts}
        self.assertTrue(by_id["M.1763800100.A.001"].is_reply)
        self.assertIsNone(by_id["M.1763800100.A.001"].tag)
        self.assertTrue(by_id["M.1763800200.A.002"].is_reply)
        self.assertIsNone(by_id["M.1763800200.A.002"].tag)
        self.assertTrue(by_id["M.1763800300.A.003"].is_reply)
        self.assertEqual(by_id["M.1763800300.A.003"].tag, "問題")
        self.assertEqual(by_id["M.1763800300.A.003"].nrec, 100)
        self.assertFalse(by_id["M.1763800400.A.004"].is_reply)
        self.assertEqual(by_id["M.1763800400.A.004"].tag, "遊記")

    def test_search_since_until_filters_and_stops_early(self):
        ts_nov22 = int(datetime(2026, 11, 22, 4, 0, tzinfo=timezone.utc).timestamp())
        ts_nov20 = int(datetime(2026, 11, 20, 4, 0, tzinfo=timezone.utc).timestamp())
        ts_nov18 = int(datetime(2026, 11, 18, 4, 0, tzinfo=timezone.utc).timestamp())
        ts_nov10 = int(datetime(2026, 11, 10, 4, 0, tzinfo=timezone.utc).timestamp())

        def make_html(entries: list[tuple[int, str]], has_prev: bool) -> str:
            rows = "\n".join(
                f'<div class="r-ent"><div class="nrec">10</div>'
                f'<div class="title"><a href="/bbs/Japan_Travel/M.{ts}.A.AA1.html">{title}</a></div>'
                f'<div class="meta"><div class="author">u1</div></div></div>'
                for ts, title in entries
            )
            prev_link = '<a href="/bbs/Japan_Travel/search?page=2&q=紅葉">‹ 上頁</a>' if has_prev else ""
            return f'<div class="btn-group-paging">{prev_link}</div><div class="r-list-container">{rows}</div>'

        pages_requested: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            page = request.url.params.get("page", "1")
            pages_requested.append(page)
            if page == "1":
                return httpx.Response(200, text=make_html([(ts_nov22, "[遊記] 11/22"), (ts_nov20, "[遊記] 11/20")], True))
            if page == "2":
                return httpx.Response(200, text=make_html([(ts_nov18, "[遊記] 11/18"), (ts_nov10, "[遊記] 11/10")], True))
            raise AssertionError("Should have stopped early before page 3!")

        args = SimpleNamespace(board="Japan_Travel", query="紅葉", since=date(2026, 11, 19),
                               until=date(2026, 11, 21), max_pages=5)
        with _mock_http(handler) as client, patch.object(ptt, "http", client):
            posts = ptt.cmd_search(args)

        self.assertEqual(pages_requested, ["1", "2"])
        self.assertEqual([p.title for p in posts], ["[遊記] 11/20"])

    def test_article_parser_and_cmd_article_with_from_and_error_isolation(self):
        good_url = "https://www.ptt.cc/bbs/Japan_Travel/M.1763872496.A.123.html"
        broken_url = "https://www.ptt.cc/bbs/Japan_Travel/M.1763872501.A.223.html"
        missing_url = "https://www.ptt.cc/bbs/Japan_Travel/M.1763872502.A.224.html"

        good_html = """
        <html><body>
        <div id="main-content" class="bbs-screen bbs-content">
          <div class="article-metaline"><span class="article-meta-tag">作者</span><span class="article-meta-value">traveler (旅人)</span></div>
          <div class="article-metaline-right"><span class="article-meta-tag">看板</span><span class="article-meta-value">Japan_Travel</span></div>
          <div class="article-metaline"><span class="article-meta-tag">標題</span><span class="article-meta-value">Re: 京成 Skyliner 現場排隊實測</span></div>
          <div class="article-metaline"><span class="article-meta-tag">時間</span><span class="article-meta-value">Mon Nov 23 12:34:56 2026</span></div>
          今天實測成田機場第二航廈現場自動售票機，五分鐘就拿到票。
          <a href="https://i.imgur.com/SkyLiner99.webp">https://i.imgur.com/SkyLiner99.webp</a>
          <div class="richcontent"><img src="https://cache.ptt.cc/c/https/i.imgur.com/SkyLiner99.webp"></div>
          --
          <span class="f2">※ 發信站: 批踢踢實業坊(ptt.cc), 來自: 1.2.3.4</span>
          <div class="push"><span class="hl push-tag">推 </span><span class="push-userid">u1</span><span class="push-content">: 感謝最新回報！</span><span class="push-ipdatetime">11/23 12:40</span></div>
          <div class="push"><span class="hl push-tag">推 </span><span class="push-userid">u2</span><span class="push-content">: 售票機可以刷西瓜卡嗎？</span><span class="push-ipdatetime">11/23 12:41</span></div>
          <div class="push"><span class="hl push-tag">推 </span><span class="push-userid">u3</span><span class="push-content">: 現場買很快</span><span class="push-ipdatetime">11/23 12:42</span></div>
          <div class="push"><span class="f1 hl push-tag">噓 </span><span class="push-userid">u4</span><span class="push-content">: 官網還是掛著很煩</span><span class="push-ipdatetime">11/23 12:45</span></div>
          <div class="push"><span class="f1 hl push-tag">→ </span><span class="push-userid">u1</span><span class="push-content">: <a href="https://i.imgur.com/comment_meme.jpg">圖</a> 補充可以刷卡</span><span class="push-ipdatetime">11/23 12:46</span></div>
          <div class="push"><span class="f1 hl push-tag">→ </span><span class="push-userid">u5</span><span class="push-content">: 推文附圖不該被當成文章首圖</span><span class="push-ipdatetime">11/23 12:47</span></div>
        </div>
        </body></html>
        """

        def handler(request: httpx.Request) -> httpx.Response:
            u = str(request.url)
            if u == good_url:
                return httpx.Response(200, text=good_html)
            if u == broken_url:
                return httpx.Response(200, text="<html><body>no main content</body></html>")
            return httpx.Response(404, text="not found")

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump({"items": [{"url": good_url}, {"url": broken_url}]}, f)
            tmp_path = f.name

        try:
            args = SimpleNamespace(urls=[missing_url], from_file=tmp_path, max_chars=800, top_pushes=10)
            with _mock_http(handler) as client, patch.object(ptt, "http", client):
                items, errors = ptt.cmd_article(args)
        finally:
            os.unlink(tmp_path)

        self.assertEqual(len(items), 1)
        detail = items[0]
        self.assertEqual(detail.id, "M.1763872496.A.123")
        self.assertEqual(detail.author, "traveler")
        self.assertTrue(detail.is_reply)
        self.assertEqual(detail.image_url, "https://i.imgur.com/SkyLiner99.webp")
        self.assertIn("自動售票機", detail.text)
        self.assertNotIn("發信站", detail.text)
        self.assertEqual(detail.push_count, 3)
        self.assertEqual(detail.boo_count, 1)
        self.assertEqual(detail.arrow_count, 2)
        self.assertEqual(detail.net_score, 2)
        self.assertEqual(detail.total_comments, 6)
        self.assertEqual(detail.top_pushes[0]["content"], "感謝最新回報！")
        self.assertEqual({e["input"] for e in errors}, {broken_url, missing_url})


# =====================================================================
# 3. yt.py 測試
# =====================================================================

class TestYouTube(unittest.TestCase):
    def setUp(self):
        yt.reset_auth()

    def tearDown(self):
        yt.reset_auth()

    @staticmethod
    def _channel_item(cid: str, handle: str | None = None) -> dict:
        return {
            "id": cid,
            "snippet": {
                "title": f"Channel {cid[-4:]}",
                "publishedAt": "2020-01-01T00:00:00Z",
                "description": "travel channel",
                "customUrl": handle or f"@ch_{cid[-4:]}",
                "thumbnails": {"high": {"url": f"https://yt3.ggpht.com/{cid}.jpg"}},
            },
            "statistics": {"subscriberCount": "12000", "videoCount": "80", "viewCount": "500000"},
            "contentDetails": {"relatedPlaylists": {"uploads": "UU" + cid[2:]}},
        }

    def test_channels_batches_55_uc_ids_into_exactly_2_requests(self):
        uc_ids = [f"UC{i:022d}" for i in range(55)]
        requests_seen: list[dict[str, str]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            params = dict(request.url.params)
            requests_seen.append(params)
            ids = params["id"].split(",")
            return httpx.Response(200, json={"items": [self._channel_item(cid) for cid in ids]})

        args = SimpleNamespace(channels=uc_ids, from_file=None)
        with patch.dict(os.environ, {"YOUTUBE_API_KEY": "test-key"}):
            with _mock_http(handler, concurrency=4) as client, patch.object(yt, "http", client):
                channels, errors = yt.cmd_channels(args)

        self.assertEqual(len(requests_seen), 2, f"Expected 2 HTTP calls for 55 UC IDs, got {len(requests_seen)}")
        self.assertEqual(sorted(len(p["id"].split(",")) for p in requests_seen), [5, 50])
        self.assertEqual(len(channels), 55)
        self.assertEqual(errors, [])

    def test_channels_from_search_json_mixed_with_handle_and_invalid(self):
        uc_a = "UC" + "A" * 22
        uc_b = "UC" + "B" * 22
        uc_handle = "UC" + "H" * 22
        search_output = {
            "source": "youtube",
            "command": "search",
            "items": [
                {"id": "vid11111111", "channel_id": uc_a},
                {"id": "vid22222222", "channel_id": uc_a},
                {"id": "vid33333333", "channel_id": uc_b},
            ],
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(search_output, f)
            tmp_path = f.name

        calls: list[dict[str, str]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            params = dict(request.url.params)
            calls.append(params)
            if "id" in params:
                return httpx.Response(200, json={"items": [self._channel_item(c) for c in params["id"].split(",")]})
            if params.get("forHandle") == "@chictrip":
                return httpx.Response(200, json={"items": [self._channel_item(uc_handle, "@chictrip")]})
            return httpx.Response(200, json={"items": []})

        try:
            args = SimpleNamespace(channels=["@chictrip", "bad-input"], from_file=tmp_path)
            with patch.dict(os.environ, {"YOUTUBE_API_KEY": "test-key"}):
                with _mock_http(handler, concurrency=2) as client, patch.object(yt, "http", client):
                    channels, errors = yt.cmd_channels(args)
        finally:
            os.unlink(tmp_path)

        self.assertEqual(len(calls), 2)
        self.assertEqual([c.id for c in channels], [uc_handle, uc_a, uc_b])
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["input"], "bad-input")

    def test_search_html_unescape_and_image_url(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={
                "items": [{
                    "id": {"videoId": "dQw4w9WgXcQ"},
                    "snippet": {
                        "title": "Tokyo&#39;s Best &quot;Autumn&quot; &amp; Food",
                        "description": "Don&#39;t miss Kyoto &amp; Nara &lt;2026&gt;",
                        "publishedAt": "2026-11-20T00:00:00Z",
                        "channelId": "UC" + "C" * 22,
                        "channelTitle": "Tom &amp; Jerry Travel",
                    },
                }],
            })

        args = SimpleNamespace(query="tokyo", max=10, order="relevance", since=None, until=None,
                               region=None, lang=None, duration="any", channel=None)
        with patch.dict(os.environ, {"YOUTUBE_API_KEY": "test-key"}):
            with _mock_http(handler) as client, patch.object(yt, "http", client):
                videos = yt.cmd_search(args)

        self.assertEqual(len(videos), 1)
        self.assertEqual(videos[0].title, 'Tokyo\'s Best "Autumn" & Food')
        self.assertEqual(videos[0].description, "Don't miss Kyoto & Nara <2026>")
        self.assertEqual(videos[0].channel_title, "Tom & Jerry Travel")
        self.assertEqual(videos[0].image_url, "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg")

    def test_video_stats_image_url_and_views_per_day(self):
        now = datetime(2026, 11, 23, 0, 0, 0, tzinfo=timezone.utc)
        item_10d = {
            "id": "abc12345678",
            "snippet": {
                "title": "北海道自駕攻略",
                "publishedAt": "2026-11-13T00:00:00Z",
                "channelId": "UC" + "D" * 22,
                "channelTitle": "Travel TW",
            },
            "statistics": {"viewCount": "25000", "likeCount": "900"},
            "contentDetails": {"duration": "PT12M30S"},
        }
        stats = yt.to_stats(item_10d, now=now)
        self.assertEqual(stats.image_url, "https://i.ytimg.com/vi/abc12345678/hqdefault.jpg")
        self.assertEqual(stats.views_per_day, 2500.0)
        self.assertEqual(stats.duration_seconds, 750)
        self.assertIsNone(stats.comments)

        item_2h = {**item_10d, "id": "xyz98765432",
                   "snippet": {**item_10d["snippet"], "publishedAt": "2026-11-22T22:00:00Z"}}
        self.assertEqual(yt.to_stats(item_2h, now=now).views_per_day, 25000.0)

    def test_auth_initialization_is_thread_safe_singleton(self):
        init_count = 0
        count_lock = threading.Lock()
        barrier = threading.Barrier(8)

        class SlowAuth(yt.Auth):
            def __init__(self):
                nonlocal init_count
                time.sleep(0.02)
                with count_lock:
                    init_count += 1
                self.api_key = "k"
                self.creds = None
                self.lock = threading.Lock()

        def worker():
            barrier.wait()
            return yt.get_auth()

        with patch.object(yt, "Auth", SlowAuth):
            with ThreadPoolExecutor(max_workers=8) as ex:
                instances = list(ex.map(lambda _: worker(), range(8)))

        self.assertEqual(init_count, 1)
        self.assertEqual(len({id(inst) for inst in instances}), 1)

    def test_api_key_sent_via_header_not_query_param(self):
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return httpx.Response(200, json={"items": []})

        with patch.dict(os.environ, {"YOUTUBE_API_KEY": "  proxy-secret-key  "}):
            with _mock_http(handler) as client, patch.object(yt, "http", client):
                yt.api("videos", part="snippet", id="dQw4w9WgXcQ")

        self.assertEqual(len(captured), 1)
        req = captured[0]
        self.assertEqual(req.headers.get("X-Goog-Api-Key"), "proxy-secret-key")
        self.assertNotIn("key", req.url.params)

    def test_api_non_json_error_and_missing_auth_hint(self):
        def handler_html(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(403, text="<html>Forbidden by proxy</html>")

        with patch.dict(os.environ, {"YOUTUBE_API_KEY": "   ", "YOUTUBE_CREDENTIALS": ""}, clear=False):
            with patch.object(yt, "DEFAULT_CREDENTIALS", Path("/nonexistent/youtube-sa.json")):
                with _mock_http(handler_html) as client, patch.object(yt, "http", client):
                    with self.assertRaises(yt.YouTubeError) as ctx:
                        yt.api("videos", part="snippet", id="dQw4w9WgXcQ")

        self.assertIn("403", str(ctx.exception))
        self.assertIn("Forbidden by proxy", str(ctx.exception))
        self.assertIn("X-Goog-Api-Key", str(ctx.exception))

    def test_uploads_isolates_playlist_not_found(self):
        uc_ok = "UC" + "1" * 22
        uc_empty = "UC" + "2" * 22

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/channels"):
                return httpx.Response(200, json={"items": [
                    self._channel_item(uc_ok),
                    self._channel_item(uc_empty),
                ]})
            if request.url.params.get("playlistId") == "UU" + uc_empty[2:]:
                return httpx.Response(404, json={
                    "error": {
                        "message": "The playlist identified with the request's playlistId parameter cannot be found.",
                        "errors": [{"reason": "playlistNotFound"}],
                    }
                })
            return httpx.Response(200, json={"items": [{
                "snippet": {"title": "東京冬旅", "publishedAt": "2026-12-01T00:00:00Z"},
                "contentDetails": {"videoId": "vid00000001", "videoPublishedAt": "2026-12-01T00:00:00Z"},
            }]})

        args = SimpleNamespace(channels=[uc_ok, uc_empty], from_file=None, max=10, since=None, until=None)
        with patch.dict(os.environ, {"YOUTUBE_API_KEY": "test-key"}):
            with _mock_http(handler, concurrency=2) as client, patch.object(yt, "http", client):
                videos, errors = yt.cmd_uploads(args)

        self.assertEqual([v.id for v in videos], ["vid00000001"])
        self.assertEqual(errors, [{"input": uc_empty, "error": "playlistNotFound"}])

    def test_routine_yt_channels_manifest_loads_valid_uc_ids(self):
        manifest = REPO_ROOT / "routine" / "yt_channels.json"
        self.assertTrue(manifest.is_file())
        data = json.loads(manifest.read_text(encoding="utf-8"))
        items = data.get("items", [])
        self.assertGreaterEqual(len(items), 20)
        ids = yt.refs(SimpleNamespace(from_file=str(manifest)), [], "channel_id")
        self.assertEqual(len(ids), len(items))
        self.assertEqual(len(ids), len(set(ids)))
        for cid in ids:
            self.assertRegex(cid, r"^UC[\w-]{22}$")


# =====================================================================
# 4. bubujp.py 測試
# =====================================================================

class TestBubujp(unittest.TestCase):
    def test_compute_rising_merges_filters_and_sorts_by_acceleration(self):
        last7 = [
            bubujp.PopularPost(id="1", url="https://bubu/1", title="穩定長青", category_ids=["1"], tag_ids=[], pageviews=700),
            bubujp.PopularPost(id="2", url="https://bubu/2", title="突然爆紅", category_ids=["2"], tag_ids=[], pageviews=2100),
            bubujp.PopularPost(id="3", url="https://bubu/3", title="低量雜訊", category_ids=["3"], tag_ids=[], pageviews=80),
            bubujp.PopularPost(id="4", url="https://bubu/4", title="新進衝刺", category_ids=["4"], tag_ids=[], pageviews=500),
            bubujp.PopularPost(id="5", url="https://bubu/5", title="僅在7d", category_ids=["5"], tag_ids=[], pageviews=400),
        ]
        last30 = [
            bubujp.PopularPost(id="1", url="https://bubu/1", title="穩定長青", category_ids=["1"], tag_ids=[], pageviews=3000),
            bubujp.PopularPost(id="2", url="https://bubu/2", title="突然爆紅", category_ids=["2"], tag_ids=[], pageviews=3000),
            bubujp.PopularPost(id="3", url="https://bubu/3", title="低量雜訊", category_ids=["3"], tag_ids=[], pageviews=80),
            bubujp.PopularPost(id="4", url="https://bubu/4", title="新進衝刺", category_ids=["4"], tag_ids=[], pageviews=500),
        ]

        rising = bubujp.compute_rising(last7, last30, min_views=100)
        self.assertEqual([r.id for r in rising], ["4", "2", "1"])
        self.assertEqual(rising[0].views_7d, 500)
        self.assertEqual(rising[0].views_30d, 500)
        self.assertAlmostEqual(rising[0].ratio_7d_30d, 1.0, places=4)
        self.assertEqual(rising[0].acceleration, 4.29)
        self.assertEqual(rising[1].acceleration, 3.0)
        self.assertEqual(rising[2].acceleration, 1.0)

    def test_cmd_rising_end_to_end_mocked(self):
        seen_limits: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen_limits.append(request.url.params.get("limit", ""))
            if request.url.params.get("range") == "last7days":
                return httpx.Response(200, json=[
                    {"id": 10, "link": "https://bubu/10", "title": {"rendered": "<b>Suica</b> 新政策"}, "pageviews": 1400, "categories": [1], "tags": []},
                    {"id": 11, "link": "https://bubu/11", "title": {"rendered": "京都老攻略"}, "pageviews": 350, "categories": [2], "tags": []},
                ])
            return httpx.Response(200, json=[
                {"id": 10, "link": "https://bubu/10", "title": {"rendered": "<b>Suica</b> 新政策"}, "pageviews": 2000, "categories": [1], "tags": []},
                {"id": 11, "link": "https://bubu/11", "title": {"rendered": "京都老攻略"}, "pageviews": 1500, "categories": [2], "tags": []},
            ])

        args = SimpleNamespace(min_views=100, max=10, fetch_limit=200, category=None)
        with _mock_http(handler) as client, patch.object(bubujp, "http", client):
            rising = bubujp.cmd_rising(args)

        self.assertEqual(seen_limits, ["100", "100"])
        self.assertEqual([r.id for r in rising], ["10", "11"])
        self.assertEqual(rising[0].title, "Suica 新政策")
        self.assertEqual(rising[0].acceleration, 3.0)
        self.assertEqual(rising[1].acceleration, 1.0)

    def test_fetch_popular_clamps_limit_to_wpp_max_100(self):
        seen_limits: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen_limits.append(request.url.params.get("limit", ""))
            if int(request.url.params.get("limit", "0")) > 100:
                return httpx.Response(400, text="limit must be <= 100")
            return httpx.Response(200, json=[
                {"id": 1, "link": "https://bubu/1", "title": "東京攻略", "pageviews": 500, "categories": [], "tags": []},
            ])

        with _mock_http(handler) as client, patch.object(bubujp, "http", client):
            posts = bubujp.fetch_popular("last7days", 500)

        self.assertEqual(seen_limits, ["100"])
        self.assertEqual(len(posts), 1)
        self.assertEqual(bubujp.WPP_MAX_LIMIT, 100)


# =====================================================================
# 5. funliday.py / matcha.py / prtimes.py / brave.py 測試
# =====================================================================

class TestFunliday(unittest.TestCase):
    def test_meta_isolates_skill_error_and_extracts_og_image(self):
        good_url = "https://www.funliday.com/posts/tokyo-autumn/"
        bad_html_url = "https://www.funliday.com/posts/broken-page/"
        not_found_url = "https://www.funliday.com/posts/404-page/"
        good_html = """
        <html><head>
          <meta property="og:title" content="東京紅葉名所 2026 | Funliday">
          <meta property="og:description" content="精選 10 個必去景點">
          <meta property="og:image" content="https://cdn.funliday.com/tokyo.jpg">
          <meta property="article:published_time" content="2026-11-20T08:00:00+08:00">
          <meta property="article:modified_time" content="2026-11-21T08:00:00+08:00">
        </head><body><article class="hentry category-japan category-tokyo"></article></body></html>
        """

        def handler(request: httpx.Request) -> httpx.Response:
            u = str(request.url)
            if u == good_url:
                return httpx.Response(200, text=good_html)
            if u == bad_html_url:
                return httpx.Response(200, text="<html><head><title>No OG Title</title></head></html>")
            return httpx.Response(404, text="not found")

        args = SimpleNamespace(urls=[good_url, bad_html_url, not_found_url], from_file=None)
        with _mock_http(handler, concurrency=3) as client, patch.object(funliday, "http", client):
            items, errors = funliday.cmd_meta(args)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].title, "東京紅葉名所 2026")
        self.assertEqual(items[0].image_url, "https://cdn.funliday.com/tokyo.jpg")
        self.assertEqual({e["input"] for e in errors}, {bad_html_url, not_found_url})

    def test_sitemap_supports_max(self):
        index_xml = """
        <?xml version="1.0" encoding="UTF-8"?>
        <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
          <sitemap><loc>https://www.funliday.com/posts/post-sitemap1.xml</loc></sitemap>
        </sitemapindex>
        """
        post_xml = """
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
          <url><loc>https://www.funliday.com/posts/a/</loc><lastmod>2026-11-18T00:00:00Z</lastmod></url>
          <url><loc>https://www.funliday.com/posts/b/</loc><lastmod>2026-11-22T00:00:00Z</lastmod></url>
          <url><loc>https://www.funliday.com/posts/c/</loc><lastmod>2026-11-20T00:00:00Z</lastmod></url>
        </urlset>
        """

        def handler(request: httpx.Request) -> httpx.Response:
            if str(request.url).endswith("/sitemap.xml"):
                return httpx.Response(200, text=index_xml)
            return httpx.Response(200, text=post_xml)

        args = SimpleNamespace(since=None, until=None, max=2)
        with _mock_http(handler) as client, patch.object(funliday, "http", client):
            entries = funliday.cmd_sitemap(args)
        self.assertEqual([e.id for e in entries], ["b", "c"])


class TestMatcha(unittest.TestCase):
    def test_sitemap_image_loc_date_and_search_filter(self):
        index_xml = """
        <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
          <sitemap><loc>https://matcha-jp.com/tw/articles/2026-11.xml</loc></sitemap>
        </sitemapindex>
        """
        month_xml = """
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
                xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">
          <url>
            <loc>https://matcha-jp.com/tw/28001</loc>
            <lastmod>2026-11-10T09:00:00+09:00</lastmod>
            <image:image>
              <image:loc>https://resources.matcha-jp.com/28001.jpg</image:loc>
              <image:caption>京都嵐山紅葉懶人包</image:caption>
              <image:geo_location>京都府</image:geo_location>
            </image:image>
          </url>
          <url>
            <loc>https://matcha-jp.com/tw/28002</loc>
            <lastmod>2026-11-18T09:00:00+09:00</lastmod>
            <image:image>
              <image:loc>https://resources.matcha-jp.com/28002.jpg</image:loc>
              <image:caption>東京明治神宮紅葉點燈</image:caption>
              <image:geo_location>東京都</image:geo_location>
            </image:image>
          </url>
          <url>
            <loc>https://matcha-jp.com/tw/28003</loc>
            <lastmod>2026-11-19T09:00:00+09:00</lastmod>
            <image:image>
              <image:loc>https://resources.matcha-jp.com/28003.jpg</image:loc>
              <image:caption>大阪拉麵推薦</image:caption>
              <image:geo_location>大阪府</image:geo_location>
            </image:image>
          </url>
        </urlset>
        """

        def handler(request: httpx.Request) -> httpx.Response:
            if str(request.url).endswith("/sitemap.xml"):
                return httpx.Response(200, text=index_xml)
            return httpx.Response(200, text=month_xml)

        args = SimpleNamespace(months=[], since=date(2026, 11, 15), until=date(2026, 11, 20), search="紅葉")
        with _mock_http(handler) as client, patch.object(matcha, "http", client):
            entries = matcha.cmd_sitemap(args)

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].id, "28002")
        self.assertEqual(entries[0].image_url, "https://resources.matcha-jp.com/28002.jpg")
        self.assertEqual(entries[0].modified_date, date(2026, 11, 18))

    def test_article_extracts_og_image(self):
        html = """
        <html><head>
          <meta property="og:image" content="https://resources.matcha-jp.com/hero.webp">
          <meta name="keywords" content="東京, 紅葉">
          <meta name="description" content="秋季東京必去賞楓景點">
          <script type="application/ld+json">{"datePublished": "2026-11-18T10:00:00+09:00", "dateModified": "2026-11-19T10:00:00+09:00"}</script>
        </head><body>
          <h1>東京秋季賞楓地圖</h1>
          <div class="article_content"><p>今年楓紅時間較往年稍晚。</p></div>
        </body></html>
        """

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text=html)

        with _mock_http(handler) as client, patch.object(matcha, "http", client):
            art = matcha.article("28002")

        self.assertEqual(art.image_url, "https://resources.matcha-jp.com/hero.webp")
        self.assertEqual(art.lead, "今年楓紅時間較往年稍晚。")


class TestPrtimes(unittest.TestCase):
    def test_search_isolates_errors_extracts_image_lead_and_title_only(self):
        long_html = "<p>" + ("這是非常詳細的企業新聞稿正文。" * 100) + "</p>"

        def handler(request: httpx.Request) -> httpx.Response:
            kw = request.url.params.get("v")
            if kw == "壊れた":
                return httpx.Response(500, text="server error")
            return httpx.Response(200, json={
                "articles": [
                    {
                        "url": "/main/html/rd/p/000000001.000012345.html",
                        "title": "東京紅葉ライトアップ2026開催",
                        "provider": {"name": "東京観光社"},
                        "updated_at": {"origin": "2026-11-22 10:00:00"},
                        "main_image": "/i/12345/1/resize/main.jpg",
                        "text": long_html,
                    },
                    {
                        "url": "/main/html/rd/p/000000002.000012345.html",
                        "title": "新ホテル開業のお知らせ",
                        "provider": {"name": "日本ホテル"},
                        "updated_at": {"origin": "2026-11-21 10:00:00"},
                        "images": ["https://prcdn.freetls.fastly.net/fallback.jpg"],
                        "text": "<p>本文のみに紅葉の記載があるニュース。</p>",
                    },
                ],
            })

        args = SimpleNamespace(keywords=["紅葉", "壊れた"], since=None, until=None, max_pages=1,
                               title_only=False, text=False, desc_max_chars=60)
        with _mock_http(handler, concurrency=2, max_attempts=1) as client, patch.object(prtimes, "http", client):
            items, errors = prtimes.cmd_search(args)

        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["input"], "壊れた")
        by_id = {it.id: it for it in items}
        r1, r2 = by_id["000000001.000012345"], by_id["000000002.000012345"]
        self.assertEqual(r1.image_url, "https://prtimes.jp/i/12345/1/resize/main.jpg")
        self.assertTrue(r1.matched_in_title)
        self.assertLessEqual(len(r1.description), 60)
        self.assertTrue(r1.description.endswith("…"))
        self.assertIsNone(r1.text)
        self.assertEqual(r2.image_url, "https://prcdn.freetls.fastly.net/fallback.jpg")
        self.assertFalse(r2.matched_in_title)

        args_title = SimpleNamespace(keywords=["紅葉"], since=None, until=None, max_pages=1,
                                     title_only=True, text=False)
        with _mock_http(handler, concurrency=1, max_attempts=1) as client, patch.object(prtimes, "http", client):
            only_title, errs2 = prtimes.cmd_search(args_title)
        self.assertEqual(errs2, [])
        self.assertEqual([it.id for it in only_title], ["000000001.000012345"])
        self.assertTrue(only_title[0].matched_in_title)


class TestBrave(unittest.TestCase):
    def test_country_validation_prevents_422_strips_html_and_maps_images(self):
        seen_params: list[dict[str, str]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            params = dict(request.url.params)
            seen_params.append(params)
            if params.get("country") in {"TH", "VN"}:
                return httpx.Response(422, json={"error": {"code": "VALIDATION", "detail": "Invalid country"}})
            if "web/search" in str(request.url):
                return httpx.Response(200, json={
                    "query": {"more_results_available": False},
                    "web": {"results": [{
                        "url": "https://example.com/bkk",
                        "title": "<strong>曼谷</strong> 跨年煙火",
                        "description": "<strong>泰國</strong>跨年 &amp; 交通攻略",
                        "page_age": "2026-11-22T10:00:00",
                        "meta_url": {"hostname": "example.com"},
                        "profile": {"name": "TravelSite"},
                        "thumbnail": {"src": "https://imgs.search.brave.com/web-thumb.jpg"},
                        "extra_snippets": ["<strong>免費入場</strong> 活動時間 18:00"],
                    }]},
                })
            return httpx.Response(200, json={
                "query": {"more_results_available": False},
                "results": [{
                    "url": "https://news.example.com/vn",
                    "title": "<strong>越南</strong> 電子簽證更新",
                    "description": "最新 <strong>富國島</strong> 免簽規定",
                    "page_age": "2026-11-22T12:00:00",
                    "breaking": True,
                    "meta_url": {"hostname": "news.example.com"},
                    "profile": {"name": "NewsSite"},
                    "thumbnail": {"src": "https://imgs.search.brave.com/news-thumb.jpg"},
                }],
            })

        web_args = SimpleNamespace(query="曼谷 跨年", max=20, country="TH", lang=None,
                                   freshness=None, since=None, until=None, safesearch=None, snippets=True)
        news_args = SimpleNamespace(query="越南 簽證", max=50, country="VN", lang=None,
                                    freshness=None, since=None, until=None, safesearch=None, snippets=False)

        with _mock_http(handler) as client, patch.object(brave, "http", client):
            web_items, web_errs, web_warns = brave.cmd_web(web_args)
            news_items, news_errs, news_warns = brave.cmd_news(news_args)

        self.assertNotIn("country", seen_params[0])
        self.assertNotIn("country", seen_params[1])
        self.assertEqual(web_errs, [])
        self.assertEqual(news_errs, [])
        self.assertEqual(len(web_warns), 1)
        self.assertIn("TH", web_warns[0])
        self.assertEqual(len(news_warns), 1)
        self.assertIn("VN", news_warns[0])

        self.assertEqual(web_items[0].title, "曼谷 跨年煙火")
        self.assertEqual(web_items[0].description, "泰國跨年 & 交通攻略")
        self.assertEqual(web_items[0].snippets, ["免費入場 活動時間 18:00"])
        self.assertEqual(web_items[0].image_url, "https://imgs.search.brave.com/web-thumb.jpg")

        self.assertEqual(news_items[0].description, "最新 富國島 免簽規定")
        self.assertEqual(news_items[0].image_url, "https://imgs.search.brave.com/news-thumb.jpg")
        self.assertNotIn("thumbnail_url", news_items[0].dump())
        self.assertTrue(news_items[0].breaking)

    def test_freshness_uses_tpe_date_and_valid_country_normalized(self):
        utc_evening = datetime(2026, 11, 23, 17, 0, 0, tzinfo=timezone.utc)  # 2026-11-24 01:00 TPE
        args = SimpleNamespace(freshness=None, since=date(2026, 11, 20), until=None)
        self.assertEqual(brave.freshness(args, now=utc_evening), "2026-11-19to2026-11-25")

        code, warn = brave.validate_country("jp")
        self.assertEqual(code, "JP")
        self.assertIsNone(warn)

        with self.assertRaises(SkillError):
            brave.freshness(SimpleNamespace(freshness="pw", since=date(2026, 11, 20), until=None))

    def test_extract_thumbnail_prefers_original_and_decodes_brave_proxy(self):
        # 1. original 存在時應優先於 imgs.search.brave.com 代理縮圖
        r_with_orig = {
            "thumbnail": {
                "src": "https://imgs.search.brave.com/abc/rs:fit:200:200:1:0/g:ce/aHR0cHM6Ly9vbGQuaW1nL2EuanBn",
                "original": "https://cdn.example.jp/full-hero.jpg",
            }
        }
        self.assertEqual(brave._extract_thumbnail(r_with_orig), "https://cdn.example.jp/full-hero.jpg")

        # 2. 只有 Brave /g:ce/ 代理網址（含每 16 字元斜線切分與 &amp; 實體）時應還原原圖網址
        proxy_url = (
            "https://imgs.search.brave.com/VNoZPVzICQ4qQ1WmEBGiUg8boGcWrpmov1XgUrEYOAs/"
            "rs:fit:200:200:1:0/g:ce/aHR0cHM6Ly9jZi5j/cmVhdHJpcC5jb20v/b3JpZ2luYWwvYmxv/"
            "Zy8xNTQzOS9ldGxi/aDF0bHY4Njk1cWgx/cGJiMGg1MDYybTV6/aWluZy5qcGc_ZD0x/"
            "MzAweDcwMCZhbXA7/cT03NSZhbXA7Zj13/ZWJw"
        )
        decoded = brave._extract_thumbnail({"thumbnail": {"src": proxy_url}})
        self.assertEqual(
            decoded,
            "https://cf.creatrip.com/original/blog/15439/etlbh1tlv8695qh1pbb0h5062m5ziing.jpg?d=1300x700&q=75&f=webp",
        )

        # 3. 異常 base64 應安全退回原字串不拋錯
        bad_proxy = "https://imgs.search.brave.com/sig/rs:fit:200:200/g:ce/%%%invalid%%%"
        self.assertEqual(brave._extract_thumbnail({"thumbnail": {"src": bad_proxy}}), bad_proxy)


# =====================================================================
# 6. CLI --help 冒煙測試（全部 7 支正式腳本）
# =====================================================================

class TestCliHelpSmoke(unittest.TestCase):
    def test_all_seven_skill_scripts_help_exit_zero(self):
        scripts = [
            ("brave", "brave.py"),
            ("bubujp", "bubujp.py"),
            ("funliday", "funliday.py"),
            ("matcha", "matcha.py"),
            ("prtimes", "prtimes.py"),
            ("ptt", "ptt.py"),
            ("youtube", "yt.py"),
        ]
        for skill, filename in scripts:
            script_path = SKILLS_DIR / skill / "scripts" / filename
            proc = subprocess.run(
                [sys.executable, str(script_path), "--help"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"{skill} --help failed: {proc.stderr}")
            self.assertIn("--compact", proc.stdout, f"{skill} --help missing --compact")


if __name__ == "__main__":
    unittest.main()
