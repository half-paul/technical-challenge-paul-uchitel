"""Store search.

Ranked retrieval over active products. Products match on title, product_type,
tags and vendor; descriptions only add to the score. Scoring is BM25 with
per-field weights, nudged by recent sales and a boost when the title's main
noun is a query word, with sold-out products pushed down.

Plain queries are forgiving: the query's main noun ("red shoes for women" ->
shoes) must match, other words are optional (products matching more of them
rank first). Plurals are folded, common synonyms, typos and run-together words
are handled, and phrases like "under 50" or "cheap" become price constraints.
Store-info queries ("return policy", "warranty") return no products: callers
show the page from info_page() instead.

Power syntax still works and is strict: AND, OR, parentheses, price:lo..hi.

  python3 search.py "keyboard"
  python3 search.py "red shoes under 100"
  python3 search.py "(red OR blue) shirt price:20..80"
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN_RE = re.compile(r"[a-z0-9]+")

# --- text analysis ----------------------------------------------------------
FIELD_WEIGHTS = {"title": 3.0, "product_type": 2.0, "tags": 1.5, "vendor": 1.0, "description": 0.3}
# Descriptions are full of boilerplate ("pairs well with our keyboards"), so they
# add to a product's score but never make it match on their own.
MATCH_FIELDS = ("title", "product_type", "tags", "vendor")
K1, B = 1.2, 0.75

# Spellings that must become one token before tokenizing ("t-shirt", "t shirt").
COMPOUNDS = [(re.compile(r"\bt[\s-]?shirts?\b", re.I), "tshirt")]

# Stemmed query term -> [(stemmed alternative, weight)]. Applied at query time only.
SYNONYMS: dict[str, list[tuple[str, float]]] = {
    "couch": [("sofa", 0.9)],
    "sofa": [("couch", 0.9)],
    "tee": [("tshirt", 0.9)],
    "tshirt": [("tee", 0.9)],
    "sneaker": [("shoe", 0.7)],
    "trainer": [("shoe", 0.7), ("sneaker", 0.8)],
    "airpod": [("earbud", 0.8)],
    "earphone": [("earbud", 0.8)],
    "earbud": [("earphone", 0.8)],
    "dad": [("father", 0.9)],
    "father": [("dad", 0.9)],
    "mom": [("mother", 0.9)],
    "mother": [("mom", 0.9)],
    "him": [("men", 0.6)],
    "her": [("women", 0.6)],
    "clavier": [("keyboard", 0.9)],
    "chaussure": [("shoe", 0.9)],
    "mug": [("cup", 0.7)],
    "cup": [("mug", 0.7), ("tumbler", 0.6)],
}

STOPWORDS = {"a", "an", "the", "for", "with", "of", "to", "in", "on", "and", "or", "my",
             "who", "has", "everything", "best", "good", "top", "some", "that", "is"}

CHEAP_WORDS = {"cheap", "cheapest", "affordable", "budget", "inexpensive"}

# No bare "max"/"min": model names use them ("iPhone 15 Pro Max 14").
PRICE_PHRASES = [
    (re.compile(r"\b(?:under|below|less than|undr)\s*\$?(\d+(?:\.\d+)?)\b", re.I), lambda m: f"price:..{m[1]}"),
    (re.compile(r"\b(?:over|above|more than)\s*\$?(\d+(?:\.\d+)?)\b", re.I), lambda m: f"price:{m[1]}.."),
    (re.compile(r"\bbetween\s*\$?(\d+(?:\.\d+)?)\s*(?:and|-)\s*\$?(\d+(?:\.\d+)?)\b", re.I),
     lambda m: f"price:{m[1]}..{m[2]}"),
]
# A price word left at the end with no amount ("red shoes under", e.g. when an
# unquoted "$50" was eaten by the shell) is dropped, not searched for.
DANGLING_PRICE = re.compile(r"\s*\b(?:under|below|less than|undr|over|above|more than|between)\s*\$?\s*$", re.I)

# Store-info queries: the whole query (stopwords removed) must be one of these.
INFO_PAGES = {
    "return policy": "/policies/returns", "returns": "/policies/returns", "return": "/policies/returns",
    "refund": "/policies/returns", "refund policy": "/policies/returns",
    "warranty": "/policies/warranty",
    "shipping": "/policies/shipping", "shipping policy": "/policies/shipping",
    "size chart": "/pages/size-chart", "size guide": "/pages/size-chart",
    "contact": "/pages/contact", "contact us": "/pages/contact", "store hours": "/pages/contact",
    "order status": "/account/orders", "track my order": "/account/orders", "track order": "/account/orders",
    "gift card balance": "/pages/gift-card-balance",
    "coupon": "/pages/promotions", "discount code": "/pages/promotions",
    "sale": "/pages/promotions", "clearance": "/pages/promotions",
}


def tokenize(text: str) -> list[str]:
    text = text.lower()
    for pat, repl in COMPOUNDS:
        text = pat.sub(repl, text)
    return TOKEN_RE.findall(text)


def stem(tok: str) -> str:
    """Fold plurals only. Deliberately light: over-stemming hurts product names."""
    if len(tok) <= 3 or tok.isdigit():
        return tok
    if tok.endswith("ies") and len(tok) > 4:
        return tok[:-3] + "y"
    if len(tok) > 4 and tok.endswith(("sses", "ches", "shes", "xes")):
        return tok[:-2]
    if tok.endswith("s") and not tok.endswith(("ss", "us", "is")):
        return tok[:-1]
    return tok


def analyze(text: str) -> list[str]:
    return [stem(t) for t in tokenize(text)]


HEAD_SPLIT = re.compile(r"\s+-\s+|[,(/|]|\s+(?:with|for|and|in|by)\s+", re.I)
HEAD_BOOST = 1.6


def head_term(title: str) -> str | None:
    """The noun a title is about: last word before any modifier clause.

    "Corner Couch with Storage - Sand" -> couch; "Couch Cover, Navy" -> cover.
    Lets "couch" rank couches above couch covers.
    """
    words = [w for w in analyze(HEAD_SPLIT.split(title, maxsplit=1)[0]) if not w.isdigit()]
    return words[-1] if words else None


# Queries also put sizes after the noun: "shoes size 10".
QUERY_HEAD_SPLIT = re.compile(HEAD_SPLIT.pattern + r"|\s+size\b", re.I)


def query_head(text: str) -> str | None:
    """The noun a plain query asks for, as a query token.

    "red shoes for women" -> shoes; "shoes size 10" -> shoes; "large desk" -> desk.
    """
    segment = QUERY_HEAD_SPLIT.split(text, maxsplit=1)[0]
    words = [t for w in segment.split() if not w.lower().startswith("price:")
             for t in tokenize(w) if t not in STOPWORDS and not t.isdigit()]
    return words[-1] if words else None


def damerau(a: str, b: str, cap: int) -> int:
    """Optimal-string-alignment distance, giving up early once it exceeds cap."""
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = a[i - 1] != b[j - 1]
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > cap:
            return cap + 1
        prev2, prev = prev, cur
    return prev[-1]


# --- index -------------------------------------------------------------------
class Index:
    def __init__(self, products: list[dict]):
        live = [p for p in products if p.get("status") == "active"]
        self.products = {p["id"]: p for p in live}
        self.fields: dict[int, dict[str, Counter]] = {}
        self.heads = {p["id"]: head_term(p["title"]) for p in live}
        self.postings: dict[str, set[int]] = {}
        lengths = {f: 0 for f in FIELD_WEIGHTS}
        raw_df: Counter = Counter()
        for p in live:
            per = {f: Counter(analyze(self._text(p, f))) for f in FIELD_WEIGHTS}
            self.fields[p["id"]] = per
            for f, c in per.items():
                lengths[f] += sum(c.values())
                if f not in MATCH_FIELDS:
                    continue
                for t in c:
                    self.postings.setdefault(t, set()).add(p["id"])
                raw_df.update(set(tokenize(self._text(p, f))))
        n = max(len(live), 1)
        self.avglen = {f: max(lengths[f] / n, 1.0) for f in FIELD_WEIGHTS}
        self.idf = {t: math.log(1 + (n - len(d) + 0.5) / (len(d) + 0.5)) for t, d in self.postings.items()}
        self.all_ids = set(self.products)
        # Typos are corrected against surface words ("shes" -> "shoes"), then stemmed.
        self._vocab = [(t, df) for t, df in raw_df.items() if len(t) >= 3 and not t.isdigit()]
        self._fixes: dict[str, list[str]] = {}

    @staticmethod
    def _text(p: dict, f: str) -> str:
        v = p.get(f) or ""
        return " ".join(v) if isinstance(v, list) else str(v)

    def term(self, tok: str) -> set[int]:
        return self.postings.get(tok, set())

    def price_range(self, lo: int | None, hi: int | None) -> set[int]:
        return {i for i, p in self.products.items()
                if (lo is None or round(p["price"] * 100) >= lo) and (hi is None or round(p["price"] * 100) <= hi)}

    def bm25(self, pid: int, tok: str) -> float:
        idf = self.idf.get(tok)
        if idf is None:
            return 0.0
        score = 0.0
        for f, w in FIELD_WEIGHTS.items():
            c = self.fields[pid][f]
            tf = c.get(tok, 0)
            if tf:
                norm = 1 - B + B * sum(c.values()) / self.avglen[f]
                score += w * tf * (K1 + 1) / (tf + K1 * norm)
        return idf * score

    def correct(self, tok: str) -> list[str]:
        """Closest known terms for an unknown word, most common first.

        Edit distance 1, or 2 for words of 8+ letters. Every term
        at the best distance is kept ("lesh" -> leash, mesh) so the other query
        words decide; at most MAX_FIXES of them.
        """
        if tok in self._fixes:
            return self._fixes[tok]
        found: list[tuple[int, int, str]] = []
        if len(tok) >= 4 and not tok.isdigit():
            # Distance 2 on shorter words mostly finds other words: printer -> planter.
            cap = 1 if len(tok) < 8 else 2
            for term, df in self._vocab:
                d = damerau(tok, term, cap)
                if d <= cap and _plausible_fix(tok, term):
                    found.append((d, -df, term))
        best_d = min((d for d, _, _ in found), default=None)
        fixes: list[str] = []
        for d, _, term in sorted(found):
            if d == best_d and stem(term) not in fixes:
                fixes.append(stem(term))
        self._fixes[tok] = fixes[:MAX_FIXES]
        return self._fixes[tok]

    def known(self, raw: str) -> str | None:
        """The indexed term for a correctly spelled word, or None."""
        s = stem(raw)
        if s in self.postings or s in SYNONYMS:
            return s
        return raw if raw in self.postings else None

    def split(self, tok: str) -> list[str] | None:
        """Split a run-together word ("wirelesskeyboard") into two known terms.

        Both halves must be spelled right, so "sunscreen" doesn't become
        "sun" + "green". The result then behaves like the spaced query.
        """
        best = None
        for i in range(2, len(tok) - 1):
            left, right = self.known(tok[:i]), self.known(tok[i:])
            if left and right:
                df = len(self.term(left)) + len(self.term(right))
                if best is None or df > best[0]:
                    best = (df, [left, right])
        return best[1] if best else None

    def resolve_word(self, raw: str) -> list[str]:
        """Map a raw query token to indexed terms: itself, or typo fixes. Empty if hopeless."""
        term = self.known(raw)
        return [term] if term else self.correct(raw)


MAX_FIXES = 3


def _plausible_fix(tok: str, term: str) -> bool:
    """Reject corrections that usually change the meaning instead of fixing a typo.

    Swapping one letter of a short word makes a different word: nike/bike,
    stove/store. Transposed letters (sheos/shoes) are still fixed.
    """
    return not (len(tok) <= 5 and len(term) == len(tok) and sorted(tok) != sorted(term))


# --- query language ----------------------------------------------------------
@dataclass
class Term:
    tok: str


@dataclass
class Range:
    lo: int | None  # cents, inclusive
    hi: int | None


@dataclass
class Op:
    op: str  # "AND" | "OR"
    kids: list


@dataclass
class Query:
    node: object | None          # None when only filters/phrases remained
    strict: bool                  # explicit AND/OR/parentheses were used
    cheap: bool = False
    ranges: list[Range] = field(default_factory=list)
    head: str | None = None      # plain queries: the token naming what is wanted


QTOK = re.compile(r"\(|\)|[^\s()]+")
RANGE_RE = re.compile(r"^price:\$?(\d*\.?\d*)\.\.\$?(\d*\.?\d*)$")


def preprocess(query: str) -> tuple[str, bool]:
    """Rewrite natural price phrases into price: filters and pull out 'cheap'."""
    q = query.strip()
    for pat, repl in COMPOUNDS:
        q = pat.sub(repl, q)
    q = re.sub(r"\b(under|below|undr)(\d)", r"\1 \2", q, flags=re.I)  # "under50"
    for pat, repl in PRICE_PHRASES:
        q = pat.sub(repl, q)
    q = DANGLING_PRICE.sub("", q)
    words = q.split()
    cheap = any(w.lower() in CHEAP_WORDS for w in words)
    return " ".join(w for w in words if w.lower() not in CHEAP_WORDS), cheap


def parse(query: str) -> Query:
    text, cheap = preprocess(query)
    toks = QTOK.findall(text)
    if not toks and not cheap:
        raise ValueError("empty query")
    pos = 0
    strict = any(t in ("AND", "OR", "(", ")") for t in toks)

    def peek():
        return toks[pos] if pos < len(toks) else None

    def take():
        nonlocal pos
        if pos >= len(toks):
            raise ValueError("query ends too early")
        pos += 1
        return toks[pos - 1]

    def parse_or():
        kids = [parse_and()]
        while peek() == "OR":
            take()
            kids.append(parse_and())
        kids = [k for k in kids if k is not None]
        if not kids:
            return None
        return kids[0] if len(kids) == 1 else Op("OR", kids)

    def parse_and():
        kids = [parse_atom()]
        while peek() is not None and peek() not in (")", "OR"):
            if peek() == "AND":
                take()
            kids.append(parse_atom())
        kids = [k for k in kids if k is not None]
        if not kids:
            return None
        return kids[0] if len(kids) == 1 else Op("AND", kids)

    def parse_atom():
        t = take()
        if t == "(":
            node = parse_or()
            if take() != ")":
                raise ValueError("expected )")
            return node
        if t in (")", "AND", "OR"):
            raise ValueError(f"unexpected {t!r}")
        m = RANGE_RE.match(t)
        if m:
            try:
                lo, hi = (round(float(x) * 100) if x else None for x in m.groups())
            except ValueError:
                raise ValueError(f"bad price range {t!r}") from None
            if lo is None and hi is None:
                raise ValueError(f"bad price range {t!r}: give at least one bound")
            return Range(lo, hi)
        if t.lower().startswith("price:"):
            raise ValueError(f"bad price range {t!r}: use price:lo..hi")
        sub = [s for s in tokenize(t) if s not in STOPWORDS]
        if not sub:
            return None
        return Term(sub[0]) if len(sub) == 1 else Op("AND", [Term(s) for s in sub])

    node = parse_or() if toks else None
    if pos != len(toks):
        raise ValueError(f"unexpected {toks[pos]!r}")
    if node is None and not cheap:
        raise ValueError("no searchable words in query")
    if not strict:
        ranges = [n for n in _flatten(node) if isinstance(n, Range)]
        terms = [n for n in _flatten(node) if isinstance(n, Term)]
        node = Op("AND", terms) if terms else None
        return Query(node, False, cheap, ranges, query_head(text))
    return Query(node, True, cheap)


def _flatten(node) -> list:
    if node is None:
        return []
    if isinstance(node, Op):
        return [x for k in node.kids for x in _flatten(k)]
    return [node]


# --- evaluation --------------------------------------------------------------
Group = list[tuple[str, float]]  # alternatives for one query word: (term, weight)


def expand(idx: Index, raw: str) -> list[Group]:
    """One query word -> groups of alternative indexed terms (usually one group)."""
    terms = idx.resolve_word(raw)
    if not terms:
        parts = idx.split(raw)
        return [_alts(p) for p in parts] if parts else [[(stem(raw), 1.0)]]
    exact = terms[0] in (stem(raw), raw)
    merged: dict[str, float] = {}
    for i, term in enumerate(terms):
        # Typo fixes weigh a little less, and less again after the most common one.
        weight = 1.0 if exact else 0.9 * 0.8 ** i
        for t, w in _alts(term):
            merged[t] = max(merged.get(t, 0.0), w * weight)
    return [list(merged.items())]


def _alts(term: str) -> Group:
    return [(term, 1.0)] + SYNONYMS.get(term, [])


def group_docs(idx: Index, g: Group) -> set[int]:
    return set().union(*(idx.term(t) for t, _ in g))


def group_score(idx: Index, pid: int, g: Group) -> float:
    return max(w * idx.bm25(pid, t) for t, w in g)


def strict_eval(node, idx: Index, groups: list[Group]) -> set[int]:
    if node is None:
        return set(idx.all_ids)
    if isinstance(node, Term):
        gs = expand(idx, node.tok)
        groups.extend(gs)
        return set.intersection(*(group_docs(idx, g) for g in gs))
    if isinstance(node, Range):
        return idx.price_range(node.lo, node.hi)
    sets = [strict_eval(k, idx, groups) for k in node.kids]
    return set.intersection(*sets) if node.op == "AND" else set.union(*sets)


def info_page(query: str) -> str | None:
    words = [w for w in tokenize(query) if w not in STOPWORDS]
    return INFO_PAGES.get(" ".join(words))


def rank(idx: Index, ids: set[int], groups: list[Group], cheap: bool) -> list[int]:
    prices = sorted(idx.products[i]["price"] for i in ids) or [1.0]
    median = prices[len(prices) // 2]

    def key(pid: int) -> tuple[int, float]:
        p = idx.products[pid]
        cover = sum(1 for g in groups if any(pid in idx.term(t) for t, _ in g))
        rel = sum(group_score(idx, pid, g) for g in groups) if groups else 1.0
        score = rel * (1 + 0.1 * math.log1p(p["sales_30d"] or 0))
        if any(idx.heads[pid] == t for g in groups for t, _ in g):
            score *= HEAD_BOOST
        if p["inventory"] is not None and p["inventory"] <= 0:
            score *= 0.3
        if cheap:
            score *= 2 / (1 + p["price"] / median)
        return cover, score

    keyed = {pid: key(pid) for pid in ids}
    return sorted(ids, key=lambda pid: (-keyed[pid][0], -keyed[pid][1], pid))


def search_ids(idx: Index, query: str) -> list[int]:
    """Ranked product ids. Store-info queries return none: call info_page() for those."""
    if info_page(query):
        return []
    q = parse(query)
    groups: list[Group] = []
    if q.strict:
        ids = strict_eval(q.node, idx, groups)
        return rank(idx, ids, groups, q.cheap)

    ids = set(idx.all_ids)
    for r in q.ranges:
        ids &= idx.price_range(r.lo, r.hi)
    words = q.node.kids if q.node else []
    head_groups: list[Group] = []
    for w in words:
        gs = expand(idx, w.tok)
        groups.extend(gs)
        if w.tok == q.head and not head_groups:
            head_groups = gs[-1:]  # a split word's noun is its second half: white|chair
    if not groups:
        return rank(idx, ids, groups, q.cheap)
    # The main noun is required: "large desk" never falls back to a large dog bed,
    # and "air fryer" finds nothing rather than an air duster.
    if head_groups:
        ids &= group_docs(idx, head_groups[0])

    covers = {pid: sum(1 for g in groups if pid in group_docs(idx, g)) for pid in ids}
    best = max(covers.values(), default=0)
    if best == 0:
        return []
    # Every word is optional, but don't drift far: with 3+ words allow one missing.
    need = best if len(groups) < 3 else max(1, best - 1)
    return rank(idx, {pid for pid, c in covers.items() if c >= need}, groups, q.cheap)


def load(path: str = os.path.join(HERE, "catalog.json")) -> Index:
    with open(path, encoding="utf-8") as f:
        return Index(json.load(f))


def search(idx: Index, query: str) -> list[dict]:
    """Products for a query, best first. See search_ids()."""
    return [idx.products[i] for i in search_ids(idx, query)]


def main(argv: list[str]) -> int:
    query = " ".join(argv)
    page = info_page(query)
    if page:
        print(f"See {page}")
        return 0
    try:
        results = search(load(), query)
    except ValueError as e:
        print(f"cannot run {query!r}: {e}", file=sys.stderr)
        return 2
    for p in results:
        stock = "  (sold out)" if p["inventory"] is not None and p["inventory"] <= 0 else ""
        print(f"{p['id']:>6}  {p['title']}  ${p['price']:.2f}{stock}")
    print(f"{len(results)} results")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
