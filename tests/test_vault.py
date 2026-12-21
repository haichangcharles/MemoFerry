from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cma import branches, vault, trials, services
from cma.studio import Studio


class History(unittest.TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.path = Path(base.name)
        self.s = Studio(self.path)
        self.addCleanup(self.s.close)
        self.main = self.s._default
        self.db = self.s._routes[self.main].client

    def restore(self, item, target):
        s = self.s
        plan = vault.run(s, "preview", target=target, item=item)
        return vault.run(
            s, "apply", target=target, item=item, review_id=plan["review_id"]
        )["default"]

    def test_blocks_time_travel_and_integrity(self):
        s = self.s
        self.db.upsert("private", key="outside", user_id="other")
        for i in range(130):
            self.db.upsert("design " + str(i), key="color", user_id="local")
        a = vault.save(s, self.main, "before")
        b = vault.save(s, self.main, "again")
        self.assertEqual(a["blocks"], b["blocks"])
        self.assertGreaterEqual(b["blocks"], 130)
        self.db.upsert("black", key="color", user_id="local")
        c = vault.save(s, self.main, "after")
        self.assertEqual(c["blocks"], a["blocks"] + 1)
        self.assertNotIn("private", vault.load(s, c["item"]))
        plan = vault.plan(s, a["item"], "cma")[0]
        self.assertEqual(plan["revisions"], 130)
        trial = self.restore(a["item"], "cma")
        self.assertEqual(branches.inspect(s, trial)["facts"][0]["value"], "design 129")
        self.assertEqual(trials.rollback(s, trial)["default"], self.main)
        self.assertEqual(branches.inspect(s, self.main)["facts"][0]["value"], "black")
        with self.assertRaises(ValueError):
            vault.apply(s, c["item"], "cma", plan["review_id"])
        with vault.db(s) as con:
            con.execute("UPDATE blocks SET value='{}'")
        with self.assertRaises(ValueError):
            vault.load(s, c["item"])

    def test_staged_index_large_readback_and_restart(self):
        s = self.s
        s.configure("otter", {})
        s.select(self.main)
        for i in range(130):
            s.add("Atlas note " + str(i))
        self.db.upsert("old value", key="color", user_id="local")
        self.db.upsert("black", key="color", user_id="local")
        self.db.add("restricted", user_id="local", metadata={"privacy": "private"})
        item = vault.save(s, self.main, "archive")["item"]
        report, texts, raw = vault.plan(s, item, "otter")
        self.assertEqual(report["indexed"], 131)
        self.assertNotIn("old value", texts)
        self.assertNotIn("restricted", texts)
        self.assertIn("old value", raw)
        with patch.object(s, "_save", side_effect=OSError):
            with self.assertRaises(OSError):
                self.restore(item, "otter")
        self.assertEqual(s._default, self.main)
        trial = self.restore(item, "otter")
        with self.assertRaises(PermissionError):
            s.add("unexpected write")
        s.close()
        with Studio(self.path) as reopened:
            self.assertEqual(reopened._default, trial)
            self.assertIn("black", str(reopened.search("black")))
            self.assertEqual(raw, vault.load(reopened, item))
            self.assertEqual(trials.rollback(reopened, trial)["default"], self.main)

    def test_unconfirmed_journal_fail_closed(self):
        s = self.s
        ticket = vault.begin(s, "everos", "Atlas original")
        with (
            patch.object(s, "_owned", {"everos": (None, 0)}),
            patch.object(s, "_default", "everos/native"),
        ):
            with self.assertRaises(ValueError):
                vault._snapshot(s, s._default)
            vault.confirm(s, ticket, {"results": [{"id": "a", "status": "extracted"}]})
            raw = vault._snapshot(s, s._default)
            self.assertIn("Atlas original", raw)
            self.assertIn("extracted", raw)

    def test_cross_scope_and_invalid_model(self):
        s = self.s
        s.add("private")
        item = vault.save(s, self.main, "a")["item"]
        with Studio(self.path, user_id="other") as other:
            self.assertFalse(vault.catalog(other)["commits"])
            with self.assertRaises((ValueError, TypeError)):
                vault.load(other, item)
        for url in [
            "http://example.com/v1",
            "http://127.0.0.1:0/v1",
            "http://127.0.0.1:99999/v1",
            "http://127.0.0.1:2/v1?x",
        ]:
            with self.assertRaises(ValueError):
                services.validate(url, "test")
        with self.assertRaises(ValueError):
            s.deploy("../../", "http://127.0.0.1:10/v1", "model")
        self.assertEqual(s._default, self.main)

    def test_merge_siblings(self):
        s = self.s
        self.db.upsert("red", key="color", user_id="local")

        def make(value):
            s.select(self.main)
            route = branches.fork(
                s, self.main, branches.inspect(s, self.main)["review_id"], value
            )["default"]
            s._routes[route].client.upsert(value, user_id="local", key="color")
            return route

        a, b = make("blue"), make("black")
        review = branches.diff(s, b, a)
        self.assertEqual(review["rows"][0]["kind"], "conflict")
        c = branches.merge(s, b, review["review_id"], "chosen", {"color": "branch"}, a)[
            "default"
        ]
        self.assertEqual(branches.inspect(s, c)["facts"][0]["value"], "black")
        s.select(a)
        self.assertEqual(branches.inspect(s, a)["facts"][0]["value"], "blue")

    def test_event_graph_round_trip_across_search_engine(self):
        s = self.s
        s.configure("otter", {})
        s.select(self.main)
        kw = dict(user_id="local", thread_id="default")
        grant = dict(user_id="local", allowed_threads=["default"])
        self.db.upsert("red", key="color", **kw)
        self.db.add("drawing", key="draft", **kw)
        self.db.add("Atlas brief", **kw)
        plan = {
            "operations": [
                dict(
                    action="LINK",
                    source="color.v1",
                    target="draft.v1",
                    thread="default",
                ),
                dict(action="SUPERSEDE", key="color", value="black", thread="default"),
                dict(
                    action="INVALIDATE_DEPENDENTS", source="color.v1", thread="default"
                ),
            ]
        }
        self.db.apply_plan(
            plan, token=self.db.preview_plan(plan, **grant)["token"], **grant
        )
        self.db.feedback(self.db.events(**kw)[0]["id"], 1, **kw)
        point = vault.save(s, self.main, "before move")["item"]
        trial = self.restore(point, "otter")
        self.assertEqual(s._trials[trial.split("/")[0]]["checkpoint"], point)
        self.assertNotIn("drawing", str(s.search("drawing")["results"]))
        self.assertIn("Atlas brief", str(s.search("Atlas")["results"]))
        back = self.restore(point, "cma")
        db = s._routes[back].client
        self.assertEqual(db.graph(**kw), self.db.graph(**kw))
        self.assertEqual(db.events(**kw), self.db.events(**kw))
        self.assertEqual(vault.load(s, point), branches.snapshot(s, back))

    def test_paginate_native_inventory_and_reject_drift(self):
        from cma import projection

        calls = []

        def page(port, bank, suffix):
            calls.append(suffix)
            i = "2" if "cursor=next" in suffix else "1"
            return dict(
                total=2, items=[dict(id=i)], next_cursor="next" if i == "1" else None
            )

        with (
            patch.object(projection, "_request", side_effect=page),
            patch.object(
                projection,
                "_fetch",
                return_value=dict(updated_at="when", original_text="Atlas"),
            ),
        ):
            self.assertEqual([r[0] for r in projection._pages(1, "bank")], ["1", "2"])
            self.assertEqual(len(calls), 2)
        with (
            patch.object(
                projection,
                "_request",
                return_value=dict(total=2, items=[dict(id="1")], next_cursor="more"),
            ),
            patch.object(
                projection,
                "_fetch",
                return_value=dict(updated_at="when", original_text="Atlas"),
            ),
        ):
            with self.assertRaises(ValueError):
                list(projection._pages(1, "bank"))
