"""
polite-scraper — Stage 1: fetch once, cache once.

Run twice:
  1st run -> prints FETCH, saves cache/catalogue-page-1.html
  2nd run -> prints CACHE HIT, reads from disk instead of hitting the site
"""

import os
import requests

BASE_URL = "https://books.toscrape.com/catalogue/page-1.html"
CACHE_DIR = "cache"
CACHE_FILE = os.path.join(CACHE_DIR, "catalogue-page-1.html")

# Real user-agent naming the project and repo — swap in your actual repo URL.
USER_AGENT = "FlyRankInternship-A9/1.0 (+https://github.com/adrianrana10-cmyk/polite-scraper)"

TIMEOUT_SECONDS = 8


def fetch_page(url: str) -> str:
    """Fetch a page over the network, or serve it from cache if already saved."""
    os.makedirs(CACHE_DIR, exist_ok=True)

    if os.path.exists(CACHE_FILE):
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            html = f.read()
        print(f"CACHE HIT  size={len(html)} bytes  file={CACHE_FILE}")
        return html

    headers = {"User-Agent": USER_AGENT}
    response = requests.get(url, headers=headers, timeout=TIMEOUT_SECONDS)

    if response.status_code != 200:
        raise RuntimeError(f"Fetch failed: status={response.status_code} url={url}")

    html = response.text
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"FETCH      size={len(html)} bytes  status={response.status_code}  saved={CACHE_FILE}")
    return html


if __name__ == "__main__":
    fetch_page(BASE_URL)