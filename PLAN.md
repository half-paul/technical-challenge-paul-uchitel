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
   - Index title, product_type, tags, vendor and description, with title weighted highest and description lowest.
   - Leave `draft` and `archived` products out of the index.
3. **Matching.**
   - Plain-text queries: a product no longer has to match every word. It matches if any word hits, and products matching more words score higher.
   - Explicit `OR`, `AND`, parentheses and `price:lo..hi` keep their strict boolean meaning (power syntax).
   - Light plural and suffix stemming (`shoes` → `shoe`).
   - Compound handling: `tshirt` ↔ `t shirt`, `phonecase` → `phone case`.
   - Small hand-written synonym table: couch/sofa, tee/t-shirt, clavier/keyboard, sneakers/shoes, and similar.
   - Typo correction: edit distance 1 against the index vocabulary, used only when a word isn't in the index (`keybaord` → `keyboard`).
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
- Evaluation: metrics only (no hand-labelled relevance set).

Still open (to ask the interviewer, who answers for the merchant):
- Is `sales_30d` a fair popularity signal, or does the merchant want to promote specific products?
- `keyboard`: which meaning dominates, computer keyboard or piano?
- Where should store-info queries (`return policy`, `warranty`) point?
- Products with `inventory: null` (stock not tracked): treat as in stock?

Deferred:
- Embeddings or semantic matching for intent queries such as `gift for dad`. Revisit if the eval shows these queries are still failing.

## Progress notes

