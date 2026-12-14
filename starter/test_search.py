"""Tests for search behaviour. Run: python3 -m unittest -v"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from search import Index, head_term, info_page, load, parse, search, search_ids, stem, tokenize

IDX = load()


def ids(q):
    return [p["id"] for p in search(IDX, q)]


def titles(q, n=None):
    return [p["title"] for p in search(IDX, q)[:n]]


def product(pid, title, **kw):
    base = {"id": pid, "title": title, "product_type": "", "vendor": "", "tags": [], "description": "",
            "price": 10.0, "inventory": 5, "sales_30d": 0, "status": "active", "created_at": "2026-01-01"}
    return base | kw


class TestAnalysis(unittest.TestCase):
    def test_plurals_fold(self):
        self.assertEqual(stem("shoes"), "shoe")
        self.assertEqual(stem("cases"), "case")
        self.assertEqual(stem("glasses"), "glass")
        self.assertEqual(stem("batteries"), "battery")
        self.assertEqual(stem("dress"), "dress")

    def test_t_shirt_spellings_are_one_token(self):
        for s in ("t-shirt", "t shirt", "T-Shirts", "tshirt"):
            self.assertEqual(tokenize(s), ["tshirt"], s)

    def test_title_head_skips_numbers(self):
        self.assertEqual(head_term("Gift Card $10"), "card")
        self.assertEqual(head_term("Corner Couch with Storage - Sand"), "couch")

    def test_query_head(self):
        for q, head in [("large desk", "desk"), ("red shoes for women", "shoes"),
                        ("shoes size 10", "shoes"), ("lamp under 100", "lamp"),
                        ("keyboard for ipad", "keyboard"), ("under 50", None)]:
            self.assertEqual(parse(q).head, head, q)


class TestSmallIndex(unittest.TestCase):
    """Behaviour on a hand-built catalog, independent of the merchant's data."""

    def setUp(self):
        self.idx = Index([
            product(1, "Red Running Shoes", sales_30d=10),
            product(2, "Red Shoe Laces", sales_30d=500),
            product(3, "Blue Running Shoes", sales_30d=10),
            product(4, "Red Running Shoes - Archived", status="archived"),
            product(5, "Red Running Shoes - Old Stock", inventory=0, sales_30d=10),
            product(6, "Door Mat", description="Pairs well with our running shoes."),
            product(7, "Trail Sneakers", tags=["shoes", "red"]),
        ])

    def run_q(self, q):
        return [p["id"] for p in search(self.idx, q)]

    def test_inactive_products_are_hidden(self):
        self.assertNotIn(4, self.run_q("red shoes"))

    def test_sold_out_ranks_below_in_stock_twin(self):
        r = self.run_q("red running shoes")
        self.assertLess(r.index(1), r.index(5))

    def test_product_beats_accessory_for_its_name(self):
        self.assertEqual(self.run_q("red shoes")[0], 1)

    def test_tags_match(self):
        self.assertIn(7, self.run_q("red shoes"))

    def test_description_alone_does_not_match(self):
        self.assertNotIn(6, self.run_q("running shoes"))

    def test_partial_match_when_nothing_matches_everything(self):
        self.assertEqual(self.run_q("green laces"), [2])

    def test_full_matches_only_when_they_exist(self):
        self.assertNotIn(3, self.run_q("red shoes"))


class TestFallbackAndTypos(unittest.TestCase):
    """Partial matches must keep the noun; typo fixes must not invent products."""

    def setUp(self):
        self.idx = Index([
            product(1, "Calming Dog Bed - Large", tags=["large"], sales_30d=900),
            product(2, "Writing Desk"),
            product(3, "Gift Card $10", sales_30d=900),
            product(4, "Running Shoes"),
            product(5, "Leather Wallet"),
            product(6, "Wall Clock"),
            product(7, "Wall Shelf"),
            product(8, "Balance Bike"),
        ])

    def run_q(self, q):
        return [p["id"] for p in search(self.idx, q)]

    def test_modifier_alone_never_matches(self):
        self.assertEqual(self.run_q("large desk"), [2])

    def test_number_does_not_outrank_noun(self):
        self.assertEqual(self.run_q("shoes size 10"), [4])

    def test_missing_noun_means_no_results(self):
        self.assertEqual(self.run_q("large fryer"), [])

    def test_equally_close_fixes_let_other_words_decide(self):
        # "wallt" is one letter from both "wall" (more common) and "wallet".
        self.assertEqual(self.run_q("leather wallt")[0], 5)

    def test_short_word_is_not_swapped_for_another_word(self):
        self.assertEqual(self.run_q("nike"), [])

    def test_transposed_short_word_is_fixed(self):
        self.assertEqual(self.run_q("bkie"), [8])


class TestRealCatalog(unittest.TestCase):
    def test_typos_are_corrected(self):
        for typo in ("keybaord", "keybooard", "keybaoord", "couhc"):
            self.assertTrue(ids(typo), typo)
        self.assertEqual(ids("keybaord")[:5], ids("keyboard")[:5])

    def test_run_together_words_split(self):
        self.assertEqual(ids("wirelesskeyboard")[:5], ids("wireless keyboard")[:5])

    def test_synonyms(self):
        self.assertTrue(any("Sofa" in t for t in titles("couch", 10)))

    def test_phone_case_finds_device_cases(self):
        self.assertGreater(len(ids("phone case")), 50)

    def test_keyboard_top_results_are_keyboards(self):
        top = search(IDX, "keyboard")[:5]
        self.assertEqual(len(top), 5)
        for p in top:
            self.assertEqual(IDX.heads[p["id"]], "keyboard", p["title"])

    def test_partial_matches_keep_the_noun(self):
        for q, noun in [("large desk", "desk"), ("black keycaps", "keycap"), ("shoes size 10", "shoe")]:
            top = search(IDX, q)[:5]
            self.assertTrue(top, q)
            for p in top:
                self.assertIn(noun, p["title"].lower(), q)

    def test_products_the_store_does_not_sell_find_nothing(self):
        # camp stove: the only one is a draft.
        for q in ("nike", "printer", "air fryer", "camp stove"):
            self.assertEqual(ids(q), [], q)

    def test_typo_with_context(self):
        self.assertIn("Leash", titles("dog lesh", 1)[0])

    def test_run_together_word_equals_spaced(self):
        self.assertEqual(ids("whitechair"), ids("white chair"))

    def test_price_phrase(self):
        r = search(IDX, "lamp under 100")
        self.assertTrue(r)
        self.assertTrue(all(p["price"] <= 100 for p in r))

    def test_price_phrase_attached_number(self):
        self.assertEqual(ids("under50"), ids("under 50"))

    def test_capitalised_queries_match_lowercase(self):
        self.assertEqual(ids("Lamp Under 50"), ids("lamp under 50"))
        self.assertEqual(ids("T Shirt"), ids("t shirt"))

    def test_price_phrase_with_dollar_sign(self):
        r = search(IDX, "red shoes under $50")
        self.assertTrue(r)
        self.assertTrue(all(p["price"] <= 50 for p in r))
        self.assertEqual(ids("red shoes under $50"), ids("red shoes under 50"))

    def test_dangling_price_word_is_ignored(self):
        # An unquoted "$50" in a shell disappears, leaving "under" at the end.
        self.assertEqual(ids("red shoes under"), ids("red shoes"))
        self.assertEqual(ids("lamp below $"), ids("lamp"))

    def test_max_and_min_are_not_price_words(self):
        r = search(IDX, "iphone 15 pro max 14")
        self.assertTrue(any(p["price"] > 14 for p in r))

    def test_cheap_prefers_lower_prices(self):
        plain, cheap = search(IDX, "headphones")[:5], search(IDX, "cheap headphones")[:5]
        self.assertLess(sum(p["price"] for p in cheap), sum(p["price"] for p in plain))

    def test_info_queries(self):
        self.assertEqual(info_page("return policy"), "/policies/returns")
        self.assertEqual(info_page("warranty"), "/policies/warranty")
        self.assertEqual(info_page("sale"), "/pages/promotions")
        self.assertIsNone(info_page("keyboard"))

    def test_info_queries_return_no_products(self):
        for q in ("shipping", "sale", "return policy"):
            self.assertEqual(ids(q), [], q)
            self.assertEqual(search_ids(IDX, q), [], q)

    def test_no_inactive_products_anywhere(self):
        self.assertTrue(all(p["status"] == "active" for p in IDX.products.values()))


class TestPowerSyntax(unittest.TestCase):
    def test_and_is_strict(self):
        r = search(IDX, "steel AND keyboard")
        self.assertTrue(r)
        for p in r:
            text = " ".join([p["title"], p["product_type"], " ".join(p["tags"])]).lower()
            self.assertIn("steel", text)
            self.assertIn("keyboard", text)

    def test_or_unions(self):
        both = set(ids("lamp OR couch"))
        self.assertTrue(set(ids("lamp AND lamp")) <= both)
        self.assertTrue(set(ids("couch AND couch")) <= both)

    def test_parentheses_and_price(self):
        r = search(IDX, "(red OR blue) shirt price:20..80")
        self.assertTrue(r)
        self.assertTrue(all(20 <= p["price"] <= 80 for p in r))

    def test_malformed_queries_raise_value_error(self):
        for q in ("", "(red", "red AND", "price:1.2.3..5", "price:50", ")",
                  "the", "???", "(the)", "price:.."):
            with self.assertRaises(ValueError, msg=q):
                search(IDX, q)


if __name__ == "__main__":
    unittest.main()
