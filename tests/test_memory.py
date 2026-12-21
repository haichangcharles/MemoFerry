import json
import unittest
from dataclasses import asdict
from importlib.resources import files

from cma import Turn, project_memory


def size(text):
    return len(text.encode("utf-8"))


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.history = {
            "v1": Turn(
                "v1", "user", "My poster color is red.", "2024/03/01 (Fri) 10:00", 1, 0
            ),
            "other": Turn(
                "other",
                "assistant",
                "Blue might work for the other project.",
                "2024/03/01 (Fri) 10:02",
                1,
                1,
            ),
            "v2": Turn(
                "v2",
                "user",
                "My poster color is now black.",
                "2024/03/03 (Sun) 10:00",
                2,
                0,
            ),
        }

    def view(self, q="What is my current poster color?", **kwargs):
        return project_memory(
            q, self.history, list(self.history), count_tokens=size, **kwargs
        )

    def test_revision_does_not_mutate_history(self):
        before = self.history.copy()
        current = self.view(policy="r33")
        self.assertEqual(current.active_version, "v2")
        self.assertEqual(current.inactive_versions, ("v1",))
        self.assertEqual(current.trace["decision"]["reason"], "linked")
        self.assertIn("black", current.context)
        self.assertNotIn("red", current.context)
        self.assertNotIn("Blue", current.context)
        previous = self.view("What was my previous poster color?", policy="r33")
        self.assertEqual(previous.active_version, "v1")
        self.assertIn("red", previous.context)
        self.assertNotIn("black", previous.context)
        self.assertEqual(self.history, before)
        self.assertEqual(self.view(policy="r33"), current)

    def test_same_day_conflict_keeps_both(self):
        self.history["v2"] = self.history["v2"]._replace(
            recorded="2024/03/01 (Fri) 11:05"
        )
        result = self.view()
        self.assertIsNone(result.active_version)
        self.assertIn("red", result.context)
        self.assertIn("black", result.context)

    def test_preserve_speaker_boundary(self):
        self.history["v2"] = self.history["v2"]._replace(speaker="assistant")
        self.assertIsNone(self.view().active_version)

    def test_all_modes_enforce_cap_and_serialize(self):
        for policy in ("r26", "r29", "r30", "r31", "r32", "r33"):
            for limit in (1, 39, 448):
                with self.subTest(policy=policy, limit=limit):
                    result = self.view(policy=policy, budget=limit)
                    self.assertLessEqual(result.token_count, limit)
                    self.assertEqual(result.token_count, size(result.context))
                    json.dumps(asdict(result), allow_nan=False)

    def test_no_cross_session_link(self):
        db = {
            "q": Turn(
                "q", "Leo", "Did you finish the poster?", "2025/01/01 (Wed) 12:00", 0, 1
            ),
            "a": Turn(
                "a",
                "Mia",
                "I finished the poster yesterday.",
                "2025/01/02 (Thu) 12:00",
                1,
                2,
            ),
        }
        result = project_memory(
            "When did Mia finish the poster?",
            db,
            ["q"],
            policy="r33",
            count_tokens=size,
        )
        self.assertFalse(result.trace["links"])
        self.assertIn("1 January 2025", result.context)

    def test_closed_pool(self):
        del self.history["v1"]
        view = self.view(policy="r33")
        self.assertNotIn("v1", dict(view.ranking))
        self.assertNotIn("red", view.context)
        self.assertEqual(view.inactive_versions, ())

    def test_budget_validation(self):
        for budget in (0, 449, -1, 1.2, True):
            with self.assertRaises(ValueError):
                self.view(budget=budget)
        with self.assertRaises(ValueError):
            self.view(policy="typo")
        with self.assertRaises(ValueError):
            self.view(budget=3, truncate=lambda t, n: "bad")
        with self.assertRaises(ValueError):
            self.view(budget=3, truncate=lambda t, n: t)
        with self.assertRaises(ValueError):
            project_memory("What?", self.history, ["v1"], count_tokens=lambda t: -1)

    def test_ranking_is_deterministic(self):
        result = self.view()
        self.assertEqual(result.policy, "r26")
        self.assertEqual(set(dict(result.ranking)), set(self.history))
        ps = [p for k, p in result.ranking]
        self.assertEqual(ps, sorted(ps, reverse=True))
        self.assertTrue(all(0 <= p <= 1 for p in ps))
        self.assertEqual(self.view().ranking, result.ranking)

    def test_forest_is_installed(self):
        forest = json.loads(
            files("cma").joinpath("ranker.json").read_text(encoding="utf8")
        )
        self.assertEqual(len(forest["trees"]), 72)

    def test_reader_cut_keeps_the_fixed_candidate_pool(self):
        long_view = self.view(budget=448)
        short_view = self.view(budget=23, packing_budget=448)
        self.assertEqual(
            long_view.trace["span_candidates"], short_view.trace["span_candidates"]
        )
        self.assertTrue(long_view.context.startswith(short_view.context))
        self.assertLessEqual(short_view.token_count, 23)
        with self.assertRaises(ValueError):
            self.view(packing_budget=-1)

    def test_missing_and_duplicate_ids(self):
        for ids in ([], ["nope"], ["v1", "v1"]):
            with self.assertRaises(ValueError):
                project_memory("Why?", self.history, ids, count_tokens=size)
        self.history["v1"] = self.history["v1"]._replace(session=2, position=0)
        with self.assertRaises(ValueError):
            self.view()

    def test_oversized_message_uses_literal_prefix(self):
        text = "海報 " * 1300
        self.history = {"a": Turn("a", "user", text, "2024/03/01 (Fri) 10:00", 1, 0)}
        view = self.view(budget=45)
        self.assertTrue(("user: " + text).startswith(view.context))
        self.assertLessEqual(size(view.context), 45)


if __name__ == "__main__":
    unittest.main()
