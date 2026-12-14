# Store Search: developer guide

How the product search in `starter/` works, why it works that way, and how to change it safely. Everything here describes the code as of 2026-12-14 (branch `search-extra`, uncommitted changes included). Where something is planned but not built, it is marked **Planned**.

Related files: [README.md](../README.md) is the original brief. [PLAN.md](../PLAN.md) is the decision log and the history of results.

## 1. Purpose and requirements

The engine answers product searches for one online store of about 1,100 products. The merchant's complaint was that search "finds nothing half the time" and that "the thing they want is buried". The goal is: **a shopper's query returns something relevant, and the item they most likely want is near the top.**

The requirements, acceptance criteria and edge cases are in [REQUIREMENTS.md](../REQUIREMENTS.md). The table below maps each requirement to its status and code.

| # | Requirement | Status | Where |
|---|---|---|---|
| R1 | Free-text queries return relevant products, even when not every word matches | Implemented | `search_ids()` |
| R2 | Results are ranked: the likely product first, accessories after | Implemented | `rank()`, `head_term()` |
| R3 | Tolerate plurals, typos, synonyms and run-together words | Implemented | `stem()`, `Index.correct()`, `SYNONYMS`, `Index.split()` |
| R4 | Never show draft or archived products. Show sold-out products, ranked lower | Implemented | `Index.__init__`, `rank()` |
| R5 | Price filters: `price:lo..hi`, phrases like "under 50", and "cheap" | Implemented | `preprocess()`, `parse()` |
| R6 | Power syntax (`AND`, `OR`, parentheses) keeps strict boolean meaning | Implemented | `parse()`, `strict_eval()` |
| R7 | Store-info queries ("return policy") point to a page, not to products | Implemented. **The page URLs are placeholders** awaiting the merchant | `INFO_PAGES`, `info_page()` |
| R8 | Malformed queries fail cleanly (`ValueError`; the command line exits with code 2) | Implemented | `parse()`, `main()` |
| R9 | Evidence that the new engine beats the old one | Implemented | `eval.py`, `judgments.csv` |
| — | Intent queries ("gift for dad") via tags or embeddings | **Planned** (deferred) | — |
| — | "New arrivals" sorted by `created_at` | **Planned** | — |
| — | Synonyms and store-info pages editable by the merchant (a data file, not code) | **Planned** | — |
| — | Exclusion syntax (`-piano`, `NOT`), accent folding, size filters | Not planned | — |

**Open questions for the merchant**, which affect ranking:
- Is `sales_30d` a fair popularity signal?
- Which meaning of `keyboard` dominates: computer or piano?
- Do products with `inventory: null` count as in stock? They currently do.
- Which pages should store-info queries open?
- Should `bed` show people's beds or pet beds first?

## 2. Architecture

A single-process Python library and command-line tool. It uses the standard library only, so there is nothing to install. There is no server, database or UI.

```mermaid
flowchart LR
    subgraph data [Data files]
        C[(catalog.json)]
        Q[(queries.csv)]
        J[(judgments.csv)]
    end
    S[search.py<br/>engine + CLI]
    B[baseline_search.py<br/>frozen original engine]
    E[eval.py<br/>old vs new metrics]
    T[test_search.py<br/>unit tests]
    C --> S
    C --> B
    S --> E
    B --> E
    Q --> E
    J --> E
    S --> T
    C --> T
```

| Component | Responsibility | Depends on |
|---|---|---|
| `search.py` | Text analysis, index build, query parsing, matching, ranking, CLI | `catalog.json`; stdlib `json`, `math`, `re`, `collections`, `dataclasses` |
| `baseline_search.py` | The original engine, unchanged except for its docstring. Exists only so `eval.py` can compare. **Do not edit.** | `catalog.json`; stdlib `bisect` |
| `eval.py` | Runs every logged query through both engines and prints metrics, plus optional side-by-side and per-query tables | both engines, `queries.csv`, `judgments.csv`; stdlib `csv`, `re` |
| `test_search.py` | Unit tests: hand-built mini catalogs, plus behaviour checks on the real catalog | `search.py`, `catalog.json` |

**In-memory index.** `Index` is built from `catalog.json` on every `load()`, which takes about 16 ms. Nothing is persisted.

| Attribute | Contents |
|---|---|
| `products` | `id → product`, **active products only** |
| `fields` | `id → field → Counter(stemmed tokens)`, for all five fields; used for BM25 scoring |
| `postings` | `stemmed token → set(ids)`, built from the match fields only (title, product_type, tags, vendor) |
| `idf`, `avglen` | BM25 statistics |
| `heads` | `id → head noun of the title` |
| `_vocab` | Surface words (3+ letters, not numbers) with document frequency; the dictionary for typo correction |
| `_fixes` | Cache of typo corrections. It grows without bound, which matters only in a long-running process |

## 3. Data model and integrity

There is **no database**. The catalog is one JSON array, and the other two inputs are CSV files.

```mermaid
erDiagram
    PRODUCT {
        int id PK
        string title
        string product_type
        string vendor
        string_list tags
        string description "may contain HTML"
        float price "dollars"
        int inventory "null = not tracked"
        int sales_30d
        string status "active, draft or archived"
        string created_at "not used"
    }
    LOGGED_QUERY {
        string query PK "lowercased"
        int searches_last_30d
        int results_today "baseline count"
    }
    JUDGMENT {
        string query PK "matches LOGGED_QUERY.query"
        string relevant "title regex, grade 1"
        string partial "title regex, grade 0.5"
        string exclude "title regex, grade 0"
        string note
    }
    LOGGED_QUERY ||--o| JUDGMENT : "top 50 are judged"
    JUDGMENT }o--o{ PRODUCT : "grades by title regex"
```

**Integrity rules the code enforces:**
- Only `status == "active"` products are indexed. Drafts and archived products cannot appear in results.
- Sold out means `inventory` is not null and is ≤ 0. Negative stock (13 products) counts as sold out. `null` (6 products) counts as in stock, pending the merchant's answer.
- Prices are compared in integer cents (`round(price * 100)`), so float error never breaks a boundary.
- Missing or null text fields are read as empty strings, and tag lists are joined with spaces.

**Not enforced (known data issues, measured on 2026-12-14):**
- There is no schema validation on load. A row with a missing or text `price` would crash indexing or ranking with a raw `KeyError` or `TypeError`, which the command line does not catch.
- 13 pairs of active products share a title, so results can show apparent duplicates.
- The merchant's types are inconsistent: hoodies are typed `Tees`, some `product_type` values are empty, and titles carry markers like "(NEW)".
- 53 descriptions contain HTML. This only adds noise to scoring, because descriptions never cause a match.
- Tokens are `[a-z0-9]+`, so accented letters are dropped: `café` becomes `caf`.

## 4. Workflows and business rules

### 4.1 A search from the command line

```mermaid
sequenceDiagram
    actor U as User
    participant M as main()
    participant I as info_page()
    participant L as load() / Index
    participant S as search() / search_ids()
    participant P as parse()
    participant R as expand() + rank()
    U->>M: python3 search.py words...
    M->>I: whole query
    alt store-info query
        I-->>M: "/policies/returns"
        M-->>U: "See /policies/returns" (exit 0)
    else product query
        M->>L: read catalog.json, build index
        M->>S: search(idx, query)
        S->>P: preprocess + parse
        P-->>S: Query, or ValueError
        S->>R: resolve words, match, score
        R-->>S: ranked ids
        S-->>M: products
        M-->>U: one line per product, then "N results" (exit 0)
    end
    Note over M,U: ValueError → "cannot run ..." on stderr, exit 2
```

### 4.2 Query handling

`preprocess()` first rewrites price phrases and pulls out "cheap" words. The query then takes one of two paths: a **plain** query (forgiving) or a **strict** query, meaning one that contains uppercase `AND`, uppercase `OR` or parentheses. Lowercase `and`/`or` are stopwords.

```mermaid
flowchart TD
    A[raw query] --> B{info_page match?}
    B -- yes --> B1["no products, caller shows the page"]
    B -- no --> C["preprocess: 'under 50' → price:..50<br/>drop 'cheap' words, set cheap flag"]
    C --> D{"any AND / OR / ( )?"}
    D -- yes --> S1["strict: boolean AST evaluated exactly<br/>each word still gets typo and synonym expansion"]
    S1 --> RK[rank]
    D -- no --> E[apply price ranges]
    E --> F[expand each word into a group of alternatives]
    F --> G{"query head noun found?<br/>'red shoes for women' → shoes"}
    G -- yes --> H[keep only products matching the head]
    G -- no --> I
    H --> I[count matched groups per product = cover]
    I --> K{best cover = 0?}
    K -- yes --> Z["return []"]
    K -- no --> L["need = best if fewer than 3 groups, else best − 1"]
    L --> RK
    RK --> OUT[ids sorted by cover, then score, then id]
```

### 4.3 Turning a query word into index terms

```mermaid
flowchart TD
    W[query word] --> K{"stem or word is indexed,<br/>or is a synonym key?"}
    K -- yes --> K1[that term, weight 1.0]
    K -- no --> T{"typo fixes found?"}
    T -- yes --> T1["up to 3 closest terms,<br/>weights 0.9, 0.72, 0.58"]
    T -- no --> SP{"splits into two correctly<br/>spelled known words?"}
    SP -- yes --> SP1["two groups, like the spaced query<br/>second half is the noun"]
    SP -- no --> X[unknown term: matches nothing]
    K1 --> SY[add synonyms with their weights]
    T1 --> SY
    SP1 --> SY
```

**Typo correction rules (`Index.correct`):**
- Only words of 4+ letters that are not numbers are corrected.
- The edit distance (Damerau) allowed is 1, or 2 for words of 8+ letters.
- In a word of 5 letters or fewer, swapping one letter for another is rejected (`nike`↛`bike`, `stove`↛`store`). Transpositions are allowed (`sheos`→`shoes`).
- Every candidate at the best distance is kept, up to 3, most frequent first. The other query words then pick the right one (`dog lesh` → leash).

### 4.4 Ranking (`rank`)

Products are sorted by `(cover desc, score desc, id asc)`, where `cover` is the number of query word groups the product matches.

```
score = Σ over groups of max(alternative weight × BM25(term))
        × (1 + 0.1 × ln(1 + sales_30d))     popularity nudge
        × 1.6   if the title's head noun is a query term
        × 0.3   if sold out
        × 2 / (1 + price / median price)    only for "cheap" queries
```

BM25 uses k1 = 1.2 and b = 0.75. The field weights are title 3.0, product_type 2.0, tags 1.5, vendor 1.0 and description 0.3. **Descriptions add to the score but never make a product match.**

### 4.5 Other rules

| Rule | Behaviour |
|---|---|
| Price phrases | `under`, `below`, `less than` and `undr` set a maximum; `over`, `above` and `more than` set a minimum; `between X and Y` sets both. Case-insensitive, with an optional `$`. `under50` is accepted. A price word left at the end with no amount (`red shoes under`) is dropped. Bare `max`/`min` are **not** price words (model names use them) |
| `price:lo..hi` | Both bounds are inclusive and either may be omitted, but not both. Malformed ranges raise `ValueError` |
| "cheap" | `cheap`, `cheapest`, `affordable`, `budget` and `inexpensive` are removed from the query and favour lower prices. `cheap` on its own returns the whole catalog, cheapest-weighted |
| Empty queries | No searchable words (`the`, `???`, `(the)`) raises `ValueError` |
| Store-info pages | Matched on the **whole** query after stopwords are removed (`return policy`, `sale`, `shipping`). `search_ids()` and `search()` return `[]` for them; callers show the page from `info_page()` |
| T-shirt spellings | `t-shirt`, `t shirt` and `T-Shirts` all become one token, `tshirt` |

## 5. Design decisions and trade-offs

| Decision | Why | Trade-off |
|---|---|---|
| Hand-written BM25 in the standard library, no search engine or embeddings | The catalog is about 1,100 products: the index builds in ~16 ms and all 403 logged queries run in ~92 ms. Nothing to install, easy to explain | No semantic matching, so intent queries ("gift for dad") stay weak. All tuning is manual |
| Index rebuilt on every `load()` | Simple; catalog changes show up immediately | Each command-line call pays ~16 ms. A server would build the index once |
| Plain queries forgiving, power syntax strict | Shoppers type loose phrases; power users and the tests need exact boolean meaning | Two code paths. The head-noun rule and the partial-match threshold apply only to plain queries |
| The query's head noun is required | Stops modifier-only matches such as a "large" dog bed for `large desk`, and an air duster for `air fryer` | The head is guessed from word order. Odd phrasing ("red and blue") picks the wrong word |
| Descriptions are scored, never matched | Boilerplate like "pairs well with our keyboards" caused false matches | A product whose only mention of the word is in its description is missed |
| Head-noun boost (×1.6) | Ranks couches above couch covers for `couch` | Depends on title conventions ("X with Y", "X - colour") |
| Conservative typo correction | False corrections (`nike`→bike) are worse than finding nothing | Some real one-letter typos in short words stay uncorrected |
| Run-together words behave exactly like the spaced query | Consistency: `whitechair` gives the same results as `white chair` | `sunscreen` becomes `sun screen` and shows screens |
| Sold-out products shown but ranked lower (×0.3) | Shoppers still see the product exists, and may wait for a restock | They can still reach the top when nothing in stock matches |
| Hard-coded synonyms and store-info pages | Fast to build within the challenge | The merchant can't edit them, and several entries were taken from the evaluation log (overfitting) |
| Evaluation with relevance rules instead of per-result labels | Rules keep working when the engine changes and surfaces new products | The rules are one person's judgment and need the merchant's review |

## 6. Improvements over the original search

The original engine (`baseline_search.py`) used title-only exact tokens, required every word to match, returned results in id order with no ranking, and included drafts and archived products.

| Improvement | Original behaviour | Reason |
|---|---|---|
| Ranked results (BM25 + popularity + head noun) | Product-id order | The merchant said the wanted item was "buried". `keyboard` now opens with keyboards, not covers and stands |
| Match on title, type, tags and vendor | Title only | Products the merchant tagged or typed correctly were invisible |
| Any-word matching, with the head noun required | Every word required (AND) | 17.8% of search volume returned nothing; most of those queries had one unmatched word |
| Plurals folded | `shoes` ≠ `shoe` | A common source of zero results |
| Typo correction | `keybaord` → 0 results (260 searches a month) | Misspellings were a large share of the zero-result queries |
| Synonyms (couch/sofa, tee/t-shirt, airpods → earbuds) | Exact words only | Shoppers use different words from the merchant |
| Run-together word splitting | `wirelesskeyboard` → 0 | Found in the log |
| T-shirt spellings unified | `t shirt` and `tshirt` were different | `t shirt` (350 searches) found 2 items |
| Drafts and archived hidden; sold-out demoted | Shown, unranked | 19.3% of top-5 slots were products a shopper couldn't buy |
| Natural price phrases and "cheap" | Only `price:lo..hi` | `under 50` (85 searches) found nothing |
| Store-info redirects | Product results, usually none | `return policy`-style queries have no product answer |
| Clean errors for empty and malformed queries | `IndexError` crashes on `(red` and `red AND` | Robustness |

**Results on the June 2026 log** (403 queries, 22,254 searches, weighted by volume; run `python3 eval.py`):

| Metric | Original | New |
|---|---|---|
| Relevant results in the top 5 (judged, top 50 queries = 69% of searches) | 69.2% | **93.7%** |
| Zero-result rate | 17.8% | 1.2% |
| Draft, archived or sold-out products in the top 5 | 19.3% | 2.2% |
| Top-selling buyable match in the top 3 (proxy, see section 8) | 29.3% | 50.2% |
| Average results per query | 4.2 | 18.9 |

## 7. Build, run and test

You need Python 3.9 or later. It was developed and tested on 3.15.2. There is no build step and nothing to install.

```sh
cd starter
python3 search.py red shoes                 # search; prints "id  title  $price" lines and a count
python3 search.py "lamp under 50"
python3 search.py 'red shoes under $50'     # quote it: unquoted, the shell drops "$50"
python3 search.py "(red OR blue) shirt price:20..80"
python3 search.py return policy             # prints "See /policies/returns"

python3 -m unittest -v                      # 40 tests, < 0.1 s
python3 -m unittest test_search.TestFallbackAndTypos.test_modifier_alone_never_matches

python3 eval.py                             # metrics table, old vs new
python3 eval.py --judged                    # plus a judged score per query
python3 eval.py --side 40                   # plus old vs new top 5 for the 40 biggest queries
```

Exit codes: `0` for success (including zero results and store-info redirects), `2` for a malformed query.

## 8. Testing strategy, gaps and limitations

**Strategy.** There are three layers:

| Layer | Where | What it proves |
|---|---|---|
| Unit tests on hand-built catalogs | `TestSmallIndex` (7), `TestFallbackAndTypos` (6) | Ranking and matching rules, independent of the merchant's data |
| Behaviour tests on the real catalog | `TestRealCatalog` (19), `TestPowerSyntax` (4), `TestAnalysis` (4) | Real queries keep working: typos, synonyms, price phrases, strict syntax, errors |
| Offline evaluation | `eval.py` with `queries.csv` and `judgments.csv` | The engine is better overall, weighted by real search volume |

The tests run almost every line of `search.py`. The exceptions are the command-line entry point `main()`, three error branches in the parser, and the paths for a query made only of "cheap" (`cheap`, `cheap (the)`).

**Coverage gaps:**
- `main()` is untested: exit code 2, the "See …" redirect output, the "(sold out)" marker.
- Some rules have no test: the `over` and `between` price phrases, `cheap` on its own, and strict queries with typos or synonyms. Only the couch/sofa synonym is checked.
- `eval.py` and the regexes in `judgments.csv` have no tests. Four rule bugs were found by manual audit (for example, `pen` also matched "Open-Ear").
- The real-catalog tests depend on `catalog.json` and will need updating when the catalog changes.
- No test covers malformed catalog rows. There is no validation to test.

**Evaluation caveats:**
- The judged rules are one person's judgment and still need the merchant's review.
- The top-3 proxy is circular: the ranking uses sales, and the proxy rewards the top seller. It also moves when the pool of returned products changes; the baseline's figure went from 28.6% to 29.3% for that reason alone.
- Several synonyms and price spellings (`clavier`, `chaussure`, `undr`) were taken from the same log the engine is evaluated on, so log-based numbers are optimistic.

**Known limitations** (the per-query detail is in PLAN.md):
- Products not sold, or only present as drafts, find nothing: `fan`, `ps5`, `lego`, `dyson`, `insoles`, and `camp stove` (53 searches, a draft product).
- The weakest judged queries:
  - `airpods` (0.4): the store sells no AirPods.
  - `watch` (0.6): watch bands rank in the top 5.
  - `black t shirt` (0.6): hoodies are typed `Tees`.
  - `water bottle`: a hot-water bottle ranks first.
- Intent and collection queries are weak or unsupported: `gift for dad` finds 2 products, and `new arrivals` finds 0.
- Unsupported entirely: exclusion (`keyboard -piano` searches *for* piano), accents (`bottes`, `café`), and size filtering (`size 10` only helps pick the head noun).
- Run as a long-lived service, it would need a query length limit and a bounded typo cache.

## 9. Discrepancies

These are differences between the requirements, the code, the tests and the existing documentation, found while writing this guide. D1–D4 and D11 have since been fixed; the rest are open.

| # | Where | What it said | What is true | Status |
|---|---|---|---|---|
| D1 | `REQUIREMENTS.md` | Empty template; constraints listed .NET 11, ASP.NET Core, SQLite, xUnit and "API only" | Python standard library, JSON and CSV files, a command-line tool, `unittest` | **Fixed**: filled in from the brief and the implementation |
| D2 | `CLAUDE.md` (Commands, Architecture, Tests) | Titles-only index, id-order results, no ranking, `keybaord` returns nothing, tests check brute-force title scans; the single-test example named a removed test | Multi-field BM25, ranked, typo-corrected; the tests check behaviour | **Fixed**: rewritten to match the code |
| D3 | `search.py` module docstring | "Every product field is indexed"; "words are optional" | Descriptions are scored but never matched; the head noun is **required** in plain queries | **Fixed** |
| D4 | `search.py`, `Index.__init__` | `self._fixes: dict[str, str \| None]` | It holds `list[str]` | **Fixed** |
| D5 | `baseline_search.py` docstring | Usage examples say `python3 search.py` | The file is `baseline_search.py` (inherited from the original) | Leave it, since the file is frozen, or fix the docstring only |
| D6 | PLAN.md, step 3 | "It matches if any word hits" | The head noun must match, and with 3+ word groups a product may miss at most one fewer group than the best match | Add a note to step 3 or point to the post-review notes |
| D7 | PLAN.md, step 3 | "Typo correction: edit distance 1" | Distance 1, or 2 for 8+ letters; short-word swaps rejected; up to 3 candidates kept | As D6 |
| D8 | PLAN.md, step 2 | "Index ... description ... with title weighted highest and description lowest" | True for scoring, but descriptions never cause a match (noted later in PLAN.md's progress notes) | None needed; step 2 is historical |
| D9 | PLAN.md, open decisions | "`inventory: null`: treat as in stock?" is listed as open | The code already treats `null` as in stock | Keep it open, but say what the current default is |
| D10 | `INFO_PAGES` and R7 | Store-info queries go to "the right page" | The URLs are invented placeholders; the merchant hasn't confirmed them | Confirm with the merchant |
| D11 | `search()` vs `search_ids()` | `search()` returned `[]` for store-info queries | `search_ids()` did not check, and returned 28 products for `shipping` | **Fixed**: the check moved into `search_ids()`, with a test |
| D12 | README | "`python3 -m unittest -v`" for tests of "today's matching behaviour" | The tests now describe the new behaviour; the old pinned tests were replaced, as planned | None needed; the README is the original brief |
