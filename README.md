# polite-scraper

A small, polite scraping pipeline: downloads the first three catalogue pages of
[Books to Scrape](https://books.toscrape.com), visits all 60 book pages, turns messy
HTML into clean, validated JSON, survives a broken page without crashing, and ends
every run with a report.

Built as Week 5 (A9) of the FlyRank Backend Internship track.

## Target classification

- **Site:** `books.toscrape.com`
- **Why:** it is a public sandbox built explicitly for scraping practice (confirmed by
  reading the site's own description on its homepage).
- **Scope:** the first 3 catalogue pages only (~60 books total). No other pages,
  sections, or sites are touched.
- **Data collected:** title, product URL, price, availability, rating, description —
  all publicly rendered on the page, nothing behind a login or paywall.
- **robots.txt result:** <!-- TODO: fetch https://books.toscrape.com/robots.txt yourself
  and paste the raw result here. If the file is missing, write "no robots file found" —
  that is not the same as permission, just an absence of a rule. -->

I will not reuse this code on another site without checking its rules and terms first.

## Run it

```bash
python -m venv venv
venv\Scripts\activate        # Windows
pip install -r requirements.txt
python src/main.py
```

Output:
- `output/books.json` — validated records
- `output/errors.json` — records that failed schema validation, with reasons
- `output/run-report.json` — counts, cache hits, duration, failures

## Politeness rules

- Identifies itself with a real user-agent naming the project and repo.
- Every request has a timeout — never waits forever.
- Waits at least 500ms between real (non-cached) requests.
- Checks the HTTP status code before parsing anything; only `200` is treated as a
  successful fetch.
- Caches every page under `cache/` during development so the site is hit once, not
  every time the script is restarted.

## Record schema

```json
{
  "title": "string",
  "product_url": "string (canonical identity)",
  "price_text": "string, raw",
  "price_gbp": "float, normalized",
  "availability_text": "string",
  "rating_text": "string",
  "description": "string or null",
  "source_page": "string",
  "fetched_at": "ISO 8601 timestamp"
}
```

## Known limitation

<!-- TODO: fill in after Stage 5 — e.g. retry logic is a single retry, not full
exponential backoff (that's next week's assignment, A16). -->

## Ethics note

<!-- TODO: your own words, per Stage 6 — official API when one exists, never bypass
logins/paywalls/blocks, collect only what's needed. -->

- **robots.txt result:** `https://books.toscrape.com/robots.txt` returns 404 (Not Found).
  No robots.txt exists, so there is no explicit crawl policy to follow. This is not a
  permission grant — it just means the site owner set no machine-readable rule. I am
  compensating by self-imposing limits: 3 pages only, 500ms+ delay between requests,
  a real identifying user-agent, and a hard stop on repeat/bulk requests beyond scope.