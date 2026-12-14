"""Tests for today's matching behaviour. Run: python3 -m unittest -v"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from search import load, search, tokenize

IDX = load()
ALL = sorted(IDX.products.values(), key=lambda p: p["id"])


def ids(q):
    return [p["id"] for p in search(IDX, q)]


def brute(pred):
    """Scan every product; pred gets the set of title tokens and the product."""
    return [p["id"] for p in ALL if pred(set(tokenize(p["title"])), p)]


class TestSearch(unittest.TestCase):
    def test_single_term(self):
        self.assertEqual(ids("keyboard"), brute(lambda t, p: "keyboard" in t))
        self.assertTrue(ids("keyboard"))

    def test_and(self):
        self.assertEqual(ids("steel keyboard"), brute(lambda t, p: {"steel", "keyboard"} <= t))

    def test_or_and_precedence(self):
        self.assertEqual(ids("steel keyboard OR lamp"),
                         brute(lambda t, p: {"steel", "keyboard"} <= t or "lamp" in t))

    def test_parentheses(self):
        self.assertEqual(ids("(red OR blue) shirt"),
                         brute(lambda t, p: ("red" in t or "blue" in t) and "shirt" in t))

    def test_price(self):
        self.assertEqual(ids("keyboard price:40..200"),
                         brute(lambda t, p: "keyboard" in t and 40 <= p["price"] <= 200))

    def test_open_ended_price(self):
        self.assertEqual(ids("keyboard price:..50"), brute(lambda t, p: "keyboard" in t and p["price"] <= 50))

    def test_punctuation_splits_into_terms(self):
        self.assertEqual(ids("psr-e373"), brute(lambda t, p: {"psr", "e373"} <= t))

    def test_unknown_word_matches_nothing(self):
        self.assertEqual(ids("keybaord"), [])

    def test_empty_query_is_an_error(self):
        with self.assertRaises(ValueError):
            search(IDX, "")


if __name__ == "__main__":
    unittest.main()
