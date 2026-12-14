# Store Search

You are joining the team that owns search for an online store. Search works, in
the sense that it returns things. Nobody would call it good.

## What you get

`starter/` is the system as it runs today. It is Python 3 with no dependencies.

- `catalog.json` is the store's catalog as of 30 June 2026: about 1,100
  products, one per line. Each has `id`, `title`, `product_type`, `vendor`,
  `tags`, `description`, `price`, `inventory` (units in stock; `null` when the
  merchant doesn't track stock for that product), `sales_30d` (units sold in
  the last 30 days), `status` (`active`, `draft` or `archived`) and
  `created_at`. It is the merchant's data, entered by several people and
  vendors over a few years. Nobody has cleaned it.
- `search.py` is the search engine. It builds an inverted index over product
  titles and supports boolean queries (`steel keyboard`, `steel OR keyboard`,
  parentheses) and a price filter (`price:20..80`). Results come back in
  product-id order. Nothing is ranked.
- `test_search.py` holds the tests for today's matching behaviour.
- `queries.csv` is the storefront search log for June 2026: every query that
  was searched at least five times, lowercased, with how often it was searched
  and how many results it returns today.

From `starter/`:

```
python3 search.py red shoes
python3 -m unittest -v
```

## The ask

The merchant wrote to support:

> Customers keep telling me search is useless. Half the time it finds nothing,
> and when it does find something, the thing they want is buried. I don't know
> how search works and I don't want to. I just want customers to find what
> they're looking for.

Make search good for this store.

Nobody has labelled which results are right for which query, and there is no
click data. Part of the job is deciding what "good" means for this merchant
and showing that your version is better than today's. Your evidence can be
tests, metrics, a judged query set, a side-by-side, or anything else you would
trust.

Your interviewer can answer for the merchant. Ask them what you would ask the
merchant.

You can change anything: the index, the query language, the data model, the
output. You can add dependencies if you can say why they are worth it. Use
whatever tools and coding agents you normally use.

## What to bring to the end of the session

- Working code we can run.
- How you decided what "good" means, and the evidence that you got there.
- The trade-offs you made, what your version still gets wrong, and what you
  would do next.

Expect the requirements to change during the session.
