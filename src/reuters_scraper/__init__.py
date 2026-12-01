"""Scrape Reuters section feeds, keyword search results and article metadata with Python."""

from .client import ReutersScraper, ScrapeError
from .parser import (
    ARTICLE_FIELDS,
    DETAIL_FIELDS,
    extract_global_content,
    parse_api_response,
    parse_article_page,
    parse_article_summary,
    parse_section_page,
)

__version__ = "0.1.0"

__all__ = [
    "ReutersScraper",
    "ScrapeError",
    "ARTICLE_FIELDS",
    "DETAIL_FIELDS",
    "extract_global_content",
    "parse_api_response",
    "parse_article_page",
    "parse_article_summary",
    "parse_section_page",
]
