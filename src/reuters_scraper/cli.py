"""Command line entry point.

    reuters-scraper section world --limit 100 -f csv -o world.csv
    reuters-scraper search "oil prices" --limit 300 --from 2026-11-01 --to 2026-11-30
    reuters-scraper article URL [URL ...]
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from typing import List, Optional

from . import __version__
from .client import TOKEN_ENV, ReutersScraper, ScrapeError
from .parser import ARTICLE_FIELDS, DETAIL_FIELDS


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reuters-scraper",
        description="Scrape Reuters section feeds, keyword search and article metadata into JSON or CSV.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    sec = sub.add_parser("section", help="Newest articles of a section (world, business/energy, ...)")
    sec.add_argument("section", nargs="?", default="world", help="Section path or URL (default: world)")
    sec.add_argument("--limit", type=int, default=100)

    srch = sub.add_parser("search", help="Keyword search, newest first")
    srch.add_argument("keyword")
    srch.add_argument("--limit", type=int, default=100)
    srch.add_argument("--from", dest="start_date", help="Start date, YYYY-MM-DD")
    srch.add_argument("--to", dest="end_date", help="End date, YYYY-MM-DD")
    srch.add_argument("--by-day", action="store_true", help="One query per day (needs --from and --to)")

    art = sub.add_parser("article", help="Metadata for article URLs")
    art.add_argument("urls", nargs="*")
    art.add_argument("-i", "--input", help="Text file with one URL per line, or a CSV with a 'url' column")

    for p in (sec, srch, art):
        p.add_argument("-t", "--token", help=f"Scrape.do API token (default: ${TOKEN_ENV})")
        p.add_argument("-f", "--format", choices=("json", "csv"), default="json")
        p.add_argument("-o", "--output", help="Write to this file instead of stdout")
    return parser


def _read_urls(args: argparse.Namespace) -> List[str]:
    urls = list(args.urls)
    if args.input:
        with open(args.input, encoding="utf-8", newline="") as handle:
            if args.input.endswith(".csv"):
                urls.extend(row["url"] for row in csv.DictReader(handle) if row.get("url"))
            else:
                urls.extend(line.strip() for line in handle if line.strip() and not line.startswith("#"))
    return urls


def _write(rows: List[dict], fields: List[str], fmt: str, stream) -> None:
    if fmt == "csv":
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    else:
        json.dump(rows, stream, indent=2, ensure_ascii=False)
        stream.write("\n")


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        scraper = ReutersScraper(token=args.token)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2

    failures = 0
    fields = ARTICLE_FIELDS
    try:
        if args.command == "section":
            rows = scraper.get_section(args.section, args.limit)
        elif args.command == "search":
            if args.by_day:
                if not (args.start_date and args.end_date):
                    print("--by-day needs --from and --to", file=sys.stderr)
                    return 2
                rows = scraper.search_by_day(args.keyword, args.start_date, args.end_date)[: args.limit]
            else:
                rows = scraper.search(args.keyword, args.limit, args.start_date, args.end_date)
        else:
            fields = DETAIL_FIELDS
            rows = []
            for url in _read_urls(args):
                try:
                    rows.append(scraper.get_article(url))
                except (ScrapeError, ValueError) as exc:
                    failures += 1
                    print(f"fail  {url}: {exc}", file=sys.stderr)
    except (ScrapeError, ValueError) as exc:
        print(f"fail: {exc}", file=sys.stderr)
        return 1

    print(f"{len(rows)} articles", file=sys.stderr)
    if args.output:
        with open(args.output, "w", encoding="utf-8", newline="") as handle:
            _write(rows, fields, args.format, handle)
    else:
        _write(rows, fields, args.format, sys.stdout)
    return 1 if failures and not rows else 0


if __name__ == "__main__":
    sys.exit(main())
