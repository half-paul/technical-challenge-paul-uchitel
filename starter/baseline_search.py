"""FROZEN copy of the original search engine, used by eval.py as the baseline. Do not edit.

An inverted index over product titles, boolean queries, and a price filter.
Matching is exact on lowercase tokens. Results come back in product-id order:
there is no ranking.

  python3 search.py "keyboard"
  python3 search.py "steel keyboard"              # implicit AND
  python3 search.py "steel OR keyboard"
  python3 search.py "(red OR blue) shirt price:20..80"
"""
from __future__ import annotations

import json
import os
import re
import sys
from bisect import bisect_left, bisect_right
from dataclasses import dataclass

HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


class Index:
    def __init__(self, products: list[dict]):
        self.products = {p["id"]: p for p in products}
        self.postings: dict[str, list[int]] = {}
        for p in sorted(products, key=lambda p: p["id"]):
            for tok in set(tokenize(p["title"])):
                self.postings.setdefault(tok, []).append(p["id"])
        self.by_price = sorted((round(p["price"] * 100), p["id"]) for p in products)
        self.price_keys = [c for c, _ in self.by_price]

    def term(self, tok: str) -> list[int]:
        return self.postings.get(tok, [])

    def price_range(self, lo: int | None, hi: int | None) -> list[int]:
        i = 0 if lo is None else bisect_left(self.price_keys, lo)
        j = len(self.by_price) if hi is None else bisect_right(self.price_keys, hi)
        return sorted(pid for _, pid in self.by_price[i:j])


def intersect(a: list[int], b: list[int]) -> list[int]:
    if len(a) > len(b):
        a, b = b, a
    out, j = [], 0
    for x in a:
        j = bisect_left(b, x, j)
        if j == len(b):
            break
        if b[j] == x:
            out.append(x)
    return out


def union(a: list[int], b: list[int]) -> list[int]:
    return sorted(set(a) | set(b))


# --- query language ---------------------------------------------------------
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


QTOK = re.compile(r"\(|\)|[^\s()]+")
RANGE_RE = re.compile(r"^price:\$?([\d.]*)\.\.\$?([\d.]*)$")


def parse(query: str):
    toks = QTOK.findall(query)
    pos = 0

    def peek():
        return toks[pos] if pos < len(toks) else None

    def take():
        nonlocal pos
        pos += 1
        return toks[pos - 1]

    def parse_or():
        kids = [parse_and()]
        while peek() == "OR":
            take()
            kids.append(parse_and())
        return kids[0] if len(kids) == 1 else Op("OR", kids)

    def parse_and():
        kids = [parse_atom()]
        while peek() is not None and peek() not in (")", "OR"):
            if peek() == "AND":
                take()
            kids.append(parse_atom())
        return kids[0] if len(kids) == 1 else Op("AND", kids)

    def parse_atom():
        t = take()
        if t == "(":
            node = parse_or()
            if take() != ")":
                raise ValueError("expected )")
            return node
        m = RANGE_RE.match(t)
        if m:
            lo, hi = (round(float(x) * 100) if x else None for x in m.groups())
            return Range(lo, hi)
        sub = tokenize(t)
        if not sub:
            raise ValueError(f"bad term {t!r}")
        return Term(sub[0]) if len(sub) == 1 else Op("AND", [Term(s) for s in sub])

    if not toks:
        raise ValueError("empty query")
    node = parse_or()
    if pos != len(toks):
        raise ValueError(f"unexpected {toks[pos]!r}")
    return node


def evaluate(node, idx: Index) -> list[int]:
    if isinstance(node, Term):
        return idx.term(node.tok)
    if isinstance(node, Range):
        return idx.price_range(node.lo, node.hi)
    lists = sorted((evaluate(k, idx) for k in node.kids), key=len)
    acc = lists[0]
    for other in lists[1:]:
        acc = intersect(acc, other) if node.op == "AND" else union(acc, other)
    return acc


def load(path: str = os.path.join(HERE, "catalog.json")) -> Index:
    with open(path, encoding="utf-8") as f:
        return Index(json.load(f))


def search(idx: Index, query: str) -> list[dict]:
    return [idx.products[i] for i in evaluate(parse(query), idx)]


def main(argv: list[str]) -> int:
    query = " ".join(argv)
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
