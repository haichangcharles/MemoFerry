import unittest
from datetime import date

from cma import Turn, project
from cma.events import resolve


class ContextTests(unittest.TestCase):
    def setUp(self):
        stamp = "2024/03/01 (Fri) 10:00"
        self.history = {
            "a": Turn("a", "Leo", "Did you finish the poster?", stamp, 1, 1),
            "b": Turn("b", "Mia", "I finished the poster yesterday.", stamp, 1, 2),
            "c": Turn("c", "Mia", "I bought 3 markers.", stamp, 2, 1),
        }

    def test_temporal(self):
        source = self.history.copy()
        r = project("When did Mia finish the poster?", self.history, ["a", "c"])
        self.assertEqual(r.links, [["a", "b"]])
        self.assertEqual(r.events[0]["event"], "29 February 2024")
        self.assertEqual(r.events[0]["phrase"], "yesterday")
        self.assertEqual(self.history, source)

    def test_neighbor_in_different_session(self):
        self.history["b"] = self.history["b"]._replace(session=3)
        r = project("Did Mia finish the poster?", self.history, ["a", "c"])
        self.assertEqual(r.links, [])
        self.assertEqual(r.route, "r6")

    def test_closed_pool(self):
        del self.history["b"]
        r = project("When did Mia finish the poster?", self.history, ["a", "c"])
        self.assertFalse(r.events)
        self.assertIn("I bought 3 markers.", r.context)

    def test_composite_quantity_preserves_order(self):
        seed = ["a", "b", "c"]
        r = project("How many pens and markers did Mia buy?", self.history, seed)
        self.assertEqual(r.route, "r0")
        self.assertEqual(r.ranked_ids, seed)

    def test_packing(self):
        # A deterministic test counter, independent of the research tokenizer.
        r = project(
            "How many markers did Mia buy?",
            self.history,
            ["c"],
            count_tokens=lambda text: len(text.encode()),
        )
        self.assertEqual(r.route, "r7")
        key, start, end = r.spans[0]
        self.assertIn(self.history[key].text[start:end], r.context)

    def test_missing_tokenizer(self):
        with self.assertRaisesRegex(ValueError, "count_tokens"):
            project("How many markers did Mia buy?", self.history, ["c"])

    def test_invalid_seed(self):
        for seed in ([], ["a", "a"], ["missing"]):
            with self.assertRaises(ValueError):
                project("What happened?", self.history, seed)

    def test_prior_year(self):
        self.assertEqual(
            resolve("December 12th", date(2024, 3, 1), "I returned."),
            date(2023, 12, 12),
        )


if __name__ == "__main__":
    unittest.main()
