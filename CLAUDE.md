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
python3 -m unittest test_search.TestPowerSyntax.test_and_is_strict   # single test
python3 eval.py [--judged] [--side 40]                       # old vs new metrics on the search log
```

## Architecture

Full guide with diagrams: `docs/SEARCH.md`. Requirements: `REQUIREMENTS.md`. Decision log and results history: `PLAN.md`.

- `starter/search.py` is the engine and CLI. `load()` reads `catalog.json` and builds an in-memory `Index` (~16 ms) over **active products only**.
  - Products match on title, product_type, tags and vendor (stemmed `[a-z0-9]+` tokens). Descriptions only add to the BM25 score, never cause a match.
  - Query pipeline: `info_page()` check, then `preprocess()` (price phrases, "cheap"), then `parse()` (recursive descent to a `Term`/`Range`/`Op` AST), then matching and `rank()`.
  - **Plain queries** (no uppercase `AND`/`OR`/parentheses): each word expands to alternatives via `Index.resolve_word()` (exact term, else up to 3 typo fixes, else a run-together split) plus `SYNONYMS`. The query's head noun (`query_head()`) must match; other words are optional, ranked by how many match.
  - **Strict queries**: the AST is evaluated as exact boolean sets, with the same word expansion.
  - Ranking: cover first, then BM25 × sales nudge × head-noun boost × sold-out penalty (× cheapness for "cheap").
  - Store-info queries return `[]` from `search_ids()`/`search()`; the CLI prints the page from `info_page()`. `ValueError` signals a bad query; the CLI exits with code 2.
- `starter/baseline_search.py` is a frozen copy of the original engine (titles only, all words required, id order). Do not edit it; `eval.py` compares against it.
- `starter/eval.py` runs both engines over `queries.csv` and prints metrics, including judged precision from `judgments.csv`.

## Data

- `catalog.json` holds about 1,100 products as of 2026-06-30: `id, title, product_type, vendor, tags, description, price, inventory (null = untracked), sales_30d, status (active|draft|archived), created_at`. The merchant entered this data by hand and it is uncleaned, so expect inconsistencies.
- `queries.csv` is the June 2026 search log, with columns `query, searches_last_30d, results_today`. It has about 400 lowercased queries that were each searched at least 5 times. It is the main signal for real user intent and the natural basis for an evaluation set. There are no relevance labels and no click data.
- `judgments.csv` holds hand-written relevance rules (title regexes: relevant, partial, exclude) for the top 50 logged queries. They are one person's judgment, pending the merchant's review.

## Tests

`starter/test_search.py` has unit tests on small hand-built catalogs (`TestSmallIndex`, `TestFallbackAndTypos`) and behaviour tests on the real catalog, which is loaded at import (`TestRealCatalog`, `TestPowerSyntax`, `TestAnalysis`). The real-catalog tests depend on `catalog.json` and need updating when it changes. When search behaviour is improved on purpose, update or replace the affected tests instead of contorting the code to keep them passing, and rerun `eval.py` to check that judged precision does not drop.
