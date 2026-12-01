"""Offline tests. Fixtures use fictional data only."""

import json
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import pytest

from reuters_scraper import (
    ARTICLE_FIELDS,
    DETAIL_FIELDS,
    ReutersScraper,
    ScrapeError,
    extract_global_content,
    parse_api_response,
    parse_article_page,
    parse_section_page,
)
from reuters_scraper.client import section_path

FIX = Path(__file__).parent / "fixtures"


def read(name):
    return (FIX / name).read_text(encoding="utf-8")


def test_section_page_rows():
    rows = parse_section_page(read("section_page.html"))
    assert len(rows) == 2
    first = rows[0]
    assert list(first) == ARTICLE_FIELDS
    assert first["headline"] == "Example headline number 1"
    assert first["url"] == "https://www.reuters.com/world/example-headline-number-1-2026-01-02/"
    assert first["description"] == "An example summary for story 1."  # zero-width space removed
    assert first["section"] == "World" and first["section_path"] == "/world/"
    assert first["authors"] == "Jane Doe | John Example"
    assert first["primary_topic"] == "Example Topic"
    assert first["company_rics"] == "EXMP.O"
    assert rows[1]["primary_topic"] == ""  # internal code dropped
    assert rows[1]["company_rics"] == ""


def test_search_response_total():
    rows, total = parse_api_response(json.loads(read("search_response.json")))
    assert total == 3
    assert [r["id"] for r in rows] == ["EXAMPLE0003", "EXAMPLE0004", "EXAMPLE0005"]


def test_article_page_metadata():
    row = parse_article_page(read("article_page.html"))
    assert list(row) == DETAIL_FIELDS
    assert row["section"] == "Europe" and row["section_path"] == "/world/europe/"
    assert row["parent_section"] == "World"
    assert row["topics"] == "Climate Change | Energy"
    assert row["keywords"] == "EXAMPLE | STORY/ (UPDATE 1)"
    assert row["dateline"] == "EXAMPLE CITY, Jan 8 (Reuters)"
    assert row["paragraph_count"] == 3
    assert "Example paragraph" not in json.dumps(row)  # body text is never returned


def test_blocked_page_raises():
    with pytest.raises(ValueError):
        extract_global_content(read("blocked_page.html"))


def test_error_status_raises():
    with pytest.raises(ValueError):
        parse_api_response({"statusCode": 404, "message": "Not found"})


def test_section_path():
    assert section_path("world") == "/world/"
    assert section_path("/business/energy") == "/business/energy/"
    assert section_path("https://www.reuters.com/technology/") == "/technology/"


class FakeResponse:
    def __init__(self, status, text):
        self.status_code = status
        self.text = text


class FakeSession:
    """Answers content API calls from a function of the decoded query."""

    def __init__(self, handler):
        self.handler = handler
        self.queries = []

    def get(self, url, params=None, timeout=None):
        target = params["url"]
        query = json.loads(unquote(parse_qs(urlparse(target).query)["query"][0]))
        self.queries.append(query)
        status, body = self.handler(query)
        return FakeResponse(status, json.dumps(body) if not isinstance(body, str) else body)


def article(i):
    return {"id": f"EX{i}", "title": f"Example {i}", "canonical_url": f"/world/example-{i}/"}


def test_section_pagination_and_limit():
    def handler(q):
        start = q["offset"]
        arts = [article(i) for i in range(start, min(start + 20, 45))]
        return 200, {"statusCode": 200, "result": {"articles": arts}}

    session = FakeSession(handler)
    rows = ReutersScraper(token="x", session=session).get_section("world", limit=30)
    assert len(rows) == 30
    assert [q["offset"] for q in session.queries] == [0, 20]
    assert all(q["size"] == 20 and q["section_id"] == "/world/" for q in session.queries)


def test_section_stops_when_empty():
    def handler(q):
        arts = [article(i) for i in range(q["offset"], q["offset"] + 20)] if q["offset"] < 40 else []
        return 200, {"statusCode": 200, "result": {"articles": arts}}

    rows = ReutersScraper(token="x", session=FakeSession(handler)).get_section("world", limit=500)
    assert len(rows) == 40


def test_search_pages_dates_and_total():
    def handler(q):
        total = 250
        arts = [article(i) for i in range(q["offset"], min(q["offset"] + q["size"], total))]
        return 200, {"statusCode": 200, "result": {"articles": arts, "pagination": {"total_size": total}}}

    session = FakeSession(handler)
    rows = ReutersScraper(token="x", session=session).search("oil", 1000, "2026-01-01", "2026-01-31")
    assert len(rows) == 250
    assert [q["offset"] for q in session.queries] == [0, 100, 200]
    assert session.queries[0]["start_date"] == "2026-01-01T00:00:00Z"
    assert session.queries[0]["end_date"] == "2026-01-31T00:00:00Z"


def test_search_respects_offset_cap():
    def handler(q):
        assert q["offset"] + q["size"] <= 10000
        return 200, {"statusCode": 200, "result": {"articles": [article(q["offset"] + i) for i in range(q["size"])],
                                                   "pagination": {"total_size": 75000}}}

    session = FakeSession(handler)
    rows = ReutersScraper(token="x", session=session).search("oil", 20000)
    assert len(rows) == 10000


def test_non_200_raises_without_retry_on_401():
    session = FakeSession(lambda q: (401, "Please enable JS"))
    scraper = ReutersScraper(token="x", session=session, retries=2)
    with pytest.raises(ScrapeError) as err:
        scraper.search("oil", 10)
    assert err.value.status_code == 401
    assert len(session.queries) == 1


def test_token_required(monkeypatch):
    monkeypatch.delenv("SCRAPEDO_TOKEN", raising=False)
    with pytest.raises(ValueError):
        ReutersScraper()
