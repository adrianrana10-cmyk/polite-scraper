"""
polite-scraper — Stage 5: one bad page must not kill the run.

Builds on Stage 4. Each page (catalogue or detail) is fetched inside its
own try/except so one broken page is logged and skipped, not fatal to the
whole run. Timeouts and 5xx get exactly one retry; 404/403 never retry
(asking again won't fix a page that doesn't exist, and re-asking after a
403 is how a polite robot becomes a pest).

Every run ends by writing output/run-report.json with honest numbers:
start time, duration, pages fetched, cache hits, valid/invalid records,
failed pages.

Set FORCE_FAILURE_TEST = True to inject one fake book URL on purpose and
prove failures are survived without touching the real site more than
normal. Turn it back off before your real Stage 6 run.
"""

import json
import os
import re
import time
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urljoin

import requests
from requests.exceptions import RequestException, Timeout
from bs4 import BeautifulSoup
from pydantic import BaseModel, HttpUrl, ValidationError

START_URL = "https://books.toscrape.com/catalogue/page-1.html"
CACHE_DIR = "cache"
OUTPUT_DIR = "output"

USER_AGENT = "FlyRankInternship-A9/1.0 (+https://github.com/adrianrana10-cmyk/polite-scraper)"
TIMEOUT_SECONDS = 8
DELAY_SECONDS = 0.5
RETRY_WAIT_SECONDS = 2
MAX_PAGES = 3

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}

# Stage 5 checkpoint: flip to True for one run to inject a fake URL, prove
# the run still finishes with 60 good records and failed_pages: 1. Flip
# back to False for the real Stage 6 run.
FORCE_FAILURE_TEST = True
FAKE_URL = "https://books.toscrape.com/catalogue/this-book-does-not-exist_0000/index.html"


# ---------- Schema ----------

class BookRecord(BaseModel):
    title: str
    product_url: HttpUrl
    price_text: str
    price_gbp: float
    availability_text: str
    rating_text: Optional[str] = None
    description: Optional[str] = None
    source_page: HttpUrl
    fetched_at: str


class RetryableError(Exception):
    """Timeout or 5xx - worth trying again once."""


class NonRetryableError(Exception):
    """404, 403, etc - asking again will not help."""


# ---------- Fetch / cache with retry ----------

def slugify(url: str) -> str:
    slug = url.rstrip("/").split("/")[-2] if url.endswith("index.html") else url.rstrip("/").split("/")[-1]
    slug = re.sub(r"[^a-zA-Z0-9_-]", "-", slug)
    return f"detail-{slug}.html"


def cache_path_for(name: str) -> str:
    return os.path.join(CACHE_DIR, name)


def _do_fetch(url: str, cache_file: str):
    """One raw attempt. Raises RetryableError or NonRetryableError on failure."""
    os.makedirs(CACHE_DIR, exist_ok=True)

    if os.path.exists(cache_file):
        with open(cache_file, "r", encoding="utf-8") as f:
            html = f.read()
        return html, True

    headers = {"User-Agent": USER_AGENT}
    try:
        response = requests.get(url, headers=headers, timeout=TIMEOUT_SECONDS)
    except Timeout as exc:
        raise RetryableError(f"timeout: {exc}") from exc
    except RequestException as exc:
        raise RetryableError(f"connection error: {exc}") from exc

    response.encoding = "utf-8"

    if response.status_code == 200:
        html = response.text
        with open(cache_file, "w", encoding="utf-8") as f:
            f.write(html)
        return html, False

    if response.status_code in RETRYABLE_STATUS_CODES:
        raise RetryableError(f"status={response.status_code}")

    raise NonRetryableError(f"status={response.status_code}")


def fetch_page(url: str, cache_file: str):
    """
    Fetch with one retry on RetryableError only.
    Returns (html, was_cached, error) - error is None on success, else a
    short string describing why the page ultimately failed.
    """
    try:
        html, was_cached = _do_fetch(url, cache_file)
        return html, was_cached, None
    except NonRetryableError as exc:
        return None, False, str(exc)
    except RetryableError as first_exc:
        time.sleep(RETRY_WAIT_SECONDS)
        try:
            html, was_cached = _do_fetch(url, cache_file)
            return html, was_cached, None
        except (RetryableError, NonRetryableError) as second_exc:
            return None, False, f"{first_exc} (retried, then: {second_exc})"


def extract_book_links(html: str, page_url: str):
    soup = BeautifulSoup(html, "html.parser")
    links = []
    for article in soup.select("article.product_pod"):
        anchor = article.select_one("h3 a")
        if anchor and anchor.get("href"):
            links.append(urljoin(page_url, anchor["href"]))
    return links


def find_next_page_url(html: str, current_page_url: str):
    soup = BeautifulSoup(html, "html.parser")
    next_link = soup.select_one("li.next a")
    if next_link and next_link.get("href"):
        return urljoin(current_page_url, next_link["href"])
    return None


def discover_catalogue_pages(report: dict):
    all_links = []
    current_url = START_URL
    page_number = 1

    while current_url and page_number <= MAX_PAGES:
        cache_file = cache_path_for(f"catalogue-page-{page_number}.html")
        html, was_cached, error = fetch_page(current_url, cache_file)

        report["pages_fetched"] += 1
        if was_cached:
            report["cache_hits"] += 1
        if error:
            report["failed_pages"] += 1
            report["failures"].append({"url": current_url, "reason": error})
            break  # can't discover further pages if the catalogue page itself failed

        if not was_cached:
            time.sleep(DELAY_SECONDS)

        for link in extract_book_links(html, current_url):
            all_links.append((link, current_url))

        current_url = find_next_page_url(html, current_url)
        page_number += 1

    seen = {}
    for book_url, source_page in all_links:
        if book_url not in seen:
            seen[book_url] = source_page

    catalogue_pages = min(page_number - 1, MAX_PAGES)
    print(f"catalogue_pages={catalogue_pages}  discovered={len(all_links)}  unique_urls={len(seen)}")
    return seen


def extract_book_record_raw(html: str, product_url: str, source_page: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    main = soup.select_one("div.product_main")

    title = main.select_one("h1").get_text(strip=True)
    price_text = main.select_one("p.price_color").get_text(strip=True)
    availability_text = " ".join(main.select_one("p.availability").get_text().split())

    rating_tag = main.select_one("p.star-rating")
    rating_classes = [c for c in rating_tag["class"] if c != "star-rating"]
    rating_text = rating_classes[0] if rating_classes else None

    description = None
    desc_header = soup.select_one("div#product_description")
    if desc_header:
        desc_p = desc_header.find_next_sibling("p")
        if desc_p:
            description = desc_p.get_text(strip=True)

    return {
        "title": title,
        "product_url": product_url,
        "price_text": price_text,
        "availability_text": availability_text,
        "rating_text": rating_text,
        "description": description,
        "source_page": source_page,
        "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def parse_price_gbp(price_text: str) -> float:
    match = re.search(r"[\d.]+", price_text)
    if not match:
        raise ValueError(f"no numeric price found in {price_text!r}")
    return float(match.group())


def validate_records(raw_records: list[dict]):
    valid_by_url: dict[str, dict] = {}
    errors = []

    for raw in raw_records:
        record_input = dict(raw)
        try:
            record_input["price_gbp"] = parse_price_gbp(raw["price_text"])
            validated = BookRecord(**record_input)
        except (ValidationError, ValueError) as exc:
            errors.append({"product_url": raw.get("product_url"), "reason": str(exc)})
            continue

        url_key = str(validated.product_url)
        valid_by_url[url_key] = json.loads(validated.model_dump_json())

    valid_records = sorted(valid_by_url.values(), key=lambda r: r["product_url"])
    return valid_records, errors


def write_output(valid_records: list[dict], errors: list[dict], report: dict):
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    with open(os.path.join(OUTPUT_DIR, "books.json"), "w", encoding="utf-8") as f:
        json.dump(valid_records, f, indent=2, ensure_ascii=False)

    with open(os.path.join(OUTPUT_DIR, "errors.json"), "w", encoding="utf-8") as f:
        json.dump(errors, f, indent=2, ensure_ascii=False)

    with open(os.path.join(OUTPUT_DIR, "run-report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    print(f"books.json: {len(valid_records)} valid records")
    print(f"errors.json: {len(errors)} rejected records")
    print(f"run-report.json: failed_pages={report['failed_pages']}")


def run():
    start_time = datetime.now(timezone.utc)
    report = {
        "start_time": start_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "duration_seconds": None,
        "pages_fetched": 0,
        "cache_hits": 0,
        "valid_records": 0,
        "invalid_records": 0,
        "failed_pages": 0,
        "failures": [],
    }

    book_urls = discover_catalogue_pages(report)

    if FORCE_FAILURE_TEST:
        book_urls[FAKE_URL] = START_URL
        print(f"FORCE_FAILURE_TEST is on - injected {FAKE_URL}")

    raw_records = []

    for book_url, source_page in book_urls.items():
        cache_file = cache_path_for(slugify(book_url))
        html, was_cached, error = fetch_page(book_url, cache_file)

        report["pages_fetched"] += 1
        if was_cached:
            report["cache_hits"] += 1

        if error:
            report["failed_pages"] += 1
            report["failures"].append({"url": book_url, "reason": error})
            continue  # one bad detail page must not stop the rest

        if not was_cached:
            time.sleep(DELAY_SECONDS)

        raw_records.append(extract_book_record_raw(html, book_url, source_page))

    print(f"detail_pages_attempted={len(book_urls)}  detail_pages_ok={len(raw_records)}")

    valid_records, errors = validate_records(raw_records)
    report["valid_records"] = len(valid_records)
    report["invalid_records"] = len(errors)

    end_time = datetime.now(timezone.utc)
    report["duration_seconds"] = round((end_time - start_time).total_seconds(), 2)

    write_output(valid_records, errors, report)


if __name__ == "__main__":
    run()