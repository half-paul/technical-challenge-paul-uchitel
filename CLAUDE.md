# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Interview technical challenge ("Store Search"). The task is to make product search good for one online store. `README.md` has the full brief. Deliverables: working code, a definition of "good" with evidence that the new version beats today's, and the trade-offs, known failures, and next steps. Requirements are expected to change during the session. Open questions go to the interviewer, who answers for the merchant.

## Commands

Everything lives in `starter/`. It uses Python 3 with the standard library only. There is no lint or typecheck config, and no third-party dependencies (adding any needs a stated reason).

```
cd starter
python3 search.py red shoes                                  # run a query
python3 -m unittest -v                                       # all tests
python3 -m unittest test_search.TestSearch.test_and          # single test
```

## Architecture (`starter/search.py`)

- `load()` reads `catalog.json`, a JSON array with one product per line, from the script's own directory and builds an `Index`.
- `Index` has an inverted index over **titles only**: lowercase `[a-z0-9]+` tokens map to sorted id lists. It also has a price list kept in integer cents (`round(price*100)`) for bisecting.
- Query pipeline: `parse()` (recursive descent) builds a `Term`/`Range`/`Op` AST, `evaluate()` turns it into sorted id lists, then `intersect`/`union` merge them.
  - Adjacent atoms are implicitly ANDed. `OR` (uppercase only) binds looser than AND, and parentheses group.
  - `price:lo..hi` takes an optional `$` on each bound. Both bounds are inclusive and either may be omitted.
  - A word containing punctuation splits into an AND of its tokens (`psr-e373` becomes `psr AND e373`).
- Results come back in **product-id order with no ranking**. Matching is exact on tokens, with no stemming, typo tolerance, or synonyms. `status`, `tags`, `vendor`, `product_type`, `description`, `inventory`, and `sales_30d` are not used for matching or filtering. The CLI only uses `inventory` to print "(sold out)".
- `ValueError` signals a bad query. The CLI catches it and exits with code 2.

## Data

- `catalog.json` holds about 1,100 products as of 2026-06-30: `id, title, product_type, vendor, tags, description, price, inventory (null = untracked), sales_30d, status (active|draft|archived), created_at`. The merchant entered this data by hand and it is uncleaned, so expect inconsistencies.
- `queries.csv` is the June 2026 search log, with columns `query, searches_last_30d, results_today`. It has about 400 lowercased queries that were each searched at least 5 times. It is the main signal for real user intent and the natural basis for an evaluation set. There are no relevance labels and no click data.

## Tests

`starter/test_search.py` loads the real catalog at import and checks the query engine against brute-force title scans. These tests pin down **today's** behaviour, including some that may be intentionally changed: `keybaord` returns nothing, results come in id order, and only titles are matched. When search behaviour is improved on purpose, update or replace the affected tests instead of contorting the code to keep them passing.
