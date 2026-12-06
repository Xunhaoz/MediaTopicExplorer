"""HTML 解析統一用 selectolax 的 lexbor 後端（CSS selector），另提供 og_image 與 strip_html。"""
import re

from selectolax.lexbor import LexborHTMLParser

_IMAGE_META_SELECTORS = (
    'meta[property="og:image"]',
    'meta[name="twitter:image"]',
    'meta[property="og:image:secure_url"]',
    'meta[name="twitter:image:src"]',
)


def parse_html(page: str) -> LexborHTMLParser:
    return LexborHTMLParser(page)


def og_image(tree: LexborHTMLParser | str) -> str | None:
    """從 HTML 解析樹或字串擷取 og:image 或 twitter:image。"""
    if isinstance(tree, str):
        tree = parse_html(tree)
    for selector in _IMAGE_META_SELECTORS:
        node = tree.css_first(selector)
        if node is not None:
            content = (node.attributes.get("content") or "").strip()
            if content:
                return content
    return None


def strip_html(raw: str | None, *, single_line: bool = False) -> str:
    """用 selectolax 將 HTML 片段乾淨轉為純文字（清除 script/style、還原實體、保留行內空白）。"""
    if not raw:
        return ""
    tree = parse_html(raw)
    tree.strip_tags(["script", "style", "noscript"])
    for node in tree.css("br"):
        node.replace_with("\n")
    for node in tree.css("p, div, li, tr, h1, h2, h3, h4, h5, h6"):
        node.insert_after("\n")
    text = tree.text(deep=True, separator="", strip=False)
    lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in text.splitlines()]
    cleaned = "\n".join(line for line in lines if line)
    if single_line:
        return re.sub(r"\s+", " ", cleaned).strip()
    return cleaned
