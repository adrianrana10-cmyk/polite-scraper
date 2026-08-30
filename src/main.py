"""
polite-scraper — Stage 2: find all three catalogue pages.

Starts at catalogue page 1, follows the site's own "next" link through
page 2 and page 3, collects every book link along the way, resolves them
to absolute URLs, and dedupes.
"""

import os
import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

START_URL = "https://books.toscrape.com/catalogue/page-1.html"
CACHE_DIR = "cache"

USER_AGENT = "FlyRankInternship-A9/1.0 (+https://github.com/adrianrana10-cmyk/polite-scraper)"
TIMEOUT_SECONDS = 8
DELAY_SECONDS = 0.5
MAX_PAGES = 3


def cache_path_for(page_number: int) -> str:
    """cache/catalogue-page-N.html for a given catalogue page number."""
    return os.path.join(CACHE_DIR, f"catalogue-page-{page_number}.html")


def fetch_page(url: str, cache_file: str):
    """
    Fetch a page, using the cache if present.
    Returns (html, was_cached) - the bool lets callers skip the politeness
    delay when nothing actually left the machine.
    """
    os.makedirs(CACHE_DIR, exist_ok=True)

    if os.path.exists(cache_file):
        with open(cache_file, "r", encoding="utf-8") as f:
            html = f.read()
        print(f"CACHE HIT  size={len(html)} bytes  file={cache_file}")
        return html, True

    headers = {"User-Agent": USER_AGENT}
    response = requests.get(url, headers=headers, timeout=TIMEOUT_SECONDS)

    if response.status_code != 200:
        raise RuntimeError(f"Fetch failed: status={response.status_code} url={url}")

    html = response.text
    with open(cache_file, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"FETCH      size={len(html)} bytes  status={response.status_code}  saved={cache_file}")
    return html, False


def extract_book_links(html: str, page_url: str):
    """Pull every book detail-page link from a catalogue page, as absolute URLs."""
    soup = BeautifulSoup(html, "html.parser")
    links = []
    for article in soup.select("article.product_pod"):
        anchor = article.select_one("h3 a")
        if anchor and anchor.get("href"):
            absolute = urljoin(page_url, anchor["href"])
            links.append(absolute)
    return links


def find_next_page_url(html: str, current_page_url: str):
    """Return the absolute URL of the catalogue's own 'next' link, or None if absent."""
    soup = BeautifulSoup(html, "html.parser")
    next_link = soup.select_one("li.next a")
    if next_link and next_link.get("href"):
        return urljoin(current_page_url, next_link["href"])
    return None


def discover_catalogue_pages():
    """Walk catalogue pages 1..MAX_PAGES via the site's own 'next' link, collecting book URLs."""
    all_links = []
    current_url = START_URL
    page_number = 1

    while current_url and page_number <= MAX_PAGES:
        cache_file = cache_path_for(page_number)
        html, was_cached = fetch_page(current_url, cache_file)

        if not was_cached:
            time.sleep(DELAY_SECONDS)

        page_links = extract_book_links(html, current_url)
        all_links.extend(page_links)

        current_url = find_next_page_url(html, current_url)
        page_number += 1

    catalogue_pages = min(page_number - 1, MAX_PAGES)
    discovered = len(all_links)
    unique_urls = sorted(set(all_links))

    print(f"catalogue_pages={catalogue_pages}  discovered={discovered}  unique_urls={len(unique_urls)}")
    return unique_urls


if __name__ == "__main__":
    discover_catalogue_pages()