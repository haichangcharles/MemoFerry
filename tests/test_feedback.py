import tempfile
import unittest
from pathlib import Path

from cma import Memory, MemoryRouter
from cma.studio import Studio


class FeedbackTest(unittest.TestCase):
    def test_learning_does_not_bypass_constraints(self):
        with Memory(":memory:") as m:
            r = MemoryRouter({"a": m, "b": m, "c": m})
            params = dict(
                offers={
                    "a": dict(quality=0.75, cost_usd=0),
                    "b": dict(quality=0.7, cost_usd=0),
                    "c": dict(quality=0.99, cost_usd=0.30),
                },
                learn=True,
                max_cost_usd=0.01,
            )
            u = r.bind(user_id="one", auto=params)
            other = r.bind(user_id="two", auto=params)
            first = u.search("query", engine="auto")["routing"]
            self.assertEqual(first["engine"], "a")
            self.assertRaises(ValueError, other.feedback, first["id"], True)
            u.feedback(first["id"], False)
            self.assertRaises(ValueError, u.feedback, first["id"], True)
            next_hit = u.search("query", engine="auto")["routing"]
            self.assertEqual(next_hit["engine"], "b")
            self.assertEqual(next_hit["candidates"][1]["rated"], 1)
            self.assertNotIn("c", u.usage())
            self.assertEqual(other.rank_routes()[0]["engine"], "a")
            static = r.bind(user_id="one", auto={**params, "learn": False})
            self.assertRaises(
                ValueError,
                static.feedback,
                static.search("query", engine="auto")["routing"]["id"],
                False,
            )
            self.assertRaises(ValueError, u.feedback, "x", 1)

    def test_restart_and_new_connection(self):
        with tempfile.TemporaryDirectory() as d:
            with Studio(d) as s:
                s.configure("otter", {})
                hit = s.search("private-query", engine="auto")["routing"]
                self.assertEqual(hit["engine"], "otter/cma")
                s.feedback(hit["id"], False)
                self.assertEqual(
                    s.search("private-query", engine="auto")["routing"]["engine"],
                    "otter/native",
                )
            with Studio(d) as s:
                self.assertEqual(s.rank_routes()[0]["engine"], "otter/native")
                self.assertNotIn(
                    "private-query", next(Path(d).glob("*.json")).read_text()
                )
                stale = s.search("q", engine="auto")["routing"]["id"]
                s.configure("otter", {})
                self.assertRaises(ValueError, s.feedback, stale, True)
                self.assertEqual(s.rank_routes()[0]["rated"], 0)
                s.select("cma/local")
                self.assertFalse(s.catalog()["auto_search"])
