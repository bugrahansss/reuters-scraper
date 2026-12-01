"""Pull a Reuters section feed, then article metadata for the first N stories.

Usage:
    export SCRAPEDO_TOKEN=your_token
    python section_to_metadata.py world 10
"""

import csv
import sys

from reuters_scraper import ARTICLE_FIELDS, DETAIL_FIELDS, ReutersScraper, ScrapeError


def write(path, fields, rows):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main(section: str = "world", n: int = 10) -> None:
    scraper = ReutersScraper()  # reads SCRAPEDO_TOKEN
    feed = scraper.get_section(section, limit=max(n, 20))
    write("reuters-section.csv", ARTICLE_FIELDS, feed)
    print(f"Saved {len(feed)} articles to reuters-section.csv")

    details = []
    for row in feed[:n]:
        try:
            details.append(scraper.get_article(row["url"]))
        except (ScrapeError, ValueError) as exc:
            print(f"skip {row['url']}: {exc}")
    write("reuters-metadata.csv", DETAIL_FIELDS, details)
    print(f"Saved metadata for {len(details)} articles to reuters-metadata.csv")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "world", int(sys.argv[2]) if len(sys.argv) > 2 else 10)
