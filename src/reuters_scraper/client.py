"""Fetch Reuters pages and content API responses through the Scrape.do API.

Reuters is protected by DataDome. A plain ``requests`` call gets HTTP 401 and a
small "Please enable JS and disable any ad blocker" page, on the home page,
section pages and even the sitemaps.

Through Scrape.do a plain request (no extra parameters, 1 credit) returns the full
page and the JSON API. ``super=true`` returned the identical page for 10 credits,
so it is not used.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import time
from typing import Iterator, List, Optional
from urllib.parse import quote

import requests

from .parser import REUTERS, parse_api_response, parse_article_page, parse_section_page

API_URL = "https://api.scrape.do/"
TOKEN_ENV = "SCRAPEDO_TOKEN"
SECTION_SOURCE = "articles-by-section-alias-or-id-v1"
SEARCH_SOURCE = "articles-by-search-v2"
SECTION_PAGE_SIZE = 20   # the section source ignores larger sizes
SEARCH_PAGE_SIZE = 100   # the search source accepts up to 100
SEARCH_MAX_OFFSET = 10000  # offset + size beyond this returns HTTP 400


class ScrapeError(RuntimeError):
    """Raised when a page cannot be fetched."""

    def __init__(self, message: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code


def api_url(source: str, query: dict) -> str:
    """Build a Reuters content API URL for ``source`` and a query object."""
    return f"{REUTERS}/pf/api/v3/content/fetch/{source}?query=" + quote(
        json.dumps(query, separators=(",", ":"))
    )


def section_path(section: str) -> str:
    """Accept 'world', '/world/asia-pacific' or a full URL; return '/world/asia-pacific/'."""
    if section.startswith("http"):
        section = section.split("reuters.com", 1)[-1]
    section = "/" + section.strip("/") + "/"
    return section


class ReutersScraper:
    """Fetch and parse Reuters section feeds, keyword search and article pages.

    >>> scraper = ReutersScraper(token="YOUR_SCRAPEDO_TOKEN")
    >>> rows = scraper.get_section("world", limit=40)
    """

    def __init__(
        self,
        token: Optional[str] = None,
        timeout: float = 120.0,
        retries: int = 2,
        session: Optional[requests.Session] = None,
    ):
        self.token = token or os.environ.get(TOKEN_ENV, "")
        if not self.token:
            raise ValueError(f"A Scrape.do API token is required. Pass token=... or set {TOKEN_ENV}.")
        self.timeout = timeout
        self.retries = max(0, retries)
        self.session = session or requests.Session()

    def fetch(self, url: str) -> str:
        """Return the raw body of ``url``. Anything but a 200 is an error."""
        params = {"token": self.token, "url": url}
        last_error: Optional[ScrapeError] = None
        for attempt in range(self.retries + 1):
            try:
                response = self.session.get(API_URL, params=params, timeout=self.timeout)
            except requests.RequestException as exc:
                last_error = ScrapeError(f"Request failed: {exc}")
            else:
                if response.status_code == 200 and response.text:
                    return response.text
                last_error = ScrapeError(
                    f"Request failed with status {response.status_code}",
                    status_code=response.status_code,
                )
                if 400 <= response.status_code < 500 and response.status_code != 429:
                    break
            if attempt < self.retries:
                time.sleep(2 * (attempt + 1))
        assert last_error is not None
        raise last_error

    def fetch_api(self, source: str, query: dict):
        """Call one content API source and return ``(rows, total)``."""
        body = self.fetch(api_url(source, query))
        try:
            obj = json.loads(body)
        except ValueError as exc:
            raise ScrapeError("The content API did not return JSON") from exc
        return parse_api_response(obj)

    # Sections -----------------------------------------------------------------

    def iter_section(self, section: str = "world", limit: int = 100) -> Iterator[dict]:
        """Newest-first articles of a section, 20 per request, until ``limit``."""
        path = section_path(section)
        seen = set()
        offset = 0
        while len(seen) < limit:
            rows, _ = self.fetch_api(
                SECTION_SOURCE,
                {"offset": offset, "size": SECTION_PAGE_SIZE, "section_id": path, "website": "reuters"},
            )
            if not rows:
                return
            for row in rows:
                if row["id"] in seen:
                    continue
                seen.add(row["id"])
                yield row
                if len(seen) >= limit:
                    return
            offset += SECTION_PAGE_SIZE

    def get_section(self, section: str = "world", limit: int = 100) -> List[dict]:
        return list(self.iter_section(section, limit))

    def get_section_page(self, url: str) -> List[dict]:
        """The 20 articles embedded in a section page's HTML (one request)."""
        return parse_section_page(self.fetch(url))

    # Search -------------------------------------------------------------------

    def iter_search(
        self,
        keyword: str,
        limit: int = 100,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> Iterator[dict]:
        """Newest-first search results, 100 per request.

        Reuters stops at 10,000 results per query. For more, use ``search_by_day``.
        Dates are ISO strings such as ``2026-11-01``.
        """
        query = {"keyword": keyword, "orderby": "display_date:desc", "website": "reuters"}
        if start_date:
            query["start_date"] = _iso(start_date)
        if end_date:
            query["end_date"] = _iso(end_date)
        count = 0
        offset = 0
        while count < limit and offset < SEARCH_MAX_OFFSET:
            size = min(SEARCH_PAGE_SIZE, limit - count, SEARCH_MAX_OFFSET - offset)
            rows, total = self.fetch_api(SEARCH_SOURCE, dict(query, offset=offset, size=size))
            for row in rows:
                yield row
                count += 1
            offset += len(rows)
            if len(rows) < size or (total is not None and offset >= total):
                return

    def search(self, keyword: str, limit: int = 100, start_date=None, end_date=None) -> List[dict]:
        return list(self.iter_search(keyword, limit, start_date, end_date))

    def search_by_day(self, keyword: str, start_date: str, end_date: str, per_day: int = 1000) -> List[dict]:
        """Split a long date range into one query per day to get past the 10,000 cap."""
        day = dt.date.fromisoformat(start_date)
        last = dt.date.fromisoformat(end_date)
        rows, seen = [], set()
        while day <= last:
            nxt = day + dt.timedelta(days=1)
            for row in self.iter_search(keyword, per_day, day.isoformat(), nxt.isoformat()):
                if row["id"] not in seen:
                    seen.add(row["id"])
                    rows.append(row)
            day = nxt
        return rows

    # Articles -----------------------------------------------------------------

    def get_article(self, url: str) -> dict:
        """Metadata for one article URL (headline, dates, section, topics, length)."""
        return parse_article_page(self.fetch(url))


def _iso(value: str) -> str:
    return value if "T" in value else value + "T00:00:00Z"
