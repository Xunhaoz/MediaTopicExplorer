"""Offline unit tests for scripts/check_report.py (no live network requests)."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import check_report  # noqa: E402

REPORT_2026_11_23 = ROOT / "reports" / "travel_topics_2026-11-23.html"
REPORT_2026_11_16 = ROOT / "reports" / "travel_topics_2026-11-16.html"


def _make_report_html(
    *,
    title: str | None = "旅遊話題洞察 2026-11-23",
    description: str | None = "這是一份長度適中的測試週報摘要，涵蓋日本東京、韓國首爾與台灣國旅重點話題。",
    meta_attr_order: str = "normal",
    include_back_link: str | None = None,
    include_workbench: bool = False,
    workbench_mode: str = "external_index_href",
    include_dark_css: bool = True,
    header_meta_summary: str = "收錄 <b>候選 2・熱門 1・趨勢 1・週期 1</b>",
    cutoff_date: str = "2026-11-23",
    now_links: list[tuple[str, str]] | None = None,
    watch_links: list[tuple[str, str]] | None = None,
    watch_summary_h3: str = "相對 11/16（一）報告：完整卡 5 張，NEW 3、↑ 1、延續 1",
    extra_body: str = "",
    extra_script: str = "",
    card_imgs: dict[str, str | None] | None = None,
    duplicate_card_id: bool = False,
) -> str:
    if now_links is None:
        now_links = [("#c-1", "主題一"), ("#h-1", "主題二")]
    if watch_links is None:
        watch_links = [("#c-2", "次選一")]
    if card_imgs is None:
        card_imgs = {
            "c-1": "https://img.example.test/c1.jpg",
            "c-2": None,
            "h-1": "https://img.example.test/h1.webp",
            "t-1": "https://img.example.test/t1.png",
            "p-1": "https://img.example.test/c1.jpg",  # intentional duplicate URL
        }

    title_html = f"<title>{title}</title>" if title is not None else ""
    if description is None:
        desc_html = ""
    elif meta_attr_order == "reversed":
        desc_html = f'<meta content="{description}" name="description">'
    else:
        desc_html = f'<meta name="description" content="{description}">'

    style_html = (
        "<style>@media (prefers-color-scheme:dark){:root{--bg:#15130f}}</style>"
        if include_dark_css
        else "<style>body{margin:0}</style>"
    )

    wb_css = ""
    wb_js = ""
    if include_workbench:
        if workbench_mode == "production_manifest":
            wb_css = '<link rel="stylesheet" href="assets/workbench.css">'
            wb_js = (
                '<script src="assets/manifest.js"></script>'
                '<script src="assets/workbench.js" defer></script>'
            )
        elif workbench_mode == "inline_data_workbench":
            wb_css = "<style data-workbench>/* workbench.css */</style>"
            wb_js = (
                '<script>window.__INDEX_HREF__="index.html";</script>'
                "<script data-workbench>/* workbench.js */</script>"
            )
        else:
            wb_css = '<link rel="stylesheet" href="assets/workbench.css">'
            wb_js = (
                '<script>window.__INDEX_HREF__="index.html";</script>'
                '<script src="assets/workbench.js" defer></script>'
            )

    back_html = f'<a href="{include_back_link}">返回列表</a>' if include_back_link else ""

    top_items = "".join(
        f'<li><a href="{href}"><strong>{label}</strong></a> <span class="tag new">NEW</span></li>'
        for href, label in now_links
    )
    watch_items = "".join(
        f'<li><a href="{href}">{label}</a></li>' for href, label in watch_links
    )

    def _card(cid: str, status_cls: str, status_txt: str, heading: str) -> str:
        img_url = card_imgs.get(cid)
        media_img = f'<img src="{img_url}" alt="{heading}">' if img_url else ""
        return (
            f'<article class="card" id="{cid}">'
            f'<div class="media"><span class="ph">{heading}</span>{media_img}</div>'
            f'<div class="body"><h3>{heading}</h3>'
            f'<div class="tags"><span class="tag {status_cls}">{status_txt}</span></div>'
            f"</div></article>"
        )

    c2_id = "c-1" if duplicate_card_id else "c-2"
    return f"""<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
{title_html}
{desc_html}
{style_html}
{wb_css}
</head>
<body>
<header class="mast">
  {back_html}
  <div class="meta"><span>資料截止 <b>{cutoff_date}（一）</b></span><span>{header_meta_summary}</span></div>
</header>
<nav class="toc"><a href="#now">這週先做</a><a href="#candidates">候選</a><a href="#hot">熱門</a><a href="#trend">趨勢</a><a href="#cycle">週期</a></nav>
<main>
  <section id="now">
    <ol class="top">{top_items}</ol>
    <div class="watch"><h3>次選</h3><ul>{watch_items}</ul></div>
    <div class="watch"><h3>{watch_summary_h3}</h3><ul><li>摘要</li></ul></div>
  </section>
  <section id="candidates">
    {_card("c-1", "new", "NEW", "皇居乾通 9 天限定")}
    {_card(c2_id, "new", "NEW", "大阪民泊誤傳更正")}
  </section>
  <section id="hot">
    {_card("h-1", "up", "↑ 升溫", "日本退稅滿月實測")}
  </section>
  <section id="trend">
    {_card("t-1", "new", "NEW", "K-ETA 2027 延長觀察")}
  </section>
  <section id="cycle">
    {_card("p-1", "cont", "延續", "香港除夕煙火追蹤")}
  </section>
  {extra_body}
</main>
{extra_script}
{wb_js}
</body>
</html>
"""


class _FakeHTTPResponse:
    def __init__(self, status: int, content_type: str) -> None:
        self.status = status
        self.headers = {"Content-Type": content_type}

    def getcode(self) -> int:
        return self.status

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


class TestRealReports(unittest.TestCase):
    def test_real_2026_11_23_report_counts_and_structure(self) -> None:
        result = check_report.check_report(REPORT_2026_11_23)
        self.assertTrue(result["ok"])
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["errors"], [])

        md = result["metadata"]
        self.assertEqual(md["title"], "旅遊話題洞察 2026-11-23")
        self.assertEqual(md["title_date"], "2026-11-23")
        self.assertEqual(md["filename_date"], "2026-11-23")
        self.assertTrue(md["date_match"])
        self.assertEqual(md["description_length"], 153)

        anc = result["anchors"]
        self.assertEqual(anc["top5_count"], 5)
        self.assertEqual(anc["now_watch_links"], 12)
        self.assertEqual(anc["broken"], [])

        cards = result["cards"]
        self.assertEqual(cards["total"], 69)
        self.assertEqual(
            cards["sections"],
            {"candidates": 25, "hot": 18, "trend": 11, "cycle": 15},
        )
        self.assertEqual(
            cards["status_tags"],
            {"new": 44, "up": 14, "cont": 11, "untagged": 0},
        )
        self.assertEqual(cards["images"]["with_image"], 58)
        self.assertEqual(cards["images"]["no_image_placeholder"], 11)
        self.assertEqual(cards["meta_mismatches"], [])

        nav = result["navigation"]
        warn_codes = {w["code"] for w in result["warnings"]}
        self.assertTrue(nav["has_dark_theme_css"])
        if nav["has_workbench_script"]:
            self.assertTrue(nav["has_back_to_index"])
            self.assertNotIn("missing_back_link", warn_codes)
            self.assertNotIn("missing_workbench_script", warn_codes)
        else:
            self.assertIn("missing_back_link", warn_codes)
            self.assertIn("missing_workbench_script", warn_codes)

    def test_real_2026_11_16_report_counts_and_structure(self) -> None:
        result = check_report.check_report(REPORT_2026_11_16)
        self.assertTrue(result["ok"])
        self.assertEqual(result["cards"]["total"], 38)
        self.assertEqual(
            result["cards"]["sections"],
            {"candidates": 12, "hot": 10, "trend": 8, "cycle": 8},
        )
        self.assertEqual(
            result["cards"]["status_tags"],
            {"new": 24, "up": 12, "cont": 2, "untagged": 0},
        )
        self.assertEqual(result["cards"]["images"]["with_image"], 35)
        self.assertEqual(result["cards"]["images"]["no_image_placeholder"], 3)
        self.assertEqual(result["anchors"]["broken"], [])
        self.assertEqual(result["cards"]["meta_mismatches"], [])

    def test_cli_json_and_human_output(self) -> None:
        buf_json = io.StringIO()
        with contextlib.redirect_stdout(buf_json):
            rc = check_report.main([str(REPORT_2026_11_23), "--json"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf_json.getvalue())
        self.assertEqual(parsed["cards"]["total"], 69)
        self.assertTrue(parsed["ok"])

        buf_txt = io.StringIO()
        with contextlib.redirect_stdout(buf_txt):
            rc2 = check_report.main([str(REPORT_2026_11_23)])
        self.assertEqual(rc2, 0)
        out = buf_txt.getvalue()
        self.assertIn("MediaTopicExplorer Report Check:", out)
        self.assertIn("Total: 69 (候選 25 · 熱門 18 · 趨勢 11 · 週期 15)", out)
        self.assertIn("Result: PASS", out)


class TestMetadataChecks(unittest.TestCase):
    def _run_synthetic(self, filename: str, html_text: str) -> dict:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / filename
            p.write_text(html_text, encoding="utf-8")
            return check_report.check_report(p)

    def test_missing_title_is_hard_error(self) -> None:
        html_text = _make_report_html(title=None, include_workbench=True)
        res = self._run_synthetic("travel_topics_2026-11-23.html", html_text)
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 1)
        self.assertIn("missing_title", {e["code"] for e in res["errors"]})

    def test_title_date_mismatch_is_hard_error(self) -> None:
        html_text = _make_report_html(title="旅遊話題洞察 2026-11-16", include_workbench=True)
        res = self._run_synthetic("travel_topics_2026-11-23.html", html_text)
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 1)
        self.assertFalse(res["metadata"]["date_match"])
        self.assertIn("title_date_mismatch", {e["code"] for e in res["errors"]})

    def test_title_missing_date_is_hard_error(self) -> None:
        html_text = _make_report_html(title="旅遊話題洞察", include_workbench=True)
        res = self._run_synthetic("travel_topics_2026-11-23.html", html_text)
        self.assertEqual(res["exit_code"], 1)
        self.assertIn("title_missing_date", {e["code"] for e in res["errors"]})

    def test_missing_and_empty_meta_description_are_hard_errors(self) -> None:
        res_missing = self._run_synthetic(
            "travel_topics_2026-11-23.html",
            _make_report_html(description=None, include_workbench=True),
        )
        self.assertEqual(res_missing["exit_code"], 1)
        self.assertIn("missing_meta_description", {e["code"] for e in res_missing["errors"]})

        res_empty = self._run_synthetic(
            "travel_topics_2026-11-23.html",
            _make_report_html(description="   ", include_workbench=True),
        )
        self.assertEqual(res_empty["exit_code"], 1)
        self.assertIn("empty_meta_description", {e["code"] for e in res_empty["errors"]})

    def test_short_and_long_description_warn_only(self) -> None:
        res_short = self._run_synthetic(
            "travel_topics_2026-11-23.html",
            _make_report_html(description="太短了", include_workbench=True),
        )
        self.assertEqual(res_short["exit_code"], 0)
        self.assertIn("short_meta_description", {w["code"] for w in res_short["warnings"]})

        res_long = self._run_synthetic(
            "travel_topics_2026-11-23.html",
            _make_report_html(description="長" * 350, include_workbench=True),
        )
        self.assertEqual(res_long["exit_code"], 0)
        self.assertIn("long_meta_description", {w["code"] for w in res_long["warnings"]})

    def test_reversed_meta_attribute_order(self) -> None:
        res = self._run_synthetic(
            "travel_topics_2026-11-23.html",
            _make_report_html(meta_attr_order="reversed", include_workbench=True),
        )
        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["warnings"], [])


class TestNavigationAndAnchors(unittest.TestCase):
    def _run_synthetic(self, html_text: str) -> dict:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "travel_topics_2026-11-23.html"
            p.write_text(html_text, encoding="utf-8")
            return check_report.check_report(p)

    def test_missing_back_link_and_workbench_warns_not_errors(self) -> None:
        res = self._run_synthetic(_make_report_html(include_back_link=None, include_workbench=False))
        self.assertEqual(res["exit_code"], 0)
        warn_codes = {w["code"] for w in res["warnings"]}
        self.assertIn("missing_back_link", warn_codes)
        self.assertIn("missing_workbench_script", warn_codes)

    def test_external_index_html_does_not_count_as_back_link(self) -> None:
        res = self._run_synthetic(
            _make_report_html(
                include_back_link="https://www.ptt.cc/bbs/Japan_Travel/index.html",
                include_workbench=False,
            )
        )
        self.assertFalse(res["navigation"]["has_back_to_index"])
        self.assertIn("missing_back_link", {w["code"] for w in res["warnings"]})

    def test_static_local_back_link_clears_back_link_warning(self) -> None:
        res = self._run_synthetic(
            _make_report_html(include_back_link="../index.html", include_workbench=False)
        )
        self.assertTrue(res["navigation"]["has_static_back_link"])
        self.assertTrue(res["navigation"]["has_back_to_index"])
        warn_codes = {w["code"] for w in res["warnings"]}
        self.assertNotIn("missing_back_link", warn_codes)
        self.assertIn("missing_workbench_script", warn_codes)

    def test_workbench_script_and_css_pass_with_zero_warnings(self) -> None:
        res = self._run_synthetic(_make_report_html(include_workbench=True))
        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["warnings"], [])
        self.assertTrue(res["navigation"]["has_workbench_script"])
        self.assertEqual(res["navigation"]["workbench_index_href"], "index.html")

    def test_production_manifest_js_and_external_workbench_pass_zero_warnings(self) -> None:
        res = self._run_synthetic(
            _make_report_html(include_workbench=True, workbench_mode="production_manifest")
        )
        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["warnings"], [])
        nav = res["navigation"]
        self.assertTrue(nav["has_manifest_script"])
        self.assertEqual(nav["manifest_scripts"], ["assets/manifest.js"])
        self.assertTrue(nav["has_workbench_script"])
        self.assertTrue(nav["has_workbench_css"])
        self.assertTrue(nav["has_back_to_index"])
        rendered = check_report.format_human_report(res)
        self.assertIn("via manifest: assets/manifest.js", rendered)

    def test_inline_data_workbench_script_and_style_pass_zero_warnings(self) -> None:
        res = self._run_synthetic(
            _make_report_html(include_workbench=True, workbench_mode="inline_data_workbench")
        )
        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["warnings"], [])
        nav = res["navigation"]
        self.assertTrue(nav["has_workbench_script"])
        self.assertEqual(nav["workbench_scripts"], ["inline[data-workbench]"])
        self.assertTrue(nav["has_workbench_css"])
        self.assertTrue(nav["has_back_to_index"])

    def test_manifest_js_alone_clears_back_link_but_warns_workbench(self) -> None:
        res = self._run_synthetic(
            _make_report_html(
                include_workbench=False,
                extra_script='<script src="assets/manifest.js"></script>',
            )
        )
        self.assertTrue(res["navigation"]["has_manifest_script"])
        self.assertTrue(res["navigation"]["has_back_to_index"])
        warn_codes = {w["code"] for w in res["warnings"]}
        self.assertNotIn("missing_back_link", warn_codes)
        self.assertIn("missing_workbench_script", warn_codes)

    def test_external_manifest_js_does_not_count_as_local_back_link(self) -> None:
        res = self._run_synthetic(
            _make_report_html(
                include_workbench=False,
                extra_script='<script src="https://cdn.example.test/assets/manifest.js"></script>',
            )
        )
        self.assertFalse(res["navigation"]["has_manifest_script"])
        self.assertFalse(res["navigation"]["has_back_to_index"])
        self.assertIn("missing_back_link", {w["code"] for w in res["warnings"]})

    def test_broken_anchors_in_now_and_watch_are_hard_errors(self) -> None:
        res = self._run_synthetic(
            _make_report_html(
                include_workbench=True,
                now_links=[("#c-1", "有效"), ("#c-999", "斷掉的 Top 連結")],
                watch_links=[("#h-missing", "斷掉的次選連結")],
            )
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 1)
        broken = res["anchors"]["broken"]
        self.assertEqual(len(broken), 2)
        self.assertEqual({b["target"] for b in broken}, {"c-999", "h-missing"})
        self.assertEqual({e["code"] for e in res["errors"]}, {"broken_anchor"})

    def test_duplicate_ids_warn(self) -> None:
        res = self._run_synthetic(
            _make_report_html(
                include_workbench=True,
                duplicate_card_id=True,
                watch_links=[("#c-1", "指向 c-1")],
            )
        )
        self.assertEqual(res["exit_code"], 0)
        self.assertIn("duplicate_ids", {w["code"] for w in res["warnings"]})
        self.assertEqual(res["anchors"]["duplicate_ids"], ["c-1"])


class TestCardsAndMetaConsistency(unittest.TestCase):
    def _run_synthetic(self, html_text: str) -> dict:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "travel_topics_2026-11-23.html"
            p.write_text(html_text, encoding="utf-8")
            return check_report.check_report(p)

    def test_card_tags_not_double_counted_from_now_section(self) -> None:
        res = self._run_synthetic(_make_report_html(include_workbench=True))
        self.assertEqual(res["cards"]["total"], 5)
        self.assertEqual(
            res["cards"]["status_tags"],
            {"new": 3, "up": 1, "cont": 1, "untagged": 0},
        )
        self.assertEqual(res["cards"]["images"]["with_image"], 4)
        self.assertEqual(res["cards"]["images"]["no_image_placeholder"], 1)

    def test_header_meta_mismatch_flagged(self) -> None:
        res = self._run_synthetic(
            _make_report_html(
                include_workbench=True,
                header_meta_summary="收錄 <b>候選 9・熱門 1・趨勢 3・週期 1</b>",
            )
        )
        self.assertEqual(res["exit_code"], 0)
        mismatches = res["cards"]["meta_mismatches"]
        self.assertEqual({m["field"] for m in mismatches}, {"candidates", "trend"})
        self.assertIn("meta_count_mismatch", {w["code"] for w in res["warnings"]})

    def test_watch_summary_count_mismatch_flagged(self) -> None:
        res = self._run_synthetic(
            _make_report_html(
                include_workbench=True,
                watch_summary_h3="相對 11/16（一）報告：完整卡 5 張，NEW 99、↑ 1、延續 1",
            )
        )
        self.assertEqual(res["exit_code"], 0)
        self.assertIn("summary_count_mismatch", {w["code"] for w in res["warnings"]})


class TestWatchlistContinuity(unittest.TestCase):
    def test_detects_missing_watching_and_overdue_while_skipping_resolved(self) -> None:
        watchlist = {
            "updated": "2026-11-23",
            "items": [
                {
                    "id": "wl-skyliner",
                    "topic": "京成 Skyliner 網路訂位恢復",
                    "status": "overdue",
                    "expected_date": "2026-11-23",
                },
                {
                    "id": "wl-korail",
                    "topic": "首爾地鐵/KORAIL 12/10 罷工協商",
                    "status": "watching",
                    "expected_date": "2026-12-10",
                },
                {
                    "id": "wl-keta",
                    "topic": "K-ETA 2027 延長公告",
                    "status": "watching",
                    "expected_date": "2026-12-15",
                },
                {
                    "id": "wl-suica",
                    "topic": "Suica 紫色兔子（新角色揭曉）",
                    "status": "resolved",
                    "expected_date": "2026-11-18",
                },
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            report_p = Path(td) / "travel_topics_2026-11-23.html"
            wl_p = Path(td) / "watchlist.json"
            # Put Skyliner ONLY inside a <script> block to verify script text is ignored.
            report_p.write_text(
                _make_report_html(
                    include_workbench=True,
                    extra_script='<script>window.__REPORT_MANIFEST__=[{"note":"Skyliner"}];</script>',
                ),
                encoding="utf-8",
            )
            wl_p.write_text(json.dumps(watchlist, ensure_ascii=False), encoding="utf-8")

            res = check_report.check_report(report_p, watchlist_path=wl_p)
            self.assertEqual(res["exit_code"], 0)
            wl = res["watchlist"]
            self.assertEqual(wl["active_checked"], 3)
            self.assertEqual(wl["resolved_skipped"], 1)
            self.assertEqual([m["id"] for m in wl["matched"]], ["wl-keta"])
            self.assertEqual(
                {m["id"] for m in wl["missing"]},
                {"wl-skyliner", "wl-korail"},
            )
            missing_warns = [w for w in res["warnings"] if w["code"] == "watchlist_missing_topic"]
            self.assertEqual(len(missing_warns), 2)

    def test_watchlist_list_schema_alias_and_ascii_word_boundary(self) -> None:
        watchlist = [
            {
                "id": "wl-hkdl",
                "topic": "香港迪士尼官網恢復售票",
                "status": "overdue",
            },
            {
                "id": "wl-ees",
                "topic": "EES 入境實施進度",
                "status": "watching",
            },
        ]
        with tempfile.TemporaryDirectory() as td:
            report_p = Path(td) / "travel_topics_2026-11-23.html"
            wl_p = Path(td) / "watchlist.json"
            # Body contains alias "港迪" and unrelated English word "fees" (should NOT match EES).
            report_p.write_text(
                _make_report_html(
                    include_workbench=True,
                    extra_body="<p>港迪售票恢復本週持續觀察，機場 handling fees 調整。</p>",
                ),
                encoding="utf-8",
            )
            wl_p.write_text(json.dumps(watchlist, ensure_ascii=False), encoding="utf-8")

            res = check_report.check_report(report_p, watchlist_path=wl_p)
            wl = res["watchlist"]
            self.assertEqual([m["id"] for m in wl["matched"]], ["wl-hkdl"])
            self.assertEqual([m["id"] for m in wl["missing"]], ["wl-ees"])

    def test_missing_watchlist_file_returns_hard_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            report_p = Path(td) / "travel_topics_2026-11-23.html"
            report_p.write_text(_make_report_html(include_workbench=True), encoding="utf-8")
            res = check_report.check_report(report_p, watchlist_path=Path(td) / "nope.json")
            self.assertEqual(res["exit_code"], 1)
            self.assertIn("watchlist_not_found", {e["code"] for e in res["errors"]})


class TestConcurrentImageValidation(unittest.TestCase):
    def test_mocked_concurrent_image_checker_headers_dedup_and_406_fallback(self) -> None:
        seen_requests: list[tuple[str, str, dict[str, str]]] = []
        lock = threading.Lock()

        def fake_urlopen(req, timeout=10.0):
            url = req.full_url
            method = req.get_method()
            hdrs = {k.lower(): v for k, v in req.header_items()}
            with lock:
                seen_requests.append((url, method, hdrs))

            # Simulate TV Asahi / Japanese news server returning 406 on HEAD, 200 image/jpeg on GET.
            if url == "https://news.tv-asahi.example/cold.jpg":
                if method == "HEAD":
                    raise urllib.error.HTTPError(url, 406, "Not Acceptable", hdrs={}, fp=None)
                if "image/*" not in hdrs.get("accept", "") or "Mozilla/5.0" not in hdrs.get("user-agent", ""):
                    raise urllib.error.HTTPError(url, 406, "Not Acceptable", hdrs={}, fp=None)
                return _FakeHTTPResponse(200, "image/jpeg")

            if url == "https://img.example.test/c1.jpg":
                return _FakeHTTPResponse(200, "image/jpeg; charset=binary")
            if url == "https://img.example.test/h1.webp":
                return _FakeHTTPResponse(200, "image/webp")
            raise AssertionError(f"Unexpected URL: {url}")

        html_text = _make_report_html(
            include_workbench=True,
            card_imgs={
                "c-1": "https://img.example.test/c1.jpg",
                "c-2": None,
                "h-1": "https://img.example.test/h1.webp",
                "t-1": "https://news.tv-asahi.example/cold.jpg",
                "p-1": "https://img.example.test/c1.jpg",  # duplicate of c-1
            },
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "travel_topics_2026-11-23.html"
            p.write_text(html_text, encoding="utf-8")
            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                res = check_report.check_report(p, check_images=True, workers=4, retries=0)

        self.assertTrue(res["ok"])
        self.assertEqual(res["exit_code"], 0)
        ic = res["image_check"]
        self.assertEqual(ic["total_img_tags"], 4)
        self.assertEqual(ic["unique_urls"], 3)
        self.assertEqual(ic["passed"], 3)
        self.assertEqual(ic["failed"], 0)

        # Verify browser-like headers were sent on every request.
        self.assertTrue(seen_requests)
        for _url, _method, hdrs in seen_requests:
            self.assertIn("Mozilla/5.0", hdrs.get("user-agent", ""))
            self.assertEqual(hdrs.get("accept"), "image/*,*/*;q=0.8")

        # Verify duplicate c1.jpg was only probed once.
        c1_calls = [r for r in seen_requests if r[0] == "https://img.example.test/c1.jpg"]
        self.assertEqual(len(c1_calls), 1)
        # Verify TV Asahi URL tried HEAD then fell back to GET.
        tva_methods = [r[1] for r in seen_requests if r[0] == "https://news.tv-asahi.example/cold.jpg"]
        self.assertEqual(tva_methods, ["HEAD", "GET"])

    def test_failed_404_and_non_image_content_type_trigger_exit_code_1(self) -> None:
        def fake_urlopen(req, timeout=10.0):
            url = req.full_url
            if url == "https://img.example.test/ok.webp":
                return _FakeHTTPResponse(200, "image/webp")
            if url == "https://img.example.test/missing.jpg":
                raise urllib.error.HTTPError(url, 404, "Not Found", hdrs={}, fp=None)
            if url == "https://img.example.test/soft404.jpg":
                return _FakeHTTPResponse(200, "text/html; charset=utf-8")
            raise AssertionError(f"Unexpected URL: {url}")

        html_text = _make_report_html(
            include_workbench=True,
            card_imgs={
                "c-1": "https://img.example.test/ok.webp",
                "c-2": None,
                "h-1": "https://img.example.test/missing.jpg",
                "t-1": "https://img.example.test/soft404.jpg",
                "p-1": None,
            },
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "travel_topics_2026-11-23.html"
            p.write_text(html_text, encoding="utf-8")
            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                res = check_report.check_report(p, check_images=True, workers=3, retries=0)

        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 1)
        ic = res["image_check"]
        self.assertEqual(ic["passed"], 1)
        self.assertEqual(ic["failed"], 2)
        err_codes = [e["code"] for e in res["errors"]]
        self.assertEqual(err_codes, ["image_check_failed", "image_check_failed"])
        by_url = {r["url"]: r for r in ic["results"]}
        self.assertIn("HTTP 404", by_url["https://img.example.test/missing.jpg"]["error"])
        self.assertIn("non-image content-type", by_url["https://img.example.test/soft404.jpg"]["error"])

    def test_transient_timeout_retries_and_succeeds(self) -> None:
        attempts = {"count": 0}

        def fake_urlopen(req, timeout=10.0):
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise urllib.error.URLError("timed out")
            return _FakeHTTPResponse(200, "image/png")

        html_text = _make_report_html(
            include_workbench=True,
            card_imgs={"c-1": "https://img.example.test/flaky.png"},
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "travel_topics_2026-11-23.html"
            p.write_text(html_text, encoding="utf-8")
            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                res = check_report.check_report(p, check_images=True, workers=2, retries=1)

        self.assertTrue(res["ok"])
        self.assertEqual(attempts["count"], 2)
        self.assertEqual(res["image_check"]["passed"], 1)

    def test_data_uri_and_local_image_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            (td_path / "ok.png").write_bytes(b"\x89PNG\r\n")
            html_text = _make_report_html(
                include_workbench=True,
                card_imgs={
                    "c-1": "data:image/png;base64,iVBORw0KGgo=",
                    "h-1": "ok.png",
                    "t-1": "missing.png",
                },
            )
            p = td_path / "travel_topics_2026-11-23.html"
            p.write_text(html_text, encoding="utf-8")
            res = check_report.check_report(p, check_images=True, workers=2)

        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 1)
        self.assertEqual(res["image_check"]["passed"], 2)
        self.assertEqual(res["image_check"]["failed"], 1)


if __name__ == "__main__":
    unittest.main()
