# Application Requirements

## Problem

Product search for one online store (about 1,100 products) is not useful. The merchant reports that "half the time it finds nothing, and when it does find something, the thing they want is buried." The original engine matched exact title words only, required every word to match, ignored product status and returned results in id order. Good search means a shopper's query returns something relevant, and the item they most likely want is near the top. See [README.md](README.md) for the brief and [docs/SEARCH.md](docs/SEARCH.md) for how it is built.

## Functional Requirements

1. Free-text queries return relevant products even when not every word matches; the query's main noun must match.
2. Results are ranked: the product itself before its accessories, popular and in-stock products before others.
3. Plurals, common typos, synonyms and run-together words are handled. A typo fix must not turn the word into a different real word (`nike` is not `bike`).
4. Draft and archived products never appear. Sold-out products appear, ranked lower.
5. Price filters work as `price:lo..hi`, as phrases ("under 50", "between 20 and 50"), and as "cheap".
6. Power syntax (`AND`, `OR`, parentheses) keeps its strict boolean meaning.
7. Store-info queries ("return policy", "shipping", "sale") return no products and point to a page.
8. Malformed or empty queries fail with a clear error (`ValueError`; the command line exits with code 2).

## Constraints

- Python 3.9 or later, standard library only. A new dependency needs a stated reason.
- The catalog is `starter/catalog.json`, as entered by the merchant; it is not cleaned or changed by the engine.
- No relevance labels or click data exist. Evidence comes from the June 2026 search log (`starter/queries.csv`).
- The original engine is kept unchanged in `starter/baseline_search.py` for comparison.

## Acceptance Criteria

- `python3 -m unittest` passes.
- `python3 eval.py` shows the new engine beats the original on the search log, weighted by volume:
  - relevant results in the top 5 on the judged queries (`judgments.csv`) are higher;
  - the zero-result rate is lower;
  - fewer draft, archived or sold-out products are in the top 5.
- Queries for products the store doesn't sell return nothing rather than unrelated products.

## Edge Cases

- A query of only stopwords or punctuation (`the`, `???`) is an error, not the whole catalog.
- `price:..` with no bounds is an error. Bare `max`/`min` are not price words (`iPhone 15 Pro Max 14`).
- Capitalised queries behave like lowercase ones; uppercase `AND`/`OR` are operators, lowercase are words.
- `inventory: null` (stock not tracked) counts as in stock. Negative inventory counts as sold out.
- A run-together word behaves like the spaced query (`whitechair` = `white chair`).

## Out of Scope

- UI and a network API: the deliverable is a library and a command-line tool.
- Cloud deployment.
- Semantic or embedding search, and collection pages such as "new arrivals" (planned, not built).
- Cleaning the merchant's catalog data.
