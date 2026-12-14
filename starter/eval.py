"""Compare the baseline engine with the current one on the June 2026 search log.

There are no relevance labels and no click data, so the metrics are proxies:

  zero_rate     share of search volume (queries weighted by searches_last_30d)
                that gets no answer: no products and no store-info page.
  best_in_top3  share of search volume where the "best" product sits in the
                top 3. Best = the active, in-stock product with the most
                sales_30d among everything either engine returned for that
                query. Rewards ranking popular, buyable matches first.
                Known bias: the top seller is often an accessory ("Keyboard
                Cleaning Gel" for "keyboard"), so this undercounts rankings
                that put the product itself first. Read with --side.
  bad_in_top5   share of top-5 slots taken by draft/archived or sold-out
                products, weighted by volume.

  python3 eval.py            # metrics
  python3 eval.py --side 40  # plus old-vs-new top 5 for the 40 biggest queries
"""
from __future__ import annotations

import csv
import os
import sys

import baseline_search as old
import search as new

HERE = os.path.dirname(os.path.abspath(__file__))


def load_queries() -> list[tuple[str, int]]:
    with open(os.path.join(HERE, "queries.csv"), encoding="utf-8") as f:
        return [(r["query"], int(r["searches_last_30d"])) for r in csv.DictReader(f)]


def run(mod, idx, query: str) -> list[dict]:
    try:
        return mod.search(idx, query)
    except ValueError:
        return []


def info(mod, query: str) -> str | None:
    fn = getattr(mod, "info_page", None)
    return fn(query) if fn else None


def is_bad(p: dict) -> bool:
    sold_out = p["inventory"] is not None and p["inventory"] <= 0
    return p["status"] != "active" or sold_out


def is_buyable(p: dict) -> bool:
    return not is_bad(p)


def main(argv: list[str]) -> int:
    side = int(argv[argv.index("--side") + 1]) if "--side" in argv else 0
    queries = load_queries()
    total = sum(w for _, w in queries)
    o_idx, n_idx = old.load(), new.load()

    stats = {name: {"zero": 0.0, "best": 0.0, "bad": 0.0, "slots": 0.0, "count": 0}
             for name in ("baseline", "new")}
    rows = []
    for q, w in queries:
        res = {"baseline": run(old, o_idx, q), "new": run(new, n_idx, q)}
        inf = {"baseline": info(old, q), "new": info(new, q)}
        pool = {p["id"]: p for r in res.values() for p in r if is_buyable(p)}
        best_id = max(pool.values(), key=lambda p: p["sales_30d"])["id"] if pool else None
        for name, r in res.items():
            s = stats[name]
            s["count"] += len(r)
            if not r and not inf[name]:
                s["zero"] += w
            if best_id is not None and best_id in [p["id"] for p in r[:3]]:
                s["best"] += w
            top = r[:5]
            s["bad"] += w * sum(is_bad(p) for p in top)
            s["slots"] += w * len(top)
        rows.append((q, w, res, inf))

    print(f"{len(queries)} queries, {total} searches\n")
    print(f"{'metric':<16}{'baseline':>10}{'new':>10}")
    for label, fn in [
        ("zero_rate", lambda s: s["zero"] / total),
        ("best_in_top3", lambda s: s["best"] / total),
        ("bad_in_top5", lambda s: s["bad"] / s["slots"] if s["slots"] else 0.0),
    ]:
        print(f"{label:<16}{fn(stats['baseline']):>10.1%}{fn(stats['new']):>10.1%}")
    print(f"{'avg_results':<16}{stats['baseline']['count'] / len(queries):>10.1f}"
          f"{stats['new']['count'] / len(queries):>10.1f}")

    for q, w, res, inf in sorted(rows, key=lambda r: -r[1])[:side]:
        print(f"\n== {q!r} ({w} searches)")
        for name in ("baseline", "new"):
            if inf[name]:
                print(f"  {name:<9} -> info: {inf[name]}")
                continue
            r = res[name]
            print(f"  {name:<9} {len(r)} results")
            for p in r[:5]:
                flag = " [BAD]" if is_bad(p) else ""
                print(f"     {p['sales_30d']:>5}  {p['title'][:70]}{flag}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
