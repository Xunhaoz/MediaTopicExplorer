#!/usr/bin/env python3
"""Lightweight, non-invasive quality checker for MediaTopicExplorer HTML reports.

Usage:
    python3 scripts/check_report.py <report.html> [--watchlist reports/watchlist.json] [--check-images] [--json]

Offline structural checks use only the Python 3.12+ standard library.
Optional `--check-images` validates `<img src="...">` URLs concurrently via ThreadPoolExecutor.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import datetime
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable, Iterable

VOID_ELEMENTS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)

NON_VISIBLE_TAGS = frozenset({"script", "style", "noscript", "template"})

MIN_DESC_LENGTH = 20
MAX_DESC_LENGTH = 300

VALID_TIER_LABELS = frozenset({"大題", "中題", "小題"})
MAX_HOOK_PLUS_COUNT = 2  # 主標（｜之前）最多允許 2 個「＋」，>=3 視為大雜燴拼卡

SECTION_LABELS: dict[str, str] = {
    "candidates": "候選",
    "hot": "熱門",
    "trend": "趨勢",
    "cycle": "週期",
}

DATE_RE = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)")

# Browser-like headers to avoid 406 / bot-filter false negatives (e.g. TV Asahi).
DEFAULT_IMAGE_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "image/*,*/*;q=0.8",
    "Accept-Language": "zh-TW,zh;q=0.9,ja;q=0.8,en-US;q=0.7,en;q=0.6",
}

# Watchlist keyword extraction helpers.
LATIN_ENTITY_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*")
TOKEN_SPLIT_RE = re.compile(r"[\s/／、,，・·｜|：:；;（）()「」『』《》〈〉—–\-＋+]+")
COMPOUND_SPLIT_RE = re.compile(
    r"(?:與|和|及|是否|元旦|春節|跨年|冬季|夏季|黑五|感恩節|雙\s*12|無限期)"
)

GENERIC_ASCII_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "new",
        "vs",
        "update",
        "status",
        "check",
        "open",
        "close",
        "info",
        "news",
        "ota",
        "pdf",
        "app",
        "qr",
        "ai",
        "ugc",
        "ig",
        "yt",
    }
)

GENERIC_CJK_AFFIXES = (
    "待確認",
    "官方公告",
    "網路訂位",
    "官網售票",
    "恢復售票",
    "售票恢復",
    "訂位恢復",
    "預算表決",
    "罷工協商",
    "地點秒數",
    "延長公告",
    "國會決議",
    "稽查後續",
    "兌換券",
    "售票日",
    "外國人",
    "公告",
    "表決",
    "協商",
    "恢復",
    "更新",
    "細節",
    "延長",
    "進度",
    "結果",
    "狀態",
    "地點",
    "秒數",
    "原文",
    "網路",
    "訂位",
    "售票",
    "官網",
    "停售",
    "開賣",
    "開放",
    "截止",
    "確認",
    "追蹤",
    "罷工",
    "預算",
    "國會",
    "決議",
    "草案",
    "預告",
    "後續",
    "稽查",
    "日期",
    "揭曉",
    "開搶",
    "免費",
    "古蹟",
    "景點",
    "優惠",
    "促銷",
    "新規",
    "新制",
    "是否",
    "通知",
    "方案",
    "措施",
    "問題",
    "與",
    "和",
    "及",
)

GENERIC_REGION_PREFIXES = ("日本", "韓國", "台灣", "香港", "澳門", "泰國", "越南", "歐洲")

TRAVEL_TOPIC_ALIASES: dict[str, tuple[str, ...]] = {
    "香港迪士尼": ("港迪",),
    "港迪": ("香港迪士尼",),
    "東京迪士尼": ("東迪",),
    "日本環球影城": ("USJ",),
    "幻彩詠香江": ("幻彩",),
    "羽田機場": ("羽田",),
    "成田機場": ("成田",),
    "關西機場": ("關空",),
}


@dataclass
class Node:
    """Lightweight HTML DOM node built via standard-library HTMLParser."""

    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[Node] = field(default_factory=list)
    text_chunks: list[str] = field(default_factory=list)
    parent: Node | None = None

    @property
    def id(self) -> str | None:
        val = self.attrs.get("id")
        return val.strip() if val is not None and val.strip() else None

    @property
    def classes(self) -> set[str]:
        raw = self.attrs.get("class", "")
        return set(raw.split()) if raw else set()

    def has_class(self, cls: str) -> bool:
        return cls in self.classes

    def iter_elements(self, tag: str | None = None) -> Iterable[Node]:
        for child in self.children:
            if tag is None or child.tag == tag:
                yield child
            yield from child.iter_elements(tag)

    def find_all(
        self,
        *,
        tag: str | None = None,
        cls: str | None = None,
        id_: str | None = None,
    ) -> list[Node]:
        out: list[Node] = []
        for el in self.iter_elements(tag):
            if cls is not None and not el.has_class(cls):
                continue
            if id_ is not None and el.id != id_:
                continue
            out.append(el)
        return out

    def find_first(
        self,
        *,
        tag: str | None = None,
        cls: str | None = None,
        id_: str | None = None,
    ) -> Node | None:
        for el in self.iter_elements(tag):
            if cls is not None and not el.has_class(cls):
                continue
            if id_ is not None and el.id != id_:
                continue
            return el
        return None

    def text(self, *, exclude_tags: frozenset[str] = frozenset()) -> str:
        parts: list[str] = []

        def _walk(node: Node) -> None:
            if node.tag in exclude_tags:
                return
            parts.extend(node.text_chunks)
            for child in node.children:
                _walk(child)

        _walk(self)
        return "".join(parts)

    def ancestors(self) -> Iterable[Node]:
        cur = self.parent
        while cur is not None:
            yield cur
            cur = cur.parent


class _DOMBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node(tag="#document")
        self._stack: list[Node] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        attr_map = {k.lower(): (v if v is not None else "") for k, v in attrs}
        parent = self._stack[-1]
        node = Node(tag=tag_l, attrs=attr_map, parent=parent)
        parent.children.append(node)
        if tag_l not in VOID_ELEMENTS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        attr_map = {k.lower(): (v if v is not None else "") for k, v in attrs}
        parent = self._stack[-1]
        node = Node(tag=tag_l, attrs=attr_map, parent=parent)
        parent.children.append(node)

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l in VOID_ELEMENTS:
            return
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx].tag == tag_l:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if data:
            self._stack[-1].text_chunks.append(data)


def parse_html(html_text: str) -> Node:
    """Parse an HTML string into a lightweight Node tree."""
    builder = _DOMBuilder()
    builder.feed(html_text)
    builder.close()
    return builder.root


@dataclass
class Issue:
    code: str
    check: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "code": self.code,
            "check": self.check,
            "message": self.message,
        }
        if self.details:
            out["details"] = self.details
        return out


@dataclass
class ImageCheckResult:
    url: str
    ok: bool
    status: int | None
    content_type: str | None
    error: str | None
    elapsed_ms: int
    card_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


def _extract_valid_date(text: str) -> tuple[str | None, bool]:
    """Return (date_str, is_valid_calendar_date) for first YYYY-MM-DD match."""
    match = DATE_RE.search(text)
    if not match:
        return None, False
    date_str = match.group(1)
    try:
        datetime.date.fromisoformat(date_str)
        return date_str, True
    except ValueError:
        return date_str, False


def _is_local_asset(raw: str, expected_name: str) -> bool:
    """Return True if raw is a local relative asset path ending with expected_name."""
    cleaned = raw.strip()
    if not cleaned:
        return False
    parsed = urllib.parse.urlsplit(cleaned)
    if parsed.scheme or parsed.netloc:
        return False
    return Path(parsed.path).name.lower() == expected_name.lower()


def _extract_meta_description(doc: Node) -> str | None:
    for meta in doc.iter_elements("meta"):
        if meta.attrs.get("name", "").strip().lower() == "description":
            return meta.attrs.get("content", "")
    return None


def check_metadata(
    doc: Node,
    filename: str,
    errors: list[Issue],
    warnings: list[Issue],
) -> dict[str, Any]:
    title_node = doc.find_first(tag="title")
    title_text = title_node.text().strip() if title_node is not None else ""
    title_date, title_date_valid = _extract_valid_date(title_text)
    filename_date, filename_date_valid = _extract_valid_date(filename)

    if not title_text:
        errors.append(
            Issue(
                code="missing_title",
                check="metadata",
                message="Missing or empty <title> element.",
            )
        )
    elif title_date is None:
        errors.append(
            Issue(
                code="title_missing_date",
                check="metadata",
                message=f"<title> ({title_text!r}) does not contain a YYYY-MM-DD date.",
            )
        )
    elif not title_date_valid:
        errors.append(
            Issue(
                code="invalid_title_date",
                check="metadata",
                message=f"<title> contains an invalid calendar date: {title_date}.",
            )
        )

    date_match: bool | None = None
    if filename_date is not None:
        if not filename_date_valid:
            errors.append(
                Issue(
                    code="invalid_filename_date",
                    check="metadata",
                    message=f"Filename ({filename!r}) contains an invalid calendar date: {filename_date}.",
                )
            )
            date_match = False
        elif title_date is not None:
            date_match = title_date == filename_date
            if not date_match:
                errors.append(
                    Issue(
                        code="title_date_mismatch",
                        check="metadata",
                        message=(
                            f"<title> date ({title_date}) does not match "
                            f"filename date ({filename_date})."
                        ),
                        details={
                            "title_date": title_date,
                            "filename_date": filename_date,
                        },
                    )
                )

    raw_desc = _extract_meta_description(doc)
    desc_text = raw_desc.strip() if raw_desc is not None else ""
    desc_len = len(desc_text)

    if raw_desc is None:
        errors.append(
            Issue(
                code="missing_meta_description",
                check="metadata",
                message='Missing <meta name="description"> element.',
            )
        )
    elif desc_len == 0:
        errors.append(
            Issue(
                code="empty_meta_description",
                check="metadata",
                message='<meta name="description"> content is empty.',
            )
        )
    elif desc_len < MIN_DESC_LENGTH:
        warnings.append(
            Issue(
                code="short_meta_description",
                check="metadata",
                message=(
                    f'<meta name="description"> is short ({desc_len} chars; '
                    f"recommended {MIN_DESC_LENGTH}-{MAX_DESC_LENGTH})."
                ),
                details={"length": desc_len},
            )
        )
    elif desc_len > MAX_DESC_LENGTH:
        warnings.append(
            Issue(
                code="long_meta_description",
                check="metadata",
                message=(
                    f'<meta name="description"> is very long ({desc_len} chars; '
                    f"recommended {MIN_DESC_LENGTH}-{MAX_DESC_LENGTH})."
                ),
                details={"length": desc_len},
            )
        )

    return {
        "title": title_text or None,
        "title_date": title_date,
        "filename_date": filename_date,
        "date_match": date_match,
        "description": desc_text or None,
        "description_length": desc_len,
    }


def check_navigation_and_theme(
    doc: Node,
    warnings: list[Issue],
) -> dict[str, Any]:
    manifest_scripts: list[str] = []
    workbench_scripts: list[str] = []
    for script in doc.iter_elements("script"):
        src = script.attrs.get("src", "").strip()
        if not src:
            continue
        if _is_local_asset(src, "manifest.js"):
            manifest_scripts.append(src)
        if _is_local_asset(src, "workbench.js"):
            workbench_scripts.append(src)

    workbench_css_links: list[str] = []
    for link in doc.iter_elements("link"):
        rel = link.attrs.get("rel", "").lower()
        href = link.attrs.get("href", "").strip()
        if "stylesheet" in rel and _is_local_asset(href, "workbench.css"):
            workbench_css_links.append(href)

    has_manifest_script = bool(manifest_scripts)
    has_workbench_script = bool(workbench_scripts)
    has_workbench_css = bool(workbench_css_links)

    style_text = "\n".join(s.text() for s in doc.iter_elements("style"))
    has_dark_theme_css = bool(
        re.search(
            r"prefers-color-scheme\s*:\s*dark|data-theme\s*=\s*[\"']dark[\"']",
            style_text,
            re.I,
        )
        or has_workbench_css
    )

    if not has_manifest_script:
        warnings.append(
            Issue(
                code="missing_manifest_script",
                check="navigation",
                message="Missing local manifest script (assets/manifest.js) for hub back-link and issue navigation.",
            )
        )

    if not has_workbench_script:
        warnings.append(
            Issue(
                code="missing_workbench_script",
                check="navigation",
                message=(
                    "Missing local workbench script (assets/workbench.js) "
                    "for interactive filters, shortlist drawer, and theme toggle."
                ),
            )
        )

    if not has_workbench_css:
        warnings.append(
            Issue(
                code="missing_workbench_css",
                check="navigation",
                message="Missing local workbench stylesheet (assets/workbench.css).",
            )
        )

    if not has_dark_theme_css:
        warnings.append(
            Issue(
                code="missing_dark_theme_css",
                check="navigation",
                message="No dark-mode CSS rules (prefers-color-scheme: dark / data-theme) detected.",
            )
        )

    return {
        "has_manifest_script": has_manifest_script,
        "manifest_scripts": manifest_scripts,
        "has_workbench_script": has_workbench_script,
        "workbench_scripts": workbench_scripts,
        "has_workbench_css": has_workbench_css,
        "workbench_css_links": workbench_css_links,
        "has_dark_theme_css": has_dark_theme_css,
    }


def _anchor_scope(node: Node) -> str:
    in_watch = False
    in_now = False
    in_toc = False
    for anc in node.ancestors():
        if anc.has_class("watch"):
            in_watch = True
        if anc.id == "now":
            in_now = True
        if anc.tag == "nav" and anc.has_class("toc"):
            in_toc = True
    if in_now and in_watch:
        return "#now/.watch"
    if in_now:
        return "#now"
    if in_watch:
        return ".watch"
    if in_toc:
        return "nav.toc"
    return "document"


def check_anchors(
    doc: Node,
    errors: list[Issue],
    warnings: list[Issue],
) -> dict[str, Any]:
    id_counts: dict[str, int] = {}
    for el in doc.iter_elements():
        el_id = el.id
        if el_id is not None:
            id_counts[el_id] = id_counts.get(el_id, 0) + 1

    all_ids = set(id_counts.keys())
    duplicate_ids = sorted(k for k, v in id_counts.items() if v > 1)
    if duplicate_ids:
        warnings.append(
            Issue(
                code="duplicate_ids",
                check="anchors",
                message=f"Duplicate element IDs found: {', '.join(duplicate_ids)}",
                details={"duplicate_ids": duplicate_ids},
            )
        )

    now_sec = doc.find_first(id_="now")
    top5_count = 0
    if now_sec is not None:
        top_ol = now_sec.find_first(tag="ol", cls="top")
        if top_ol is not None:
            top5_count = sum(1 for c in top_ol.children if c.tag == "li")

    now_watch_links = 0
    total_internal_links = 0
    broken: list[dict[str, str]] = []

    for a in doc.iter_elements("a"):
        href = a.attrs.get("href", "").strip()
        if not href.startswith("#") or href == "#":
            continue
        target = href[1:]
        scope = _anchor_scope(a)
        total_internal_links += 1
        if scope in {"#now", ".watch", "#now/.watch"}:
            now_watch_links += 1
        if target not in all_ids:
            label = " ".join(a.text().split())[:80]
            broken.append({"href": href, "target": target, "scope": scope, "label": label})
            errors.append(
                Issue(
                    code="broken_anchor",
                    check="anchors",
                    message=f'Broken internal anchor {href} in {scope} ({label or "no label"}).',
                    details={"href": href, "target": target, "scope": scope, "label": label},
                )
            )

    return {
        "total_ids": len(all_ids),
        "duplicate_ids": duplicate_ids,
        "top5_count": top5_count,
        "now_watch_links": now_watch_links,
        "total_internal_links": total_internal_links,
        "broken": broken,
    }


def _classify_card_status(card: Node) -> str:
    for span in card.iter_elements("span"):
        if not span.has_class("tag"):
            continue
        classes = span.classes
        if "new" in classes:
            return "new"
        if "up" in classes:
            return "up"
        if "cont" in classes:
            return "cont"
    return "untagged"


def _card_section(card: Node) -> str | None:
    for anc in card.ancestors():
        if anc.tag == "section" and anc.id in SECTION_LABELS:
            return anc.id
    return None


def _parse_header_meta_counts(meta_text: str) -> dict[str, int]:
    claimed: dict[str, int] = {}
    for sec_id, label in SECTION_LABELS.items():
        m = re.search(rf"{label}\s*(\d+)", meta_text)
        if m:
            claimed[sec_id] = int(m.group(1))
    m_total = re.search(r"(?:完整卡|共收錄|共)\s*(\d+)\s*張", meta_text)
    if m_total:
        claimed["total"] = int(m_total.group(1))
    return claimed


def check_cards_and_sections(
    doc: Node,
    title_date: str | None,
    warnings: list[Issue],
) -> dict[str, Any]:
    section_counts = {sec_id: 0 for sec_id in SECTION_LABELS}
    outside_known = 0
    status_counts = {"new": 0, "up": 0, "cont": 0, "untagged": 0}
    untagged_card_ids: list[str] = []
    with_image = 0
    no_image_placeholder = 0

    cards = [el for el in doc.iter_elements("article") if el.has_class("card")]
    for card in cards:
        sec = _card_section(card)
        if sec is not None:
            section_counts[sec] += 1
        else:
            outside_known += 1

        status = _classify_card_status(card)
        status_counts[status] += 1
        if status == "untagged":
            untagged_card_ids.append(card.id or "unknown")

        imgs = [img for img in card.iter_elements("img") if img.attrs.get("src", "").strip()]
        if imgs:
            with_image += 1
        else:
            no_image_placeholder += 1

    total_cards = len(cards)
    total_img_tags = sum(1 for _ in doc.iter_elements("img"))

    # Inspect header .meta text for claimed counts and cutoff date.
    header = doc.find_first(tag="header")
    meta_node = (
        header.find_first(cls="meta") if header is not None else doc.find_first(cls="meta")
    )
    meta_text = " ".join(meta_node.text().split()) if meta_node is not None else ""
    meta_claimed = _parse_header_meta_counts(meta_text) if meta_text else {}
    meta_mismatches: list[dict[str, Any]] = []

    for sec_id, label in SECTION_LABELS.items():
        if sec_id in meta_claimed and meta_claimed[sec_id] != section_counts[sec_id]:
            mismatch = {
                "field": sec_id,
                "label": label,
                "claimed": meta_claimed[sec_id],
                "actual": section_counts[sec_id],
            }
            meta_mismatches.append(mismatch)
            warnings.append(
                Issue(
                    code="meta_count_mismatch",
                    check="cards",
                    message=(
                        f"Header .meta claims {label} {meta_claimed[sec_id]}, "
                        f"but #{sec_id} actually has {section_counts[sec_id]} card(s)."
                    ),
                    details=mismatch,
                )
            )

    if "total" in meta_claimed and meta_claimed["total"] != total_cards:
        mismatch = {
            "field": "total",
            "label": "總卡數",
            "claimed": meta_claimed["total"],
            "actual": total_cards,
        }
        meta_mismatches.append(mismatch)
        warnings.append(
            Issue(
                code="meta_count_mismatch",
                check="cards",
                message=(
                    f"Header .meta claims {meta_claimed['total']} total cards, "
                    f"but document actually has {total_cards}."
                ),
                details=mismatch,
            )
        )

    if meta_text and title_date:
        m_cutoff = re.search(r"資料截止\s*(\d{4}-\d{2}-\d{2})", meta_text)
        if m_cutoff and m_cutoff.group(1) != title_date:
            warnings.append(
                Issue(
                    code="meta_date_mismatch",
                    check="cards",
                    message=(
                        f"Header .meta cutoff date ({m_cutoff.group(1)}) differs from "
                        f"<title> date ({title_date})."
                    ),
                    details={"meta_date": m_cutoff.group(1), "title_date": title_date},
                )
            )

    # Also cross-check summary heading in #now .watch if it states card/status counts.
    now_sec = doc.find_first(id_="now")
    if now_sec is not None:
        for watch in now_sec.find_all(cls="watch"):
            h3 = watch.find_first(tag="h3")
            if h3 is None:
                continue
            h3_text = " ".join(h3.text().split())
            if "相對" not in h3_text:
                continue
            watch_checks = [
                ("total", "完整卡", r"完整卡\s*(\d+)", total_cards),
                ("new", "NEW", r"\bNEW\s*(\d+)", status_counts["new"]),
                ("up", "↑", r"↑\s*(\d+)", status_counts["up"]),
                ("cont", "延續", r"延續\s*(\d+)", status_counts["cont"]),
            ]
            for key, label, pattern, actual in watch_checks:
                m = re.search(pattern, h3_text)
                if m and int(m.group(1)) != actual:
                    mismatch = {
                        "field": f"watch_{key}",
                        "label": label,
                        "claimed": int(m.group(1)),
                        "actual": actual,
                    }
                    meta_mismatches.append(mismatch)
                    warnings.append(
                        Issue(
                            code="summary_count_mismatch",
                            check="cards",
                            message=(
                                f"#now summary heading claims {label} {m.group(1)}, "
                                f"but cards actually have {actual}."
                            ),
                            details=mismatch,
                        )
                    )

    if untagged_card_ids:
        warnings.append(
            Issue(
                code="missing_status_tag",
                check="cards",
                message=(
                    f"{len(untagged_card_ids)} card(s) missing canonical status tag "
                    f"(.tag.new / .tag.up / .tag.cont): {', '.join(untagged_card_ids)}"
                ),
                details={"card_ids": untagged_card_ids},
            )
        )

    if total_cards == 0:
        warnings.append(
            Issue(
                code="no_cards_found",
                check="cards",
                message="No <article class='card'> elements found in report.",
            )
        )

    return {
        "total": total_cards,
        "sections": section_counts,
        "outside_known_sections": outside_known,
        "status_tags": status_counts,
        "untagged_card_ids": untagged_card_ids,
        "images": {
            "with_image": with_image,
            "no_image_placeholder": no_image_placeholder,
            "total_img_tags": total_img_tags,
        },
        "meta_claimed": meta_claimed,
        "meta_mismatches": meta_mismatches,
    }


def _strip_generic_cjk(token: str) -> str:
    cur = token.strip()
    changed = True
    while changed and cur:
        changed = False
        for affix in GENERIC_CJK_AFFIXES:
            if cur == affix:
                return ""
            if cur.endswith(affix) and len(cur) > len(affix):
                cur = cur[: -len(affix)]
                changed = True
            elif cur.startswith(affix) and len(cur) > len(affix):
                cur = cur[len(affix) :]
                changed = True
        for prefix in GENERIC_REGION_PREFIXES:
            if cur == prefix:
                return ""
            if cur.startswith(prefix) and len(cur) - len(prefix) >= 4:
                cur = cur[len(prefix) :]
                changed = True
    return cur


def extract_topic_keywords(topic: str, explicit_keywords: list[str] | None = None) -> list[str]:
    """Extract distinctive CJK and Latin keywords from a watchlist topic string."""
    if explicit_keywords:
        cleaned = [str(k).strip() for k in explicit_keywords if str(k).strip()]
        if cleaned:
            return cleaned

    raw = topic.strip()
    if not raw:
        return []

    keywords: list[str] = []

    def _add(kw: str) -> None:
        kw = kw.strip()
        if not kw:
            return
        if re.fullmatch(r"\d+(?:[./-]\d+)*", kw):
            return
        if kw not in keywords:
            keywords.append(kw)
        for full_term, aliases in TRAVEL_TOPIC_ALIASES.items():
            if full_term in kw:
                for alias in aliases:
                    if alias not in keywords:
                        keywords.append(alias)

    # 1. Extract protected Latin / hyphenated alphanumeric identifiers (e.g., K-ETA, Skyliner, KORAIL).
    for m in LATIN_ENTITY_RE.finditer(raw):
        tok = m.group(0)
        if len(tok) >= 2 and tok.lower() not in GENERIC_ASCII_STOPWORDS:
            _add(tok)

    # 2. Extract CJK / mixed tokens after removing pure Latin chunks and date/count expressions.
    without_latin = LATIN_ENTITY_RE.sub(" ", raw)
    # Remove date-like tokens (2027, 11/30, 12/10) and numeric quantifiers (13 處, 2 場),
    # while preserving compound names like 雙12.
    without_dates = re.sub(
        r"(?<!\S)\d{4}(?!\S)|\b\d{1,2}/\d{1,2}\b|(?<!\S)\d+\s*[處間張家個項名次座站班場天日]?(?=\s|$|[^\d])",
        " ",
        without_latin,
    )

    for raw_part in TOKEN_SPLIT_RE.split(without_dates):
        part = raw_part.strip()
        if not part:
            continue
        sub_parts = COMPOUND_SPLIT_RE.split(part)
        if len(sub_parts) > 1:
            for sub in sub_parts:
                sub_clean = _strip_generic_cjk(sub)
                if len(sub_clean) >= 2:
                    _add(sub_clean)
        else:
            stripped = _strip_generic_cjk(part)
            if len(stripped) >= 2:
                _add(stripped)

    if not keywords:
        _add(raw)
    return keywords


def _keyword_in_text(keyword: str, visible_norm: str, visible_compact: str) -> bool:
    kw_low = keyword.lower().strip()
    if not kw_low:
        return False
    # ASCII / Latin token: check alphanumeric boundaries so e.g. "EES" doesn't match "fees".
    if kw_low.isascii():
        pattern = rf"(?<![a-z0-9]){re.escape(kw_low)}(?![a-z0-9])"
        return re.search(pattern, visible_norm) is not None
    # CJK / mixed phrase: ignore internal whitespace so "雙12" matches "雙 12".
    kw_compact = re.sub(r"\s+", "", kw_low)
    return kw_compact in visible_compact


def check_editorial(
    doc: Node,
    warnings: list[Issue],
) -> dict[str, Any]:
    """Check editorial playbook tags (tier / rule) and anti-hodgepodge single-topic titles.

    - Unconditionally requires exactly 1 valid tier tag (.tag.tier: 大題／中題／小題) and at least
      1 rule tag (.tag.rule / .tag.rule-warn) on every <article class="card">.
    - Anti-hodgepodge check flags cards whose main headline (before '｜') packs >=3 '＋' separators.
    - Tracks naming_formula_count (｜/！) for reporting without warning on legacy headlines.
    - Deliberately does NOT warn on Japan concentration or non-Japan absence (Japan-first positioning).
    """
    cards = [el for el in doc.iter_elements("article") if el.has_class("card")]
    tier_counts: dict[str, int] = {"大題": 0, "中題": 0, "小題": 0}
    card_info: list[dict[str, Any]] = []

    for card in cards:
        cid = card.id or "unknown"
        h3 = card.find_first(tag="h3")
        h3_text = " ".join(h3.text().split()) if h3 is not None else ""
        hook = h3_text.split("｜", 1)[0]
        hook_plus = hook.count("＋")
        has_formula = ("｜" in h3_text) or ("！" in h3_text)

        tiers: list[str] = []
        pos_rules: list[str] = []
        warn_rules: list[str] = []

        for span in card.iter_elements("span"):
            cls = span.classes
            txt = span.text().strip()
            if "tier" in cls:
                tiers.append(txt)
                if txt in tier_counts:
                    tier_counts[txt] += 1
            elif "rule-warn" in cls:
                warn_rules.append(txt)
            elif "rule" in cls:
                pos_rules.append(txt)

        card_info.append(
            {
                "id": cid,
                "title": h3_text,
                "hook_plus": hook_plus,
                "has_formula": has_formula,
                "tiers": tiers,
                "rules": pos_rules,
                "rule_warns": warn_rules,
            }
        )

    missing_tier_ids: list[str] = []
    invalid_tier_ids: list[str] = []
    missing_rule_ids: list[str] = []
    hodgepodge_cards: list[dict[str, Any]] = []

    for info in card_info:
        cid = info["id"]
        valid_tiers = [t for t in info["tiers"] if t in VALID_TIER_LABELS]
        if not valid_tiers:
            missing_tier_ids.append(cid)
            warnings.append(
                Issue(
                    code="missing_tier_tag",
                    check="editorial",
                    message=f"Card {cid} is missing a valid tier tag (大題／中題／小題).",
                    details={"card_id": cid, "found_tiers": info["tiers"]},
                )
            )
        elif len(valid_tiers) > 1 or len(info["tiers"]) != len(valid_tiers):
            invalid_tier_ids.append(cid)
            warnings.append(
                Issue(
                    code="invalid_tier_tag",
                    check="editorial",
                    message=(
                        f"Card {cid} must have exactly 1 valid tier tag (大題／中題／小題), "
                        f"found: {info['tiers']}."
                    ),
                    details={"card_id": cid, "found_tiers": info["tiers"]},
                )
            )

        if not info["rules"] and not info["rule_warns"]:
            missing_rule_ids.append(cid)
            warnings.append(
                Issue(
                    code="missing_rule_tag",
                    check="editorial",
                    message=f"Card {cid} is missing editorial rule tags (.tag.rule / .tag.rule-warn).",
                    details={"card_id": cid},
                )
            )

        if info["hook_plus"] > MAX_HOOK_PLUS_COUNT:
            entry = {
                "card_id": cid,
                "hook_plus_count": info["hook_plus"],
                "title": info["title"],
            }
            hodgepodge_cards.append(entry)
            warnings.append(
                Issue(
                    code="hodgepodge_title",
                    check="editorial",
                    message=(
                        f"Card {cid} main headline packs {info['hook_plus']} '＋' separators "
                        f"(possible multi-topic hodgepodge): {info['title'][:70]}"
                    ),
                    details=entry,
                )
            )

    return {
        "total_cards": len(cards),
        "tiers": tier_counts,
        "naming_formula_count": sum(1 for i in card_info if i["has_formula"]),
        "missing_tier_ids": missing_tier_ids,
        "invalid_tier_ids": invalid_tier_ids,
        "missing_rule_ids": missing_rule_ids,
        "hodgepodge_cards": hodgepodge_cards,
    }


def _parse_iso_date(raw: Any) -> datetime.date | None:
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return None
    try:
        return datetime.date.fromisoformat(s)
    except ValueError:
        return None


def check_watchlist(
    doc: Node,
    watchlist_path: Path,
    errors: list[Issue],
    warnings: list[Issue],
    *,
    report_date: str | None = None,
) -> dict[str, Any]:
    if not watchlist_path.exists():
        errors.append(
            Issue(
                code="watchlist_not_found",
                check="watchlist",
                message=f"Watchlist file not found: {watchlist_path}",
            )
        )
        return {"file": str(watchlist_path), "error": "file_not_found"}

    try:
        raw_data = json.loads(watchlist_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(
            Issue(
                code="watchlist_invalid_json",
                check="watchlist",
                message=f"Failed to parse watchlist JSON ({watchlist_path}): {exc}",
            )
        )
        return {"file": str(watchlist_path), "error": str(exc)}

    if not isinstance(raw_data, dict) or not isinstance(raw_data.get("items"), list):
        errors.append(
            Issue(
                code="watchlist_invalid_schema",
                check="watchlist",
                message="Watchlist JSON must be an object with an 'items' list.",
            )
        )
        return {"file": str(watchlist_path), "error": "invalid_schema"}
    items = raw_data["items"]

    body = doc.find_first(tag="body") or doc
    visible_text = body.text(exclude_tags=NON_VISIBLE_TAGS)
    visible_norm = re.sub(r"\s+", " ", visible_text).lower()
    visible_compact = re.sub(r"\s+", "", visible_text).lower()

    matched: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    deferred: list[dict[str, Any]] = []
    resolved_skipped = 0
    deferred_skipped = 0
    parsed_report_date = _parse_iso_date(report_date)

    for item in items:
        if not isinstance(item, dict):
            continue
        status = str(item.get("status", "")).strip().lower()
        if status not in {"watching", "overdue"}:
            resolved_skipped += 1
            continue

        item_id = str(item.get("id", "")).strip()
        topic = str(item.get("topic", "")).strip()
        expected_date = str(item.get("expected_date", "")).strip()
        check_after_raw = str(item.get("check_after", "")).strip()
        check_after_date = _parse_iso_date(check_after_raw)
        if (
            status == "watching"
            and parsed_report_date is not None
            and check_after_date is not None
            and check_after_date > parsed_report_date
        ):
            deferred_skipped += 1
            deferred.append(
                {
                    "id": item_id,
                    "topic": topic,
                    "check_after": check_after_raw,
                }
            )
            continue

        explicit_kw = item.get("keywords") if isinstance(item.get("keywords"), list) else None
        keywords = extract_topic_keywords(topic, explicit_kw)

        hits = [kw for kw in keywords if _keyword_in_text(kw, visible_norm, visible_compact)]
        if hits:
            matched.append(
                {
                    "id": item_id,
                    "topic": topic,
                    "status": status,
                    "matched_keywords": hits,
                }
            )
        else:
            entry = {
                "id": item_id,
                "topic": topic,
                "status": status,
                "expected_date": expected_date,
                "searched_keywords": keywords,
            }
            missing.append(entry)
            id_prefix = f"[{item_id}] " if item_id else ""
            warnings.append(
                Issue(
                    code="watchlist_missing_topic",
                    check="watchlist",
                    message=(
                        f"Active watchlist item ({status}) {id_prefix}{topic!r} "
                        f"is not mentioned in report (searched: {', '.join(keywords)})."
                    ),
                    details=entry,
                )
            )

    return {
        "file": str(watchlist_path),
        "total_items": len(items),
        "active_checked": len(matched) + len(missing),
        "resolved_skipped": resolved_skipped,
        "deferred_skipped": deferred_skipped,
        "matched": matched,
        "missing": missing,
        "deferred": deferred,
    }


def _collect_images(doc: Node) -> list[tuple[str, str | None]]:
    """Collect (src, enclosing_card_id) for every <img> in document order."""
    out: list[tuple[str, str | None]] = []
    for img in doc.iter_elements("img"):
        src = img.attrs.get("src", "").strip()
        card_id: str | None = None
        for anc in img.ancestors():
            if anc.tag == "article" and anc.has_class("card"):
                card_id = anc.id
                break
        out.append((src, card_id))
    return out


def probe_image_url(
    url: str,
    *,
    timeout: float = 10.0,
    retries: int = 1,
    headers: dict[str, str] | None = None,
) -> tuple[bool, int | None, str | None, str | None]:
    """Validate a single HTTP(S) image URL using HEAD with GET fallback.

    Returns (ok, status_code, content_type, error_message).
    """
    req_headers = dict(DEFAULT_IMAGE_HEADERS)
    if headers:
        req_headers.update(headers)

    def _attempt(method: str) -> tuple[int, str]:
        req = urllib.request.Request(url, headers=req_headers, method=method)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", None) or resp.getcode()
            ctype = (
                resp.headers.get("Content-Type")
                or resp.headers.get("content-type")
                or ""
            )
            return int(status), ctype

    last_error: str | None = None
    last_status: int | None = None
    last_ctype: str | None = None

    for attempt_idx in range(retries + 1):
        try:
            try:
                status, ctype = _attempt("HEAD")
                # Some servers omit Content-Type on HEAD; verify with GET if missing.
                if 200 <= status < 300 and not ctype:
                    status, ctype = _attempt("GET")
            except urllib.error.HTTPError as head_err:
                if head_err.code in {400, 403, 405, 406, 501}:
                    head_err.close()
                    status, ctype = _attempt("GET")
                else:
                    raise

            mime = ctype.split(";")[0].strip().lower() if ctype else ""
            if 200 <= status < 300 and mime.startswith("image/"):
                return True, status, mime, None
            if 200 <= status < 300:
                return (
                    False,
                    status,
                    mime or None,
                    f"non-image content-type: {mime or 'missing'}",
                )
            return False, status, mime or None, f"HTTP {status}"
        except urllib.error.HTTPError as exc:
            last_status = int(exc.code)
            raw_ct = exc.headers.get("Content-Type", "") if exc.headers else ""
            last_ctype = raw_ct.split(";")[0].strip().lower() or None
            last_error = f"HTTP {exc.code}"
            exc.close()
            if last_status >= 500 and attempt_idx < retries:
                continue
            return False, last_status, last_ctype, last_error
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            last_error = f"network error: {reason}"
            if attempt_idx < retries:
                continue
            return False, last_status, last_ctype, last_error

    return False, last_status, last_ctype, last_error or "unknown error"


def validate_images(
    doc: Node,
    report_path: Path,
    errors: list[Issue],
    *,
    workers: int = 12,
    timeout: float = 10.0,
    retries: int = 1,
    probe_fn: Callable[[str], tuple[bool, int | None, str | None, str | None]] | None = None,
) -> dict[str, Any]:
    """Validate all <img src> entries concurrently and record hard errors on failures."""
    raw_imgs = _collect_images(doc)

    # Deduplicate URLs while preserving first-seen order and tracking all card IDs.
    order: list[str] = []
    card_map: dict[str, list[str]] = {}
    for src, card_id in raw_imgs:
        if src not in card_map:
            order.append(src)
            card_map[src] = []
        if card_id and card_id not in card_map[src]:
            card_map[src].append(card_id)

    effective_probe = probe_fn or (
        lambda u: probe_image_url(u, timeout=timeout, retries=retries)
    )

    def _check_one(src: str) -> ImageCheckResult:
        t0 = time.monotonic()
        cids = card_map[src]
        if not src:
            return ImageCheckResult(
                url=src,
                ok=False,
                status=None,
                content_type=None,
                error="empty img src attribute",
                elapsed_ms=0,
                card_ids=cids,
            )
        if src.startswith("data:"):
            is_img = src.lower().startswith("data:image/")
            return ImageCheckResult(
                url=src[:64],
                ok=is_img,
                status=None,
                content_type="data:image" if is_img else "data:other",
                error=None if is_img else "non-image data URI",
                elapsed_ms=0,
                card_ids=cids,
            )

        parsed = urllib.parse.urlsplit(src)
        if parsed.scheme in {"http", "https"}:
            ok, status, ctype, err = effective_probe(src)
            elapsed = int((time.monotonic() - t0) * 1000)
            return ImageCheckResult(
                url=src,
                ok=ok,
                status=status,
                content_type=ctype,
                error=err,
                elapsed_ms=elapsed,
                card_ids=cids,
            )

        # Relative / local file path.
        local_path = (report_path.parent / urllib.parse.unquote(parsed.path)).resolve()
        exists = local_path.is_file()
        return ImageCheckResult(
            url=src,
            ok=exists,
            status=200 if exists else 404,
            content_type="local-file" if exists else None,
            error=None if exists else f"local image file not found: {src}",
            elapsed_ms=int((time.monotonic() - t0) * 1000),
            card_ids=cids,
        )

    results_by_url: dict[str, ImageCheckResult] = {}
    if order:
        max_workers = max(1, min(workers, len(order)))
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
            future_map = {pool.submit(_check_one, url): url for url in order}
            for fut in concurrent.futures.as_completed(future_map):
                url = future_map[fut]
                try:
                    results_by_url[url] = fut.result()
                except Exception as exc:  # pragma: no cover - defensive
                    results_by_url[url] = ImageCheckResult(
                        url=url,
                        ok=False,
                        status=None,
                        content_type=None,
                        error=f"unexpected error: {exc}",
                        elapsed_ms=0,
                        card_ids=card_map[url],
                    )

    ordered_results = [results_by_url[u] for u in order]
    passed = sum(1 for r in ordered_results if r.ok)
    failed_items = [r for r in ordered_results if not r.ok]

    for fail in failed_items:
        card_note = f" (card {', '.join(fail.card_ids)})" if fail.card_ids else ""
        errors.append(
            Issue(
                code="image_check_failed",
                check="images",
                message=f"Image failed{card_note}: {fail.url} -> {fail.error}",
                details=fail.to_dict(),
            )
        )

    return {
        "total_img_tags": len(raw_imgs),
        "unique_urls": len(order),
        "passed": passed,
        "failed": len(failed_items),
        "results": [r.to_dict() for r in ordered_results],
    }


def check_report(
    report_path: str | Path,
    *,
    watchlist_path: str | Path | None = None,
    check_images: bool = False,
    workers: int = 12,
    timeout: float = 10.0,
    retries: int = 1,
    image_probe_fn: Callable[[str], tuple[bool, int | None, str | None, str | None]] | None = None,
) -> dict[str, Any]:
    """Run all requested quality checks on a report HTML file and return a structured result dict."""
    path = Path(report_path)
    errors: list[Issue] = []
    warnings: list[Issue] = []

    if not path.is_file():
        errors.append(
            Issue(
                code="report_not_found",
                check="file",
                message=f"Report file not found: {path}",
            )
        )
        return {
            "file": str(path),
            "ok": False,
            "exit_code": 1,
            "summary": {"errors": len(errors), "warnings": len(warnings)},
            "metadata": None,
            "navigation": None,
            "anchors": None,
            "cards": None,
            "editorial": None,
            "watchlist": None,
            "image_check": None,
            "errors": [e.to_dict() for e in errors],
            "warnings": [w.to_dict() for w in warnings],
        }

    html_text = path.read_text(encoding="utf-8")
    doc = parse_html(html_text)

    metadata = check_metadata(doc, path.name, errors, warnings)
    navigation = check_navigation_and_theme(doc, warnings)
    anchors = check_anchors(doc, errors, warnings)
    cards = check_cards_and_sections(doc, metadata["title_date"], warnings)
    editorial = check_editorial(doc, warnings)

    watchlist_result: dict[str, Any] | None = None
    if watchlist_path is not None:
        effective_date = metadata["title_date"] or metadata["filename_date"]
        watchlist_result = check_watchlist(
            doc,
            Path(watchlist_path),
            errors,
            warnings,
            report_date=effective_date,
        )

    image_result: dict[str, Any] | None = None
    if check_images:
        image_result = validate_images(
            doc,
            path,
            errors,
            workers=workers,
            timeout=timeout,
            retries=retries,
            probe_fn=image_probe_fn,
        )

    ok = len(errors) == 0
    return {
        "file": str(path),
        "ok": ok,
        "exit_code": 0 if ok else 1,
        "summary": {
            "errors": len(errors),
            "warnings": len(warnings),
        },
        "metadata": metadata,
        "navigation": navigation,
        "anchors": anchors,
        "cards": cards,
        "editorial": editorial,
        "watchlist": watchlist_result,
        "image_check": image_result,
        "errors": [e.to_dict() for e in errors],
        "warnings": [w.to_dict() for w in warnings],
    }


def _section_status(check_name: str, errors: list[dict[str, Any]], warnings: list[dict[str, Any]]) -> str:
    if any(e["check"] == check_name for e in errors):
        return "FAIL"
    if any(w["check"] == check_name for w in warnings):
        return "WARN"
    return "PASS"


def format_human_report(result: dict[str, Any]) -> str:
    """Format a structured check result into a concise terminal report."""
    lines: list[str] = []
    sep = "=" * 72
    lines.append(sep)
    lines.append(f"MediaTopicExplorer Report Check: {result['file']}")
    lines.append(sep)

    errs = result["errors"]
    warns = result["warnings"]

    if result["metadata"] is None:
        for e in errs:
            lines.append(f"[FAIL] {e['message']}")
        return "\n".join(lines)

    # a) Metadata
    md = result["metadata"]
    md_st = _section_status("metadata", errs, warns)
    date_note = ""
    if md["title_date"] and md["filename_date"]:
        date_note = (
            f" (date {md['title_date']} matches filename)"
            if md["date_match"]
            else f" (MISMATCH: title={md['title_date']} vs file={md['filename_date']})"
        )
    elif md["title_date"]:
        date_note = f" (date {md['title_date']})"
    lines.append(f"[{md_st}] Metadata")
    lines.append(f"       Title: {md['title'] or 'MISSING'}{date_note}")
    lines.append(f"       Description: {md['description_length']} chars")

    # b) Navigation & Theme
    nav = result["navigation"]
    nav_st = _section_status("navigation", errs, warns)
    man_desc = (
        f"OK ({', '.join(nav['manifest_scripts'])})"
        if nav["has_manifest_script"]
        else "MISSING"
    )
    wb_desc = (
        f"OK ({', '.join(nav['workbench_scripts'])})"
        if nav["has_workbench_script"]
        else "MISSING"
    )
    css_desc = (
        f"OK ({', '.join(nav['workbench_css_links'])})"
        if nav["has_workbench_css"]
        else "MISSING"
    )
    lines.append(f"[{nav_st}] Navigation & Theme")
    lines.append(f"       Manifest JS  : {man_desc}")
    lines.append(f"       Workbench JS : {wb_desc}")
    lines.append(f"       Workbench CSS: {css_desc}")
    lines.append(f"       Dark CSS     : {'OK' if nav['has_dark_theme_css'] else 'MISSING'}")

    # c) Anchors
    anc = result["anchors"]
    anc_st = _section_status("anchors", errs, warns)
    lines.append(f"[{anc_st}] Anchors (#now / .watch / TOC)")
    lines.append(
        f"       Top-5 items: {anc['top5_count']} | "
        f"#now/.watch links: {anc['now_watch_links']} | "
        f"Total internal links: {anc['total_internal_links']} | "
        f"Broken: {len(anc['broken'])}"
    )

    # d) Cards & Sections
    cards = result["cards"]
    card_st = _section_status("cards", errs, warns)
    sec = cards["sections"]
    tags = cards["status_tags"]
    imgs = cards["images"]
    lines.append(f"[{card_st}] Cards & Sections")
    lines.append(
        f"       Total: {cards['total']} "
        f"(候選 {sec['candidates']} · 熱門 {sec['hot']} · 趨勢 {sec['trend']} · 週期 {sec['cycle']})"
    )
    lines.append(
        f"       Status tags: NEW {tags['new']} · ↑ {tags['up']} · 延續 {tags['cont']}"
        + (f" · 未標 {tags['untagged']}" if tags["untagged"] else "")
    )
    lines.append(
        f"       Media: {imgs['with_image']} with image · "
        f"{imgs['no_image_placeholder']} placeholder-only ({imgs['total_img_tags']} <img> tags)"
    )
    if cards["meta_claimed"]:
        if cards["meta_mismatches"]:
            lines.append(f"       Header .meta: {len(cards['meta_mismatches'])} MISMATCH(ES)")
        else:
            lines.append("       Header .meta: MATCH")

    # d2) Editorial guardrails
    ed = result.get("editorial")
    if ed is not None:
        ed_st = _section_status("editorial", errs, warns)
        lines.append(f"[{ed_st}] Editorial Guardrails")
        t = ed["tiers"]
        lines.append(
            f"       Tiers: 大題 {t['大題']} · 中題 {t['中題']} · 小題 {t['小題']} "
            f"(missing tier: {len(ed['missing_tier_ids'])}, missing rule: {len(ed['missing_rule_ids'])})"
        )
        lines.append(
            f"       Titles: {ed['naming_formula_count']}/{ed['total_cards']} with ｜/！ formula | "
            f"Hodgepodge (>=3 ＋ in headline): {len(ed['hodgepodge_cards'])}"
        )

    # e) Watchlist
    wl = result["watchlist"]
    if wl is None:
        lines.append("[SKIP] Watchlist (pass --watchlist FILE to check continuity)")
    elif "error" in wl:
        lines.append(f"[FAIL] Watchlist ({wl['file']}): {wl['error']}")
    else:
        wl_st = _section_status("watchlist", errs, warns)
        lines.append(f"[{wl_st}] Watchlist ({wl['file']})")
        deferred_part = (
            f", deferred skipped {wl['deferred_skipped']}"
            if wl.get("deferred_skipped")
            else ""
        )
        lines.append(
            f"       Active checked: {wl['active_checked']} "
            f"(matched {len(wl['matched'])}, missing {len(wl['missing'])}, "
            f"resolved skipped {wl['resolved_skipped']}{deferred_part})"
        )

    # f) Image validation
    ic = result["image_check"]
    if ic is None:
        lines.append(
            f"[SKIP] Image Check ({imgs['total_img_tags']} <img> tags; pass --check-images to validate)"
        )
    else:
        ic_st = _section_status("images", errs, warns)
        lines.append(f"[{ic_st}] Image Check")
        lines.append(
            f"       Unique URLs: {ic['unique_urls']} | "
            f"Passed: {ic['passed']} | Failed: {ic['failed']}"
        )

    # Diagnostics
    lines.append("-" * 72)
    if errs:
        lines.append(f"Errors ({len(errs)}):")
        for e in errs:
            lines.append(f"  [ERROR] [{e['code']}] {e['message']}")
    if warns:
        lines.append(f"Warnings ({len(warns)}):")
        for w in warns:
            lines.append(f"  [WARN]  [{w['code']}] {w['message']}")

    if result["ok"]:
        suffix = f" with {len(warns)} warning(s)" if warns else ""
        lines.append(f"Result: PASS{suffix} (0 error(s))")
    else:
        lines.append(f"Result: FAIL ({len(errs)} error(s), {len(warns)} warning(s))")
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Quality checker for MediaTopicExplorer HTML reports.",
    )
    parser.add_argument("report", help="Path to the HTML report file to check.")
    parser.add_argument(
        "--watchlist",
        default=None,
        help="Optional path to watchlist JSON file to check active topic continuity.",
    )
    parser.add_argument(
        "--check-images",
        action="store_true",
        help="Validate all <img src> URLs concurrently (HTTP 2xx + image/* content-type).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Output machine-readable JSON instead of human-readable text.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=12,
        help="Max concurrent threads for --check-images (default: 12).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="Per-request timeout in seconds for --check-images (default: 10).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    result = check_report(
        args.report,
        watchlist_path=args.watchlist,
        check_images=args.check_images,
        workers=args.workers,
        timeout=args.timeout,
    )
    if args.json_output:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(format_human_report(result))
    return int(result["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
