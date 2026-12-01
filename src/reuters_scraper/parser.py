"""Parse Reuters pages and Arc XP content API responses.

Reuters runs on Arc XP (Fusion). Every section and article page carries its data
as a JSON object in an inline script: ``Fusion.globalContent={...};``. The same
article objects come back from the content API at
``/pf/api/v3/content/fetch/<source>?query=<json>``, so one function maps both.

Only metadata is returned (headline, summary, dates, section, topics, URL,
length). Article body text is not extracted.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

REUTERS = "https://www.reuters.com"
MARKER = "Fusion.globalContent="
# Internal wire codes such as "N2:POL" or "DEST:OIL" are not readable topics
CODE = re.compile(r"^[A-Z0-9-]+:[A-Z0-9-]")

ARTICLE_FIELDS = [
    "id",
    "headline",
    "description",
    "url",
    "section",
    "section_path",
    "published_time",
    "updated_time",
    "display_time",
    "word_count",
    "read_minutes",
    "access",
    "article_type",
    "primary_topic",
    "authors",
    "company_rics",
    "thumbnail_url",
]

DETAIL_FIELDS = ARTICLE_FIELDS + [
    "parent_section",
    "topics",
    "keywords",
    "language",
    "dateline",
    "paragraph_count",
]


def absolute(path: Optional[str]) -> str:
    """Turn a site path into a full reuters.com URL; leave full URLs alone."""
    if not path:
        return ""
    if path.startswith("http"):
        return path
    return REUTERS + (path if path.startswith("/") else "/" + path)


def extract_global_content(html: str) -> Dict[str, Any]:
    """Return the ``Fusion.globalContent`` object embedded in a Reuters page.

    Raises ``ValueError`` when the page has no such object (an error or challenge page).
    """
    start = html.find(MARKER)
    if start < 0:
        raise ValueError("No Fusion.globalContent in this page; it is probably a block or error page")
    obj, _ = json.JSONDecoder().raw_decode(html, start + len(MARKER))
    if not isinstance(obj, dict):
        raise ValueError("Fusion.globalContent is not an object")
    return obj


def _result(obj: Dict[str, Any]) -> Dict[str, Any]:
    status = obj.get("statusCode")
    if status not in (None, 200):
        raise ValueError(f"Reuters returned statusCode {status}: {obj.get('message', '')}")
    result = obj.get("result")
    return result if isinstance(result, dict) else {}


def _names(items: Any, key: str = "name") -> str:
    if not isinstance(items, list):
        return ""
    return " | ".join(str(i.get(key)).strip() for i in items if isinstance(i, dict) and i.get(key))


def _topic(tag: Any) -> str:
    """Readable topic name of a tag, or '' for internal codes."""
    if not isinstance(tag, dict):
        return ""
    name = (tag.get("description") or tag.get("short_bio") or "").strip()
    return "" if not name or CODE.match(name) else name


def _topics(tags: Any) -> str:
    seen: List[str] = []
    for tag in tags if isinstance(tags, list) else []:
        name = _topic(tag)
        if name and name not in seen:
            seen.append(name)
    return " | ".join(seen)


def parse_article_summary(article: Dict[str, Any]) -> Dict[str, Any]:
    """Flatten one Arc article object (from a list or a page) into a row."""
    kicker = article.get("kicker") or {}
    primary = article.get("primary_tag") or {}
    thumb = article.get("thumbnail") or {}
    headline = article.get("title") or article.get("basic_headline") or article.get("web") or ""
    return {
        "id": article.get("id", ""),
        "headline": headline.strip(),
        "description": (article.get("description") or "").replace("​", "").strip(),
        "url": absolute(article.get("canonical_url")),
        "section": kicker.get("name", ""),
        "section_path": kicker.get("path", ""),
        "published_time": article.get("published_time", ""),
        "updated_time": article.get("updated_time", ""),
        "display_time": article.get("display_time", ""),
        "word_count": article.get("word_count"),
        "read_minutes": article.get("read_minutes"),
        "access": article.get("content_code", ""),
        "article_type": article.get("article_type", ""),
        "primary_topic": _topic(primary),
        "authors": _names(article.get("authors")),
        "company_rics": article.get("company_rics") or "",
        "thumbnail_url": thumb.get("url", "") if isinstance(thumb, dict) else "",
    }


def parse_api_response(obj: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Optional[int]]:
    """Rows and the reported total (search only) from a content API response."""
    result = _result(obj)
    articles = result.get("articles") or []
    total = (result.get("pagination") or {}).get("total_size")
    return [parse_article_summary(a) for a in articles if isinstance(a, dict)], total


def parse_section_page(html: str) -> List[Dict[str, Any]]:
    """Article rows from a section page such as https://www.reuters.com/world/."""
    rows, _ = parse_api_response(extract_global_content(html))
    return rows


def parse_article_page(html: str) -> Dict[str, Any]:
    """Metadata for one article page. Body text is counted, not returned."""
    result = _result(extract_global_content(html))
    if not result.get("id"):
        raise ValueError("This page is not an article")
    row = parse_article_summary(result)
    taxonomy = result.get("taxonomy") or {}
    section = taxonomy.get("section") or {}
    parent = section.get("parent") or {}
    if not row["section"]:
        row["section"] = section.get("name", "")
        row["section_path"] = section.get("id", "")
    dateline = result.get("dateline")
    if isinstance(dateline, list):
        dateline = dateline[0] if dateline else ""
    elements = result.get("content_elements") or []
    row.update(
        {
            "parent_section": parent.get("name", ""),
            "topics": _topics(taxonomy.get("tags")),
            "keywords": " | ".join(taxonomy.get("keywords") or []),
            "language": result.get("language", ""),
            "dateline": dateline or "",
            "paragraph_count": sum(1 for e in elements if isinstance(e, dict) and e.get("type") == "paragraph"),
        }
    )
    return row
