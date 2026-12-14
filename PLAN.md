# Implementation Plan

Goal: make product search for this store "good". Good means a shopper's query returns something relevant, and the item they most likely want appears near the top.

Approach: option A, hand-rolled ranked retrieval (BM25) in Python's standard library. No new dependencies.

Baseline today: 18% of search volume (171 of 403 logged queries) returns zero results. Results come back in product-id order with no ranking.

## Steps

1. **Evaluation script (`starter/eval.py`, new).** Capture the baseline before changing any code, then compare old and new engines:
   - zero-result rate weighted by search volume in `queries.csv`;
   - average result count per query;
   - how often a top-selling, in-stock product lands in the top 3, as a proxy for relevance (no labels or click data exist);
   - side-by-side top 5, old vs new, for the top ~40 queries.
2. **Index (`starter/search.py`).**
   - Index title, product_type, tags, vendor and description, with title weighted highest and description lowest. *As built: descriptions add to the score but never cause a match.*
   - Leave `draft` and `archived` products out of the index.
3. **Matching.**
   - Plain-text queries: a product no longer has to match every word. It matches if any word hits, and products matching more words score higher. *As built (after review): the query's main noun must match; with 3+ words a product may match one word fewer than the best match.*
   - Explicit `OR`, `AND`, parentheses and `price:lo..hi` keep their strict boolean meaning (power syntax).
   - Light plural and suffix stemming (`shoes` → `shoe`).
   - Compound handling: `tshirt` ↔ `t shirt`, `phonecase` → `phone case`.
   - Small hand-written synonym table: couch/sofa, tee/t-shirt, clavier/keyboard, sneakers/shoes, and similar.
   - Typo correction: edit distance 1 against the index vocabulary, used only when a word isn't in the index (`keybaord` → `keyboard`). *As built (after review): distance 1, or 2 for words of 8+ letters; no one-letter swaps in words of 5 letters or fewer; up to 3 equally close candidates kept.*
4. **Ranking.** Final score = BM25 text score + `log1p(sales_30d)` boost, then multiplied by a penalty for sold-out items (inventory ≤ 0). Sold-out items stay visible but rank lower.
5. **Query understanding and robustness.**
   - `under 50`, `below $100`, `lamp under 100` become a price filter. `cheap` becomes a price bias.
   - Store-info queries (`return policy`, `warranty`, `size chart`) return a pointer to the right page instead of product results.
   - Unbalanced parentheses and a dangling `AND` raise `ValueError` instead of crashing with `IndexError`.
6. **Tests and report.**
   - Replace the tests that pinned today's behaviour (`keybaord` → empty, id order, title-only matching).
   - Add tests for ranking, typos, synonyms, the status filter and price phrases.
   - Run the tests and `eval.py`, and record the before/after numbers below.

## Open decisions

Decided:
- Engine: option A, hand-rolled BM25 (standard library only).
- Boolean syntax: kept as power syntax.
- Visibility: hide draft and archived products; show sold-out products but rank them lower.
- Evaluation: log-based metrics plus a judged set. Originally metrics only; the judged top-50 rules (`starter/judgments.csv`) were added after review because the proxies rewarded wrong results.

Still open (to ask the interviewer, who answers for the merchant):
- Is `sales_30d` a fair popularity signal, or does the merchant want to promote specific products?
- `keyboard`: which meaning dominates, computer keyboard or piano?
- Where should store-info queries (`return policy`, `warranty`, `sale`) point? The current URLs are placeholders.
- Products with `inventory: null` (stock not tracked): treat as in stock? Current default: yes.
- `bed`: people's beds or pet beds first? Currently pet beds rank first.
- Are the relevance rules in `starter/judgments.csv` right?

Deferred:
- Embeddings or semantic matching for intent queries such as `gift for dad`. Revisit if the eval shows these queries are still failing.

## Progress notes

2026-12-14: steps 1–6 implemented.
- `starter/baseline_search.py`: frozen copy of the original engine. `starter/eval.py` compares it with the new one (`python3 eval.py --side 40` adds a side-by-side).
- Added beyond the original plan: a head-noun boost (rank couches above couch covers), descriptions excluded from matching (scored only), and splitting of run-together words (`wirelesskeyboard`).

2026-12-14, after review:
- A plain query's main noun is now required (`large desk` no longer shows a large dog bed; `air fryer` finds nothing instead of an air duster). Numbers never count as a title's noun (`Gift Card $10`).
- Typo correction no longer invents products: no one-letter swaps on words of 5 letters or fewer (`nike` stays `nike`, not `bike`), distance 2 only from 8 letters (`printer` no longer finds `planter`), and equally close fixes are all kept so the other words decide (`dog lesh` finds the leash).
- Run-together words split only into correctly spelled halves and then behave like the spaced query.
- Capitalised queries match like lowercase ones. A query with no searchable words is an error. `max`/`min` are no longer price words. `search()` and `search_ids()` return no products for store-info queries, and `sale`/`clearance` point to the promotions page.
- New judged evaluation: `starter/judgments.csv` has title rules for the top 50 queries (69% of searches; `under 50` is left out because it names no product). The rules are my judgment and should be reviewed with the merchant.
- A price word left at the end with no amount is ignored (`red shoes under`). This happens when an unquoted `$50` is dropped by the shell, so quote such queries: `python3 search.py 'red shoes under $50'`.
- Documentation: developer guide in `docs/SEARCH.md`, requirements in `REQUIREMENTS.md`, and `CLAUDE.md` brought up to date. 40 tests pass.

Next steps:
- Rank real footwear above accessories for `shoes` queries (`red shoes under $50` puts laces and a gym bag before boots and sandals), for example by matching `product_type: Footwear`.
- Get the merchant's answers to the open questions and review of the judged rules.
- Move synonyms and store-info pages into a data file the merchant can edit.
- Intent queries (`gift for dad`) and `new arrivals` (sort by `created_at`).

Results on the June log (403 queries, 22,254 searches), weighted by volume:

| metric | baseline | new |
|---|---|---|
| judged precision of the top 5 (top 50 queries) | 69.2% | 93.7% |
| zero-result rate | 17.8% | 1.2% |
| top-selling buyable match in top 3 | 29.3% | 50.2% |
| draft/archived/sold-out in top 5 | 19.3% | 2.2% |
| avg results per query | 4.2 | 18.9 |

- Judged precision is the headline. The zero-result rate rose from 0.8% to 1.2% on purpose: `nike`, `printer`, `air fryer` and `camp stove` now correctly find nothing instead of unrelated products.
- The top-3 proxy is circular (the ranking uses sales and the proxy picks the top seller) and moves when the result pool changes; the baseline figure shifted from 28.6% to 29.3% for that reason alone.
- Merchant insight: `camp stove` (53 searches) finds nothing because the only camp stove is a draft. Publishing it would serve those searches.
- Known failures:
  - `fan`, `ps5`, `lego`, `dyson`, `insoles` and `bottes` find nothing: not in the catalog as active products.
  - `sunscreen` behaves like `sun screen` and shows screens.
  - `watch` (0.6) ranks watch bands in the top 5; `airpods` (0.4) shows other earbuds and a cleaning pen.
  - Hoodies are typed `Tees` by the merchant, so they appear for `black t shirt` (0.6).
  - `water bottle` puts a hot-water bottle first.
  - `bed` shows dog beds first; whether that's right is a merchant question.
  - `gift for dad` returns only 2 results; intent queries need tags or embeddings.
  - `new arrivals` finds nothing; it needs a page sorted by `created_at`.

