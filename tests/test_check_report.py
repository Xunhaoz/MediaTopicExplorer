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

REPORTS_DIR = ROOT / "reports"
REPORT_2026_12_07 = REPORTS_DIR / "travel_topics_2026-12-07.html"
REPORT_2026_11_23 = REPORTS_DIR / "travel_topics_2026-11-23.html"
REPORT_2026_11_16 = REPORTS_DIR / "travel_topics_2026-11-16.html"
WATCHLIST_PATH = REPORTS_DIR / "watchlist.json"


def _make_report_html(
    *,
    title: str | None = "旅遊話題洞察 2026-11-23",
    description: str | None = "這是一份長度適中的測試週報摘要，涵蓋日本東京、韓國首爾與台灣國旅重點話題。",
    meta_attr_order: str = "normal",
    include_workbench: bool = True,
    include_manifest: bool | None = None,
    include_workbench_js: bool | None = None,
    include_workbench_css: bool | None = None,
    include_dark_css: bool = True,
    include_editorial_tags: bool = True,
    header_meta_summary: str = "收錄 <b>候選 2・熱門 1・趨勢 1・週期 1</b>",
    cutoff_date: str = "2026-11-23",
    now_links: list[tuple[str, str]] | None = None,
    watch_links: list[tuple[str, str]] | None = None,
    watch_summary_h3: str = "相對 11/16（一）報告：完整卡 5 張，NEW 3、↑ 1、延續 1",
    extra_head: str = "",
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

    use_manifest = include_workbench if include_manifest is None else include_manifest
    use_wb_js = include_workbench if include_workbench_js is None else include_workbench_js
    use_wb_css = include_workbench if include_workbench_css is None else include_workbench_css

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

    wb_css = '<link rel="stylesheet" href="assets/workbench.css">' if use_wb_css else ""
    wb_js_parts: list[str] = []
    if use_manifest:
        wb_js_parts.append('<script src="assets/manifest.js"></script>')
    if use_wb_js:
        wb_js_parts.append('<script src="assets/workbench.js" defer></script>')
    wb_js = "".join(wb_js_parts)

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
        tier_html = '<span class="tag tier tier-m">中題</span>' if include_editorial_tags else ""
        rules_html = (
            '<div class="rules"><span class="tag rule">⏰ 黃金窗口</span></div>'
            if include_editorial_tags
            else ""
        )
        return (
            f'<article class="card" id="{cid}">'
            f'<div class="media"><span class="ph">{heading}</span>{media_img}</div>'
            f'<div class="body"><h3>{heading}</h3>'
            f'<div class="tags"><span class="tag {status_cls}">{status_txt}</span>{tier_html}</div>'
            f"{rules_html}"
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
{extra_head}
</head>
<body>
<header class="mast">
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
    def test_real_2026_12_07_report_and_watchlist_zero_warnings(self) -> None:
        result = check_report.check_report(REPORT_2026_12_07, watchlist_path=WATCHLIST_PATH)
        self.assertTrue(result["ok"])
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["warnings"], [])

        md = result["metadata"]
        self.assertEqual(md["title"], "旅遊話題洞察 2026-12-07")
        self.assertEqual(md["title_date"], "2026-12-07")
        self.assertTrue(md["date_match"])

        nav = result["navigation"]
        self.assertTrue(nav["has_manifest_script"])
        self.assertTrue(nav["has_workbench_script"])
        self.assertTrue(nav["has_workbench_css"])
        self.assertTrue(nav["has_dark_theme_css"])

        cards = result["cards"]
        self.assertEqual(cards["total"], 36)
        self.assertEqual(
            cards["sections"],
            {"candidates": 16, "hot": 8, "trend": 6, "cycle": 6},
        )
        self.assertEqual(
            cards["status_tags"],
            {"new": 27, "up": 9, "cont": 0, "untagged": 0},
        )
        self.assertEqual(cards["untagged_card_ids"], [])
        self.assertEqual(cards["meta_mismatches"], [])

        ed = result["editorial"]
        self.assertEqual(ed["tiers"], {"大題": 16, "中題": 13, "小題": 7})
        self.assertEqual(ed["missing_tier_ids"], [])
        self.assertEqual(ed["invalid_tier_ids"], [])
        self.assertEqual(ed["missing_rule_ids"], [])
        self.assertEqual(ed["hodgepodge_cards"], [])
        self.assertEqual(ed["naming_formula_count"], 36)

        self.assertEqual(result["watchlist"]["missing"], [])

    def test_real_2026_11_23_report_counts_and_structure(self) -> None:
        result = check_report.check_report(REPORT_2026_11_23)
        self.assertTrue(result["ok"])
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["warnings"], [])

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
        self.assertTrue(nav["has_manifest_script"])
        self.assertTrue(nav["has_workbench_script"])
        self.assertTrue(nav["has_workbench_css"])
        self.assertTrue(nav["has_dark_theme_css"])

        ed = result["editorial"]
        self.assertEqual(ed["missing_tier_ids"], [])
        self.assertEqual(ed["invalid_tier_ids"], [])
        self.assertEqual(ed["missing_rule_ids"], [])
        self.assertEqual(ed["hodgepodge_cards"], [])

    def test_real_2026_11_16_report_counts_and_structure(self) -> None:
        result = check_report.check_report(REPORT_2026_11_16)
        self.assertTrue(result["ok"])
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["warnings"], [])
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

    def test_all_reports_conform_to_unified_standard_zero_errors_zero_warnings(self) -> None:
        report_paths = sorted(REPORTS_DIR.glob("travel_topics_*.html"))
        self.assertGreaterEqual(len(report_paths), 17)
        for path in report_paths:
            with self.subTest(report=path.name):
                res = check_report.check_report(path)
                self.assertTrue(res["ok"], f"{path.name} errors: {res['errors']}")
                self.assertEqual(res["errors"], [], f"{path.name} errors: {res['errors']}")
                self.assertEqual(res["warnings"], [], f"{path.name} warnings: {res['warnings']}")
                self.assertEqual(res["cards"]["untagged_card_ids"], [])
                self.assertEqual(res["editorial"]["missing_tier_ids"], [])
                self.assertEqual(res["editorial"]["invalid_tier_ids"], [])
                self.assertEqual(res["editorial"]["missing_rule_ids"], [])
                self.assertEqual(res["editorial"]["hodgepodge_cards"], [])

    def test_cli_json_and_human_output(self) -> None:
        buf_json = io.StringIO()
        with contextlib.redirect_stdout(buf_json):
            rc = check_report.main([str(REPORT_2026_12_07), "--json"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf_json.getvalue())
        self.assertEqual(parsed["cards"]["total"], 36)
        self.assertTrue(parsed["ok"])

        buf_txt = io.StringIO()
        with contextlib.redirect_stdout(buf_txt):
            rc2 = check_report.main([str(REPORT_2026_12_07)])
        self.assertEqual(rc2, 0)
        out = buf_txt.getvalue()
        self.assertIn("MediaTopicExplorer Report Check:", out)
        self.assertIn("Manifest JS  : OK (assets/manifest.js)", out)
        self.assertIn("Total: 36 (候選 16 · 熱門 8 · 趨勢 6 · 週期 6)", out)
        self.assertIn("Tiers: 大題 16 · 中題 13 · 小題 7", out)
        self.assertIn("Result: PASS (0 error(s))", out)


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

    def test_canonical_manifest_and_external_workbench_pass_zero_warnings(self) -> None:
        res = self._run_synthetic(_make_report_html(include_workbench=True))
        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["warnings"], [])
        nav = res["navigation"]
        self.assertTrue(nav["has_manifest_script"])
        self.assertEqual(nav["manifest_scripts"], ["assets/manifest.js"])
        self.assertTrue(nav["has_workbench_script"])
        self.assertEqual(nav["workbench_scripts"], ["assets/workbench.js"])
        self.assertTrue(nav["has_workbench_css"])
        self.assertEqual(nav["workbench_css_links"], ["assets/workbench.css"])
        rendered = check_report.format_human_report(res)
        self.assertIn("Manifest JS  : OK (assets/manifest.js)", rendered)
        self.assertIn("Workbench JS : OK (assets/workbench.js)", rendered)
        self.assertIn("Workbench CSS: OK (assets/workbench.css)", rendered)

    def test_missing_all_workbench_assets_warns_independently(self) -> None:
        res = self._run_synthetic(_make_report_html(include_workbench=False))
        self.assertEqual(res["exit_code"], 0)
        warn_codes = {w["code"] for w in res["warnings"]}
        self.assertEqual(
            warn_codes,
            {"missing_manifest_script", "missing_workbench_script", "missing_workbench_css"},
        )

    def test_missing_single_workbench_asset_warns_independently(self) -> None:
        res_no_man = self._run_synthetic(_make_report_html(include_manifest=False))
        self.assertEqual({w["code"] for w in res_no_man["warnings"]}, {"missing_manifest_script"})

        res_no_js = self._run_synthetic(_make_report_html(include_workbench_js=False))
        self.assertEqual({w["code"] for w in res_no_js["warnings"]}, {"missing_workbench_script"})

        res_no_css = self._run_synthetic(_make_report_html(include_workbench_css=False))
        self.assertEqual({w["code"] for w in res_no_css["warnings"]}, {"missing_workbench_css"})

    def test_legacy_static_back_link_and_inline_workbench_are_not_accepted(self) -> None:
        res = self._run_synthetic(
            _make_report_html(
                include_workbench=False,
                extra_head="<style data-workbench>/* inline */</style>",
                extra_body='<a href="../index.html">返回列表</a>',
                extra_script=(
                    '<script>window.__INDEX_HREF__="../index.html";</script>'
                    "<script data-workbench>/* inline */</script>"
                ),
            )
        )
        nav = res["navigation"]
        self.assertFalse(nav["has_manifest_script"])
        self.assertFalse(nav["has_workbench_script"])
        self.assertFalse(nav["has_workbench_css"])
        self.assertEqual(
            {w["code"] for w in res["warnings"]},
            {"missing_manifest_script", "missing_workbench_script", "missing_workbench_css"},
        )

    def test_external_cdn_assets_do_not_count_as_local(self) -> None:
        res = self._run_synthetic(
            _make_report_html(
                include_workbench=False,
                extra_head='<link rel="stylesheet" href="https://cdn.example.test/assets/workbench.css">',
                extra_script=(
                    '<script src="https://cdn.example.test/assets/manifest.js"></script>'
                    '<script src="https://cdn.example.test/assets/workbench.js"></script>'
                ),
            )
        )
        nav = res["navigation"]
        self.assertFalse(nav["has_manifest_script"])
        self.assertFalse(nav["has_workbench_script"])
        self.assertFalse(nav["has_workbench_css"])
        self.assertEqual(
            {w["code"] for w in res["warnings"]},
            {"missing_manifest_script", "missing_workbench_script", "missing_workbench_css"},
        )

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

    def test_status_tags_require_css_classes_and_warn_on_untagged(self) -> None:
        extra_card = (
            '<article class="card" id="x-1"><div class="body"><h3>未標狀態測試</h3>'
            '<div class="tags"><span class="tag">NEW</span><span class="tag tier tier-m">中題</span></div>'
            '<div class="rules"><span class="tag rule">⏰ 黃金窗口</span></div>'
            "</div></article>"
        )
        res = self._run_synthetic(
            _make_report_html(
                include_workbench=True,
                header_meta_summary="收錄 <b>候選 2・熱門 1・趨勢 1・週期 1</b>",
                extra_body=extra_card,
            )
        )
        self.assertEqual(res["cards"]["status_tags"]["untagged"], 1)
        self.assertEqual(res["cards"]["untagged_card_ids"], ["x-1"])
        self.assertIn("missing_status_tag", {w["code"] for w in res["warnings"]})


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

    def test_watchlist_alias_and_ascii_word_boundary(self) -> None:
        watchlist = {
            "updated": "2026-11-23",
            "items": [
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
            ],
        }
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

    def test_watchlist_rejects_legacy_list_and_alt_key_schemas(self) -> None:
        for bad_payload in (
            [{"id": "wl-1", "topic": "香港迪士尼", "status": "watching"}],
            {"watchlist": [{"id": "wl-1", "topic": "香港迪士尼", "status": "watching"}]},
        ):
            with tempfile.TemporaryDirectory() as td:
                report_p = Path(td) / "travel_topics_2026-11-23.html"
                wl_p = Path(td) / "watchlist.json"
                report_p.write_text(_make_report_html(include_workbench=True), encoding="utf-8")
                wl_p.write_text(json.dumps(bad_payload, ensure_ascii=False), encoding="utf-8")
                res = check_report.check_report(report_p, watchlist_path=wl_p)
                self.assertEqual(res["exit_code"], 1)
                self.assertIn("watchlist_invalid_schema", {e["code"] for e in res["errors"]})

    def test_missing_watchlist_file_returns_hard_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            report_p = Path(td) / "travel_topics_2026-11-23.html"
            report_p.write_text(_make_report_html(include_workbench=True), encoding="utf-8")
            res = check_report.check_report(report_p, watchlist_path=Path(td) / "nope.json")
            self.assertEqual(res["exit_code"], 1)
            self.assertIn("watchlist_not_found", {e["code"] for e in res["errors"]})

    def test_watchlist_check_after_defers_future_watching_but_not_overdue(self) -> None:
        watchlist = {
            "updated": "2026-12-07",
            "items": [
                {
                    "id": "wl-future",
                    "topic": "大阪民泊 2027/3 終報",
                    "status": "watching",
                    "check_after": "2027-03-31",
                },
                {
                    "id": "wl-due-now",
                    "topic": "KORAIL 罷工協商",
                    "status": "watching",
                    "check_after": "2026-12-07",
                },
                {
                    "id": "wl-overdue-future-date",
                    "topic": "Skyliner 恢復售票",
                    "status": "overdue",
                    "check_after": "2027-01-01",
                },
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            report_p = Path(td) / "travel_topics_2026-12-07.html"
            wl_p = Path(td) / "watchlist.json"
            report_p.write_text(
                _make_report_html(
                    title="旅遊話題洞察 2026-12-07",
                    cutoff_date="2026-12-07",
                    include_workbench=True,
                ),
                encoding="utf-8",
            )
            wl_p.write_text(json.dumps(watchlist, ensure_ascii=False), encoding="utf-8")

            res = check_report.check_report(report_p, watchlist_path=wl_p)
            self.assertEqual(res["exit_code"], 0)
            wl = res["watchlist"]
            self.assertEqual(wl["deferred_skipped"], 1)
            self.assertEqual([d["id"] for d in wl["deferred"]], ["wl-future"])
            self.assertEqual(wl["active_checked"], 2)
            self.assertEqual({m["id"] for m in wl["missing"]}, {"wl-due-now", "wl-overdue-future-date"})
            rendered = check_report.format_human_report(res)
            self.assertIn("deferred skipped 1", rendered)


class TestEditorialGuardrails(unittest.TestCase):
    def _build_editorial_html(self, cards_html: str) -> str:
        return f"""<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<title>旅遊話題洞察 2026-12-07</title>
<meta name="description" content="日本旅遊核心選題測試週報，涵蓋退稅、滑雪與吉伊卡哇快閃情報。">
<link rel="stylesheet" href="assets/workbench.css">
</head>
<body>
<header class="mast">
  <div class="meta"><span>資料截止 <b>2026-12-07（一）</b></span><span>收錄 <b>候選 2・熱門 1・趨勢 0・週期 0</b></span></div>
</header>
<main>
  <section id="now"><ol class="top"><li><a href="#c-1">首選</a></li></ol></section>
  <section id="candidates">{cards_html}</section>
  <section id="hot">
    <article class="card" id="h-1"><div class="body">
      <h3>日本退稅新制滿月炸鍋！6 大百貨下滑＋綁卡盜刷｜4 招自保＋OS DRUG＋省錢清單</h3>
      <div class="tags"><span class="tag up">↑ 升溫</span><span class="tag tier tier-l">大題</span><span class="tag dest">日本全國</span></div>
      <div class="rules"><span class="tag rule">⚡ 剛需工具</span></div>
    </div></article>
  </section>
  <section id="trend"></section>
  <section id="cycle"></section>
</main>
<script src="assets/manifest.js"></script>
<script src="assets/workbench.js" defer></script>
</body>
</html>"""

    def test_clean_japan_focused_editorial_report_passes_zero_warnings(self) -> None:
        cards = """
        <article class="card" id="c-1"><div class="body">
          <h3>吉伊卡哇 12 月東京＆鎌倉雙店連發！｜限定大頭麵包＋鎌倉八幡宮一日線＋交通攻略</h3>
          <div class="tags"><span class="tag new">NEW</span><span class="tag tier tier-s">小題</span><span class="tag dest">日本東京</span></div>
          <div class="rules"><span class="tag rule">🔥 頂級IP</span><span class="tag rule">🧭 行程綁定</span></div>
        </div></article>
        <article class="card" id="c-2"><div class="body">
          <h3>GALA 湯澤 12/12 先別帶雪板！12/12–18 僅觀光＋12/19 才能滑雪｜展望露台＋燒肉＋新幹線</h3>
          <div class="tags"><span class="tag new">NEW</span><span class="tag tier tier-m">中題</span><span class="tag dest">日本新潟</span></div>
          <div class="rules"><span class="tag rule">🔍 資訊落差</span><span class="tag rule">⏰ 黃金窗口</span></div>
        </div></article>
        """
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "travel_topics_2026-12-07.html"
            p.write_text(self._build_editorial_html(cards), encoding="utf-8")
            res = check_report.check_report(p)

        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["warnings"], [])
        ed = res["editorial"]
        self.assertEqual(ed["tiers"], {"大題": 1, "中題": 1, "小題": 1})
        self.assertEqual(ed["naming_formula_count"], 3)
        self.assertEqual(ed["hodgepodge_cards"], [])

    def test_flags_missing_tier_missing_rule_and_hodgepodge_headline(self) -> None:
        cards = """
        <article class="card" id="c-1"><div class="body">
          <h3>南山塔閉館＋首拆愛情鎖＋暖冬雪場減道＋首爾燈籠節＋華川山川魚</h3>
          <div class="tags"><span class="tag new">NEW</span><span class="tag dest">韓國首爾</span></div>
          <div class="rules"><span class="tag rule">⏰ 黃金窗口</span></div>
        </div></article>
        <article class="card" id="c-2"><div class="body">
          <h3>東京丸龜製麵×鬼滅之刃 12/8 開跑！｜限定天婦羅攻略</h3>
          <div class="tags"><span class="tag new">NEW</span><span class="tag tier tier-s">小題</span><span class="tag dest">日本全國</span></div>
        </div></article>
        """
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "travel_topics_2026-12-07.html"
            p.write_text(self._build_editorial_html(cards), encoding="utf-8")
            res = check_report.check_report(p)

        self.assertEqual(res["exit_code"], 0)
        warn_codes = {w["code"] for w in res["warnings"]}
        self.assertIn("missing_tier_tag", warn_codes)
        self.assertIn("missing_rule_tag", warn_codes)
        self.assertIn("hodgepodge_title", warn_codes)
        self.assertEqual(res["editorial"]["missing_tier_ids"], ["c-1"])
        self.assertEqual(res["editorial"]["missing_rule_ids"], ["c-2"])
        self.assertEqual([h["card_id"] for h in res["editorial"]["hodgepodge_cards"]], ["c-1"])

    def test_unconditional_editorial_enforcement_when_zero_tags_present(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "travel_topics_2026-11-23.html"
            p.write_text(_make_report_html(include_editorial_tags=False), encoding="utf-8")
            res = check_report.check_report(p)

        self.assertEqual(res["exit_code"], 0)
        ed = res["editorial"]
        self.assertEqual(ed["missing_tier_ids"], ["c-1", "c-2", "h-1", "t-1", "p-1"])
        self.assertEqual(ed["missing_rule_ids"], ["c-1", "c-2", "h-1", "t-1", "p-1"])
        warn_codes = {w["code"] for w in res["warnings"]}
        self.assertIn("missing_tier_tag", warn_codes)
        self.assertIn("missing_rule_tag", warn_codes)

    def test_flags_duplicate_tier_tags_on_single_card(self) -> None:
        cards = """
        <article class="card" id="c-1"><div class="body">
          <h3>東京退稅攻略！｜步驟一次看</h3>
          <div class="tags"><span class="tag new">NEW</span><span class="tag tier tier-l">大題</span><span class="tag tier tier-m">中題</span></div>
          <div class="rules"><span class="tag rule">⚡ 剛需工具</span></div>
        </div></article>
        <article class="card" id="c-2"><div class="body">
          <h3>橫濱燈飾！｜半日路線</h3>
          <div class="tags"><span class="tag new">NEW</span><span class="tag tier tier-m">中題</span></div>
          <div class="rules"><span class="tag rule">⏰ 黃金窗口</span></div>
        </div></article>
        """
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "travel_topics_2026-12-07.html"
            p.write_text(self._build_editorial_html(cards), encoding="utf-8")
            res = check_report.check_report(p)

        self.assertIn("invalid_tier_tag", {w["code"] for w in res["warnings"]})
        self.assertEqual(res["editorial"]["invalid_tier_ids"], ["c-1"])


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
