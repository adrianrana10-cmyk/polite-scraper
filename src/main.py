"""
polite-scraper — Stage 4: clean it, check it, store it.

Builds on Stage 3: takes the 60 raw records, turns price_text into a
validated price_gbp float, validates every record against a Pydantic
schema, and writes:
  - output/books.json   -> valid records (deduped by product_url, sorted)
  - output/errors.json  -> rejected records with the validation reason

Re-running must produce the same 60 records in books.json, not 120 -
that's idempotency, achieved here by always overwriting the output file
from scratch rather than appending to it.
"""

import json
import os
import re
import time
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from pydantic import BaseModel, HttpUrl, ValidationError

START_URL = "https://books.toscrape.com/catalogue/page-1.html"
CACHE_DIR = "cache"
OUTPUT_DIR = "output"

USER_AGENT = "FlyRankInternship-A9/1.0 (+https://github.com/adrianrana10-cmyk/polite-scraper)"
TIMEOUT_SECONDS = 8
DELAY_SECONDS = 0.5
MAX_PAGES = 3


# ---------- Schema ----------

class BookRecord(BaseModel):
    title: str
    product_url: HttpUrl          # canonical identity - must be a real absolute URL
    price_text: str                # raw, kept for provenance
    price_gbp: float               # cleaned, must parse to a number
    availability_text: str
    rating_text: Optional[str] = None
    description: Optional[str] = None
    source_page: HttpUrl
    fetched_at: str


# ---------- Fetch / cache (same as Stage 3) ----------

def slugify(url: str) -> str:
    slug = url.rstrip("/").split("/")[-2] if url.endswith("index.html") else url.rstrip("/").split("/")[-1]
    slug = re.sub(r"[^a-zA-Z0-9_-]", "-", slug)
    return f"detail-{slug}.html"


def cache_path_for(name: str) -> str:
    return os.path.join(CACHE_DIR, name)


def fetch_page(url: str, cache_file: str):
    os.makedirs(CACHE_DIR, exist_ok=True)

    if os.path.exists(cache_file):
        with open(cache_file, "r", encoding="utf-8") as f:
            html = f.read()
        return html, True

    headers = {"User-Agent": USER_AGENT}
    response = requests.get(url, headers=headers, timeout=TIMEOUT_SECONDS)
    response.encoding = "utf-8"

    if response.status_code != 200:
        raise RuntimeError(f"Fetch failed: status={response.status_code} url={url}")

    html = response.text
    with open(cache_file, "w", encoding="utf-8") as f:
        f.write(html)

    return html, False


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


def discover_catalogue_pages():
    all_links = []
    current_url = START_URL
    page_number = 1

    while current_url and page_number <= MAX_PAGES:
        cache_file = cache_path_for(f"catalogue-page-{page_number}.html")
        html, was_cached = fetch_page(current_url, cache_file)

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


# ---------- Extraction (same as Stage 3) ----------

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


# ---------- Stage 4: clean + validate ----------

def parse_price_gbp(price_text: str) -> float:
    """Turn '£51.77' into 51.77. Raises ValueError if no number is found."""
    match = re.search(r"[\d.]+", price_text)
    if not match:
        raise ValueError(f"no numeric price found in {price_text!r}")
    return float(match.group())


def validate_records(raw_records: list[dict]):
    """
    Validate every raw record against BookRecord.
    Returns (valid_records: list[dict], errors: list[dict]).
    Deduplicates by product_url - each canonical URL counts once.
    """
    valid_by_url: dict[str, dict] = {}
    errors = []

    for raw in raw_records:
        record_input = dict(raw)  # copy so we don't mutate the original
        try:
            record_input["price_gbp"] = parse_price_gbp(raw["price_text"])
            validated = BookRecord(**record_input)
        except (ValidationError, ValueError) as exc:
            errors.append({
                "product_url": raw.get("product_url"),
                "reason": str(exc),
            })
            continue

        url_key = str(validated.product_url)
        valid_by_url[url_key] = json.loads(validated.model_dump_json())

    valid_records = sorted(valid_by_url.values(), key=lambda r: r["product_url"])
    return valid_records, errors


def write_output(valid_records: list[dict], errors: list[dict]):
    """Always overwrite from scratch - this is what makes re-runs idempotent."""
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    books_path = os.path.join(OUTPUT_DIR, "books.json")
    errors_path = os.path.join(OUTPUT_DIR, "errors.json")

    with open(books_path, "w", encoding="utf-8") as f:
        json.dump(valid_records, f, indent=2, ensure_ascii=False)

    with open(errors_path, "w", encoding="utf-8") as f:
        json.dump(errors, f, indent=2, ensure_ascii=False)

    print(f"books.json: {len(valid_records)} valid records -> {books_path}")
    print(f"errors.json: {len(errors)} rejected records -> {errors_path}")


def run():
    book_urls = discover_catalogue_pages()
    raw_records = []

    for book_url, source_page in book_urls.items():
        cache_file = cache_path_for(slugify(book_url))
        html, was_cached = fetch_page(book_url, cache_file)

        if not was_cached:
            time.sleep(DELAY_SECONDS)

        raw_records.append(extract_book_record_raw(html, book_url, source_page))

    print(f"detail_pages={len(raw_records)}")

    valid_records, errors = validate_records(raw_records)
    write_output(valid_records, errors)


if __name__ == "__main__":
    run()