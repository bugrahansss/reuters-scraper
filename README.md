# reuters-scraper

[![PyPI](https://img.shields.io/pypi/v/reuters-scraper)](https://pypi.org/project/reuters-scraper/)
[![Python](https://img.shields.io/pypi/pyversions/reuters-scraper)](https://pypi.org/project/reuters-scraper/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A Python scraper for [Reuters](https://www.reuters.com) news metadata. Three jobs:

- **Section feeds:** the newest articles of any section (`world`, `business/energy`, `technology`, ...), paged 20 at a time.
- **Keyword search:** newest-first results, 100 per request, with date filters and a per-day mode to get past the 10,000-result cap.
- **Article metadata:** headline, summary, publish/update times, section and parent section, readable topics, keywords, dateline, word count and paragraph count.

Only metadata is returned. Article body text is never extracted. Output as Python dicts, JSON or CSV. One dependency (`requests`), no browser.

```bash
pip install reuters-scraper
```

## Why a plain request fails

Reuters is protected by DataDome:

| Request | Status | Body |
| --- | --- | --- |
| `requests`, any user agent | 401 | 774-byte "Please enable JS and disable any ad blocker" page |
| Sitemaps (`/sitemap.xml`, `/arc/outboundfeeds/...`) | 401 | same page |
| Through Scrape.do, no parameters | 200 | full page or JSON |

Requests go through the [Scrape.do](https://scrape.do/?utm_source=github&utm_medium=readme&utm_campaign=reuters-scraper) API with a plain request: no `render`, no `super`, 1 credit per request. `super=true` returned the identical page for 10 credits, so it is not used. You need a Scrape.do API token; the free plan includes 1,000 credits a month.

## Quick start

```python
from reuters_scraper import ReutersScraper

scraper = ReutersScraper(token="YOUR_SCRAPEDO_TOKEN")  # or set SCRAPEDO_TOKEN

world = scraper.get_section("world", limit=40)          # 2 requests
for row in world[:3]:
    print(row["display_time"], row["section"], row["headline"])

oil = scraper.search("oil prices", limit=300, start_date="2026-11-01", end_date="2026-11-30")  # 3 requests

meta = scraper.get_article(world[0]["url"])
print(meta["parent_section"], meta["topics"], meta["word_count"])
```

### Command line

```bash
export SCRAPEDO_TOKEN=your_token

reuters-scraper section world --limit 100 -f csv -o world.csv
reuters-scraper search "oil prices" --from 2026-11-01 --to 2026-11-30 --limit 500 -f csv -o oil.csv
reuters-scraper search "oil" --from 2026-11-01 --to 2026-11-07 --by-day -o oil-week.json
reuters-scraper article -i world.csv -f csv -o world-meta.csv
```

`article` reads the `url` column of a section or search CSV, so the commands chain.

### Output

Section or search row (from the fictional test page in [`tests/fixtures`](tests/fixtures/section_page.html)):

```json
{
  "id": "EXAMPLE0001",
  "headline": "Example headline number 1",
  "description": "An example summary for story 1.",
  "url": "https://www.reuters.com/world/example-headline-number-1-2026-01-02/",
  "section": "World",
  "section_path": "/world/",
  "published_time": "2026-01-02T08:00:00.000Z",
  "updated_time": "2026-01-02T09:00:00.000Z",
  "display_time": "2026-01-02T09:00:00.000Z",
  "word_count": 401,
  "read_minutes": 2,
  "access": "metered",
  "article_type": "Standard",
  "primary_topic": "Example Topic",
  "authors": "Jane Doe | John Example",
  "company_rics": "EXMP.O",
  "thumbnail_url": "https://example.com/img/1.jpg"
}
```

Article metadata adds `parent_section, topics, keywords, language, dateline, paragraph_count`.

## How it works

**Fusion global content.** Reuters runs on Arc XP. Every section and article page carries its data in an inline script as `Fusion.globalContent={...};`. The parser finds that marker and reads the object with `json.JSONDecoder.raw_decode`, so no HTML selectors are involved and a restyle does not break it.

**The content API.** The same article objects come from `/pf/api/v3/content/fetch/<source>?query=<json>`. `articles-by-section-alias-or-id-v1` pages a section 20 at a time (larger sizes are ignored); `articles-by-search-v2` returns up to 100 per request with a `total_size`. One function maps page and API objects to the same row.

**Ordering.** Section feeds are sorted by `display_time`, which moves when a story is updated, so `published_time` is not monotonic down the list. Both are returned.

**Topics.** Article tags mix readable topics ("Climate Change") with internal wire codes (`N2:POL`, `DEST:OIL`). Codes are dropped from `topics` and `primary_topic`.

## Limits

- **10,000 search results per query.** `offset + size` past 10,000 returns HTTP 400. The client stops there; use `--by-day` (or `search_by_day()`) to split a range.
- **Metadata only.** No article body. `paragraph_count` and `word_count` tell you the length.
- **Dates.** `--from`/`--to` take `YYYY-MM-DD`; the end date means midnight at the start of that day.
- **Errors.** Non-200 responses raise `ScrapeError` with the status code. Server errors and 429s are retried twice; client errors are not.

## Responsible use

Reuters' robots.txt disallows automated access for generic crawlers (including `/pf/api/`), and its terms of use prohibit automated collection of content without prior written consent from Reuters. Check the [terms](https://www.reuters.com/info-pages/terms-of-use/) and, for commercial or large-scale use, contact Reuters about licensing. This package returns headline-level metadata only and keeps request rates modest. This is not legal advice.

## Development

```bash
git clone https://github.com/bugrahansss/reuters-scraper
cd reuters-scraper
pip install -e . pytest
pytest
```

The tests run offline against fictional fixtures.

## License

MIT

---

Built and tested with [Scrape.do](https://scrape.do/?utm_source=github&utm_medium=readme&utm_campaign=reuters-scraper), December 2026.
