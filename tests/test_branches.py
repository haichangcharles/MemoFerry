import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cma import branches as b, trials
from cma.studio import Studio


class Branches(unittest.TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.path = Path(base.name)
        self.s = Studio(self.path)
        self.addCleanup(self.s.close)
        self.main = self.s._default
        self.db = self.s._routes[self.main].client

    def review(self):
        return b.inspect(self.s, self.s._default)["review_id"]

    def edit(self, key, value):
        return b.run(
            self.s,
            "edit",
            source=self.s._default,
            review_id=self.review(),
            key=key,
            value=value,
        )

    def fork(self):
        return b.fork(self.s, self.s._default, self.review(), "Prototype")["default"]

    def test_conflict_recheck_and_restore(self):
        s = self.s
        self.edit("color", "red")
        fork = self.fork()
        self.edit("color", "black")
        self.edit("paper", "A3")
        s.select(self.main)
        self.edit("color", "blue")
        s.select(fork)
        plan = b.diff(s, fork)
        self.assertEqual([r["kind"] for r in plan["rows"]], ["conflict", "branch"])
        with self.assertRaises(ValueError):
            b.merge(s, fork, plan["review_id"], "new", {"paper": "branch"})
        self.db.upsert("ink", user_id="local", key="material")
        choices = {"paper": "branch", "color": "parent"}
        with self.assertRaises(ValueError):
            b.merge(s, fork, plan["review_id"], "new", choices)
        merged = b.merge(s, fork, b.diff(s, fork)["review_id"], "final", choices)[
            "default"
        ]
        self.assertEqual(
            [v["value"] for v in b.inspect(s, merged)["facts"]], ["blue", "ink", "A3"]
        )
        self.assertEqual(len(b.inspect(s, merged)["facts"]), 3)
        s.close()
        with Studio(self.path) as other:
            self.assertEqual(other._default, merged)
            other.select(fork)
            prev = b.restore(
                other, fork, b.inspect(other, fork)["review_id"], "recovered"
            )["default"]
            self.assertEqual(b.inspect(other, prev)["facts"][0]["value"], "red")
            other.select(fork)
            self.assertEqual(b.inspect(other, fork)["facts"][0]["value"], "black")
            other.migrate("rollback", source=fork)
            self.assertEqual(b.inspect(other, self.main)["facts"][0]["value"], "blue")

    def test_scope_history_protected_and_tamper(self):
        s = self.s
        self.db.upsert("private", key="secret", user_id="another")
        for i in range(130):
            self.db.upsert(str(i), key="counter", user_id="local")
        self.db.upsert(
            "sensitive", key="policy", user_id="local", metadata={"owner": "x"}
        )
        self.db.upsert("ephemeral", key="soon", user_id="local", ttl=600)
        self.db.add("hello", user_id="local")
        for key in ["policy", "soon"]:
            with self.assertRaises(ValueError):
                self.edit(key, "forged")
        before = b.snapshot(s, self.main)
        fork = self.fork()
        self.assertNotIn("private", b.snapshot(s, fork))
        self.assertEqual(b.history(before), b.history(b.snapshot(s, fork)))
        self.assertEqual(b.inspect(s, fork)["revisions"], 133)
        self.assertEqual(len(b.inspect(s, fork)["facts"]), 1)
        base = trials._location(s, fork.split("/")[0]) / "base.json"
        self.assertEqual(base.stat().st_mode & 0o077, 0)
        base.write_text(before + " ")
        with self.assertRaises(ValueError):
            b.restore(s, fork, self.review(), "bad")
        self.assertEqual(len(s._trials), 1)

    def test_revision_history_and_dependency_guard(self):
        s = self.s
        self.edit("color", "red")
        self.edit("color", "black")
        h = b.run(
            s, "revisions", source=self.main, review_id=self.review(), key="color"
        )
        self.assertEqual([x["value"] for x in h["versions"]], ["red", "black"])
        self.edit("draft", "new poster")
        fork = self.fork()
        self.edit("color", "navy")
        auth = dict(user_id="local", allowed_threads=["default"])
        plan = dict(
            operations=[
                dict(
                    action="LINK",
                    source="color.v2",
                    target="draft.v1",
                    thread="default",
                )
            ]
        )
        preview = self.db.preview_plan(plan, **auth)
        self.db.apply_plan(plan, token=preview["token"], **auth)
        review = b.diff(s, fork)
        self.assertTrue(
            any(
                v["kind"] == "protected" and v["key"] == "color" for v in review["rows"]
            )
        )
        with self.assertRaises(ValueError):
            b.merge(s, fork, review["review_id"], "unsafe", {"color": "branch"})

    def test_staging_cleanup_and_no_resurrection(self):
        s = self.s
        fact = self.edit("poster", "old")["facts"][0]
        old = self.review()
        self.edit("other", "moved")
        with self.assertRaises(ValueError):
            b.edit(s, self.main, old, "poster", "stale")
        with patch.object(s, "_save", side_effect=OSError):
            with self.assertRaises(OSError):
                self.fork()
        self.assertFalse(list(self.path.glob("trials/*/trial-*")))
        fork = self.fork()
        self.edit("poster", "new")
        self.db.delete(fact["id"], user_id="local")
        plan = b.diff(s, fork)
        self.assertEqual(plan["rows"], [dict(key="poster", kind="protected")])
        with self.assertRaises(ValueError):
            b.merge(s, fork, plan["review_id"], "bad", {"poster": "branch"})
