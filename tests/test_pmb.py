"""No PMB dependency is needed for the SDK tests."""

import json
import subprocess
import sys
import unittest
from importlib.metadata import entry_points

from memoferry.pmb import rank


def example():
    history = [
        {"scope": "a", "seq": i, "id": f"item{i}", "role": "user", "text": text}
        for i, text in enumerate(
            ("My destination is Paris.", "My destination is now Lyon."), 1
        )
    ]
    return dict(
        scope="a", question="What is my destination?", budget=500, history=history
    )


class PersonalBenchmark(unittest.TestCase):
    def test_revision_identity_and_cutoff(self):
        request = example()
        self.assertEqual(rank(request), ["item2"])
        request["question"] = "What was my original destination?"
        self.assertEqual(rank(request), ["item1"])
        request["history"].pop()
        request["question"] = "What is my destination?"
        self.assertEqual(rank(request), ["item1"])
        request["history"] = []
        self.assertEqual(rank(request), [])

    def test_reject_mixed_scope_and_duplicate_ids(self):
        for field, value in (
            ("scope", "b"),
            ("id", "item1"),
            ("seq", 1),
            ("role", "system"),
        ):
            request = example()
            request["history"][1][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                rank(request)

    def test_entry_point_and_stdio(self):
        entries = list(entry_points(group="pmb.retrievers", name="memoferry"))
        self.assertEqual(len(entries), 1)
        request = example()
        request["history"][-1]["id"] = "版本二"
        expected = entries[0].load()(request)
        out = subprocess.run(
            [sys.executable, "-m", "memoferry.pmb"],
            input=json.dumps(request),
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertEqual(json.loads(out.stdout), {"ids": expected})
        self.assertEqual(expected, ["版本二"])
