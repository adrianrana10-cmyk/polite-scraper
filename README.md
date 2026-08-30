# polite-scraper

A small, polite scraping pipeline: downloads the first three catalogue pages of
[Books to Scrape](https://books.toscrape.com), visits all 60 book pages, turns messy
HTML into clean, validated JSON, survives a broken page without crashing, and ends
every run with a report.

Built as Week 5 (A9) of the FlyRank Backend Internship track.

## Target classification

- **Site:** `books.toscrape.com`
- **Why:** it is a public sandbox built explicitly for scraping practice, confirmed by
  reading the site's own description on its homepage.
- **Scope:** the first 3 catalogue pages only (~60 books total). No other pages,
  sections, or sites are touched.
- **Data collected:** title, product URL, price, availability, rating, description —
  all publicly rendered on the page, nothing behind a login or paywall.
- **robots.txt result:** `https://books.toscrape.com/robots.txt` returns 404 (Not
  Found). No robots.txt exists, so there is no explicit crawl policy to follow. This is
  not a permission grant — it just means the site owner set no machine-readable rule.
  I am compensating by self-imposing limits: 3 pages only, 500ms+ delay between real
  requests, a real identifying user-agent, and a hard stop on repeat/bulk requests
  beyond scope.

I will not reuse this code on another site without checking its rules and terms first.

## Run it

```bash
git clone https://github.com/adrianrana10-cmyk/polite-scraper.git
cd polite-scraper
python -m venv venv
venv\Scripts\activate        # Windows
pip install -r requirements.txt
python src/main.py
```

Output:
- `output/books.json` — validated records (idempotent — always exactly 60, never grows)
- `output/errors.json` — records that failed schema validation, with reasons
- `output/run-report.json` — counts, cache hits, duration, failed pages

## Lane

Python 3, `requests` for HTTP, `BeautifulSoup4` for parsing, `Pydantic` for schema
validation. No browser automation — see "Why no browser" below.

## Record schema

```json
{
  "title": "string",
  "product_url": "string, HTTP(S) URL — canonical identity",
  "price_text": "string, raw price as shown on the page",
  "price_gbp": "float, normalized from price_text",
  "availability_text": "string",
  "rating_text": "string or null",
  "description": "string or null",
  "source_page": "string, HTTP(S) URL — the catalogue page this was found on",
  "fetched_at": "ISO 8601 timestamp"
}
```

Validated with Pydantic on every run; anything that fails (bad URL, unparseable price)
is routed to `errors.json` with a reason instead of silently entering `books.json`.

## Politeness rules

- Identifies itself with a real user-agent naming the project and repo:
  `FlyRankInternship-A9/1.0 (+https://github.com/adrianrana10-cmyk/polite-scraper)`.
- Every request has an 8-second timeout — never waits forever.
- Waits at least 500ms between real (non-cached) requests.
- Checks the HTTP status code before parsing anything; only `200` is treated as a
  successful fetch.
- Retries exactly once on a timeout or 5xx server error; never retries a 404 or 403 —
  those are answers, not glitches.
- Caches every page under `cache/` (gitignored) so the site is hit once per page, not
  every time the script is restarted during development.

## Sample run-report.json

This run includes one intentionally injected fake URL (`FORCE_FAILURE_TEST`) to prove
the failure-handling actually works — 60 real books still made it through cleanly
alongside the one page that failed:

```json
{
  "start_time": "2026-08-30T11:17:01Z",
  "duration_seconds": 1.41,
  "pages_fetched": 64,
  "cache_hits": 63,
  "valid_records": 60,
  "invalid_records": 0,
  "failed_pages": 1,
  "failures": [
    {
      "url": "https://books.toscrape.com/catalogue/this-book-does-not-exist_0000/index.html",
      "reason": "status=404"
    }
  ]
}
```

## Why no browser

The data needed here is already present in the HTML the server sends on first
response — there's no JavaScript rendering step between request and content. A
headless browser (Playwright, Selenium) would add startup cost, memory, and
complexity for zero additional data. `requests` + `BeautifulSoup` is the right tool
when the server does the rendering; a browser only earns its cost when the content is
built client-side after page load.

## Known limitation

Retry logic is a single fixed-wait retry, not real backoff. No exponential delay, no
jitter, and no respect for a `Retry-After` header — if the site asked to be waited on
longer, this scraper wouldn't know. That's deliberately left for next week's
assignment (A16), which builds the production-grade version of this.

## Ethics note

I use this pattern only on sites explicitly built for scraping practice, or where I've
checked robots.txt and terms of service first. I never bypass logins, paywalls, or
active blocks — those are the site owner telling me no, and going around them isn't a
technical challenge worth solving, it's a decision not to make. I collect only the
fields I actually need for the task, not everything a page happens to expose. Where a
site provides an official API, that's the correct tool, not a scraper.