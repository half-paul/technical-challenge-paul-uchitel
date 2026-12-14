# Changes to the original search

Every change made to the store's original search engine, and why. The original is preserved unchanged in `starter/baseline_search.py`; the new engine is `starter/search.py`. For how the new engine works, see [SEARCH.md](SEARCH.md).

All search counts come from the June 2026 log (`starter/queries.csv`): 403 queries, 22,254 searches. "Old" and "new" result counts were measured by running both engines on 2026-12-14.

## The starting point

The original engine:
- matched exact lowercase words in **titles only**;
- required **every** word to match;
- returned results in **product-id order**, with no ranking;
- included **draft and archived** products;
- understood only `AND`, `OR`, parentheses and `price:lo..hi`;
- crashed with `IndexError` on queries like `(red` or `red AND`.

The merchant's complaint matched what the log showed: **17.8% of search volume returned nothing**, and where results existed, the product the shopper wanted was often buried behind accessories.

## Summary of results

| Metric (weighted by search volume) | Old | New |
|---|---|---|
| Relevant results in the top 5, judged top 50 queries (69% of searches) | 69.2% | 93.7% |
| Searches returning nothing | 17.8% | 1.2% |
| Top-5 slots taken by draft, archived or sold-out products | 19.3% | 2.2% |

Reproduce with `cd starter && python3 eval.py`. The judged rules in `starter/judgments.csv` are one person's judgment and still need the merchant's review.

## 1. What gets searched

| Change | Old → new | Why |
|---|---|---|
| Match on title, product type, tags and vendor | Title only | Products the merchant typed or tagged correctly were invisible when the title used a different word. `shoes` went from 17 to 44 results. |
| Descriptions add to the score but never cause a match | Not used | Descriptions are full of boilerplate ("pairs well with our keyboards"). Letting them match would put a door mat that "pairs well with our running shoes" into `running shoes` (a case covered by the tests). As a tie-breaker they still help. |
| Draft and archived products removed from the index | Shown | A shopper can't buy them. They took a large share of the 19.3% of bad top-5 slots. |
| Sold-out products kept but ranked lower (score × 0.3) | Shown, unranked | A sold-out product still tells the shopper the store carries it, but an in-stock alternative should come first. |

## 2. Ranking

| Change | Old → new | Why |
|---|---|---|
| Results ranked by relevance (BM25 with field weights: title 3, type 2, tags 1.5, vendor 1, description 0.3) | Product-id order | The merchant said the wanted item was "buried". The old `keyboard` results began with a kiosk keyboard, a keyboard stand and a keyboard cover. |
| Products matching more query words rank first | All matches were equal | A product matching `red` and `shoes` is a better answer than one matching only `shoes`. |
| Small popularity nudge: score × (1 + 0.1 × ln(1 + sales in 30 days)) | None | Between equally relevant products, the one people buy is the safer first answer. It is kept small so popularity can't override relevance. |
| Head-noun boost (× 1.6) when the title's main noun is a query word | None | Ranks a couch above a couch cover for `couch`. The old `couch` results began with Pet Couch Protector. The main noun is the last word before a modifier like "with" or " - " ("Corner Couch with Storage - Sand" → couch). |
| Numbers never count as a title's main noun | — | Otherwise Gift Card $10 was the top result for `shoes size 10`. |
| "cheap" words favour lower prices | Searched as a word | `cheap headphones` (90 searches) returned nothing. |

## 3. Matching words loosely

| Change | Old → new | Why |
|---|---|---|
| Plurals folded (`shoes` = `shoe`, `batteries` = `battery`) | Exact words | Singular and plural were a common cause of zero results. The stemmer is deliberately light, because heavy stemming merges unrelated product names. |
| Words are optional: a product needs to match most, not all, of the query | Every word required | Most zero-result queries had one word that matched nothing. With 1–2 words a product must match as many as the best match does; with 3 or more, one fewer is allowed. |
| The query's main noun is **required** | — | Without it, optional words let modifiers match alone: `large desk` showed a "Large" dog bed first, and `air fryer` showed an air duster. The main noun is the last real word before "for", "with" and similar (`red shoes for women` → shoes). |
| Synonyms: couch/sofa, tee/t-shirt, airpods → earbuds, dad/father, clavier → keyboard and others | None | Shoppers use different words from the merchant. `airpods` (130 searches) and `clavier` went from 0 results to 14 and 109. |
| All t-shirt spellings become one word (`t-shirt`, `t shirt`, `tshirt`, `T-Shirts`) | Different words | `t shirt` (350 searches) found 2 products; it now finds 47. |
| Run-together words split (`wirelesskeyboard` → wireless keyboard) | No match | These come from the log (`phonecase`, 67 searches: 0 → 88 results). Both halves must be correctly spelled words, and the result is the same as the spaced query. |

## 4. Typo correction

| Change | Old → new | Why |
|---|---|---|
| Unknown words are corrected to the closest catalog words | No match | `keybaord` (260 searches) returned nothing; it now returns the same as `keyboard`. `red shes` (54) now finds red shoes. |
| Distance 1, or 2 for words of 8+ letters | — | Allowing distance 2 on shorter words found other real words: `printer` matched "planter" and "winter". |
| No one-letter swaps in words of 5 letters or fewer; transposed letters are still fixed | — | In the log, every such swap produced a different real word: `nike` → bike, `sale` → salt, `stove` → store. `sheos` → shoes still works. |
| Up to 3 equally close corrections kept; the other query words decide | Only the most common was used | `dog lesh` was corrected to "mesh" (more common) instead of "leash". With both kept, `dog` picks the leash. |
| Corrected words weigh a little less (0.9, then 0.72, then 0.58) | — | An exact match should beat a guessed one. |

**Why corrections are conservative:** showing a balance bike for `nike` is worse than showing nothing. The store doesn't sell Nike, and an empty result is the honest answer. This is also why the zero-result rate rose from 0.8% to 1.2% during the review: `nike`, `printer`, `air fryer` and `camp stove` now correctly return nothing.

## 5. Understanding the query

| Change | Old → new | Why |
|---|---|---|
| Price phrases become filters: `under`, `below`, `less than`, `over`, `above`, `more than`, `between X and Y`, with an optional `$` | Searched as words | `under 50` (85 searches) returned nothing. `red shoes under $50` returns red footwear up to $50. |
| `under50` (no space) and the log misspelling `undr` accepted | — | Both appear in the log. |
| Bare `max` and `min` are **not** price words | — | `iPhone 15 Pro Max 14` was turned into "price up to $14". |
| A price word left at the end with no amount is ignored | — | In a terminal, an unquoted `$50` is removed by the shell, leaving `red shoes under`. "under" then became the main noun and the result was an Under-Desk Keyboard Tray. |
| Case doesn't matter for these rules | — | `Lamp Under 50` ignored the price (19 results instead of 9), and `T shirt` found flannel shirts. The log is all lowercase, so this only showed up in testing. |
| Store-info queries (`return policy`, `shipping`, `warranty`, `sale`, `clearance` and others) return no products; the command line prints the page | Product search | These have no product answer: `shipping` returned unrelated products. **The page URLs are placeholders** until the merchant confirms them. |
| Strict syntax (`AND`, `OR`, parentheses, `price:`) still works exactly | Same | Power users and existing behaviour depend on it. Words inside it still get typo correction and synonyms. |

## 6. Errors and robustness

| Change | Old → new | Why |
|---|---|---|
| `(red`, `red AND`, `)` raise a clear `ValueError` | Crashed with `IndexError` | A malformed query should give a message, not a stack trace. The command line exits with code 2. |
| A query with no searchable words (`the`, `???`, `(the)`) is an error | Returned nothing, or the whole catalog | During development `the` returned all 1,056 products. |
| `price:..` with no bounds is an error | Matched everything | It filters nothing, so it is almost certainly a mistake. |

## 7. Evaluation and tests

| Change | Why |
|---|---|
| `baseline_search.py`: a frozen copy of the original engine | Every improvement is measured against what the store runs today. |
| `eval.py`: both engines over the whole search log, weighted by search volume | No relevance labels or click data exist; the log is the only signal of real demand. |
| `judgments.csv`: relevance rules for the top 50 queries, scored as precision in the top 5 | The first metrics rewarded any result. They counted Balance Bike for `nike` as a success, and the "top seller in top 3" proxy rewards the sales boost by design. Judged precision measures whether results are actually right. |
| The tests that pinned the old behaviour were replaced (`keybaord` → nothing, id order, title only) | They described the behaviour being fixed. |
| New tests on small hand-built catalogs, plus regression tests for each fix above | Rules are tested without depending on the merchant's data, and each bug found in review has a test that failed before its fix. |

## Changes tried and undone

| Tried | Why it was undone |
|---|---|
| Correcting typos to the single most common word | Picked the wrong word too often (`dog lesh` → mesh). Replaced by keeping all equally close candidates. |
| Requiring both halves of a split word to appear in one product | Stopped `sunscreen` becoming "sun screen", but also made `whitechair` and `waterproofbackpack` return nothing while their spaced versions worked. Consistency with the spaced query won; `sunscreen` remains a known failure. |
| Judging ranking by "top seller in the top 3" alone | It read 59.7% at one point while results were visibly worse, because it favours popular accessories (Keyboard Cleaning Gel for `keyboard`). Kept only as a secondary figure. |

## What the changes don't fix

These are listed in [PLAN.md](../PLAN.md) and [SEARCH.md](SEARCH.md):
- Products the store doesn't sell, or has only as drafts (`camp stove`, 53 searches), return nothing.
- Intent queries (`gift for dad`) and `new arrivals` are weak or unsupported.
- Some rankings depend on the merchant's data quality: hoodies are typed as tees, and accessories outrank shoes for `red shoes under $50`.
