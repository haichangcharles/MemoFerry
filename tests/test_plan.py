import sqlite3
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from cma import Memory, WriteOp, WriterSpec

s = dict(user_id="a", thread_id="poster")
a = dict(user_id="a", allowed_threads=["poster", "finance"])


def op(action, **kwargs):
    return dict(action=action, thread="poster", **kwargs)


def execute(m, *ops):
    plan = {"operations": list(ops)}
    pre = m.preview_plan(plan, **a)
    return m.apply_plan(plan, token=pre["token"], **a)


class Plans(TestCase):
    def setUp(self):
        self.m = m = Memory(":memory:")
        self.addCleanup(m.close)
        self.first = m.upsert("red", key="color", **s)["results"][0]
        self.link = m.add({"role": "assistant", "content": "red mockup"}, **s)[
            "results"
        ][0]

    def test_plan_preview_apply_rollback_and_recover(self):
        m = self.m
        m.upsert("other", key="color", user_id="other", thread_id="poster")
        plan = {
            "operations": [
                op("RESUME_THREAD"),
                {"action": "SUPERSEDE", "key": "color", "value": "black"},
                {"action": "INVALIDATE_DEPENDENTS", "source": "color.v1"},
                {"action": "CREATE_THREAD", "topic": "finance"},
                op("DEACTIVATE_THREAD"),
            ]
        }
        before = m.export(**s)
        pre = m.preview_plan(plan, **a)
        self.assertEqual(before, m.export(**s))
        self.assertFalse(m.events(**s))
        self.assertEqual(m._store.db.execute("pragma user_version").fetchone()[0], 3)
        post = m.apply_plan(plan, token=pre["token"], **a)
        self.assertTrue(post["applied"])
        self.assertEqual(post["results"][2]["affected"], [self.link["seq"]])
        self.assertEqual(m.search("color", **s)["context"], "")
        self.assertEqual(m.get_all(**s)["results"], [])
        self.assertTrue(m.graph(user_id="a", thread_id="finance")["active"])
        self.assertFalse(m.graph(**s)["active"])
        self.assertEqual(
            m.get_all(user_id="other", thread_id="poster")["results"][0]["memory"],
            "other",
        )
        execute(m, op("RESUME_THREAD"))
        self.assertIn("black", m.search("color", key="color", **s)["context"])
        self.assertNotIn("red", str(m.events(**s)))
        receipt = post["results"][0]["event_id"]
        m.feedback(receipt, 1, **s)
        with self.assertRaises(ValueError):
            m.feedback(receipt, 1, user_id="other", thread_id="poster")
        m.delete_all(**s)
        self.assertEqual(m.events(**s), [])

    def test_deny_partial_or_tampered_plan(self):
        plan = {"operations": [op("SUPERSEDE", key="color", value="black")]}
        before = self.m.export(**s)
        with self.assertRaises(PermissionError):
            self.m.preview_plan(
                {
                    "operations": plan["operations"]
                    + [{"action": "CREATE_THREAD", "topic": "private"}]
                },
                **a,
            )
        self.assertEqual(before, self.m.export(**s))
        p = self.m.preview_plan(plan, **a)
        self.assertRaises(
            ValueError, self.m.apply_plan, plan, actor="human", token=p["token"], **a
        )
        plan["operations"][0]["value"] = "wrong"
        self.assertRaises(ValueError, self.m.apply_plan, plan, token=p["token"], **a)
        plan["operations"][0]["value"] = "black"
        self.m.upsert("human", key="color", **s)
        self.assertRaises(ValueError, self.m.apply_plan, plan, token=p["token"], **a)
        self.assertFalse(self.m.events(**s))
        self.assertRaises(
            ValueError,
            self.m.preview_plan,
            {"operations": [op("DEACTIVATE_THREAD", user_id="b")]},
            **a,
        )

    def test_graph_transitive_retire_and_delete(self):
        m = self.m
        for key in ("draft", "final", "ref"):
            m.add(key, key=key, **s)
        execute(
            m,
            op("LINK", source="color.v1", target="draft.v1"),
            op("LINK", source="draft.v1", target="final.v1"),
            op("LINK", source="color.v1", target="ref.v1", kind="reference"),
        )
        self.assertRaises(
            ValueError, execute, m, op("LINK", source="final.v1", target="color.v1")
        )
        m.upsert("new independent draft", key="draft", **s)
        execute(m, op("INVALIDATE_DEPENDENTS", source="color.v1"))
        self.assertEqual(
            {r["key"] for r in m.get_all(**s)["results"]}, {"color", "draft", "ref"}
        )
        snap = m.export(**s)
        with Memory(":memory:") as restored:
            restored.restore(snap, **s)
            self.assertEqual(restored.export(**s), snap)
            self.assertEqual(restored.graph(**s), m.graph(**s))
        m.delete(self.first["id"], **s)
        self.assertEqual([r["key"] for r in m.export(**s)["records"]], ["ref"])
        self.assertEqual(m.graph(**s)["edges"], [])

    def test_ttl_all_revisions_and_deletion(self):
        with patch("time.time", return_value=100):
            self.m.upsert("black", key="color", ttl=5, **s)
            self.m.add("unrelated", key="another", **s)
            execute(self.m, op("LINK", source="color.v2", target="another.v1"))
        with patch("time.time", return_value=105):
            self.assertEqual(
                "", self.m.search("red", as_of=self.first["seq"], **s)["context"]
            )
            self.assertIsNone(self.m.get(self.first["id"], **s))
            self.assertFalse(self.m.export(**s)["records"])
        with self.assertRaises(ValueError):
            self.m.add("bad ttl", ttl=-1, **s)

    def test_retire_expire_and_reactivate(self):
        m = self.m
        w = WriterSpec(
            "retire", "v1", lambda q: (WriteOp("color", "", 1, action="retire"),), 1
        )
        m.register_writer(w)
        m.write("retire", writer="retire", **s)
        self.assertFalse(m.get_all(**s)["results"])
        execute(m, op("REACTIVATE", source="color.v1"))
        self.assertTrue(m.get_all(**s)["results"])
        execute(
            m, op("EXPIRE_AT", source="color.v1", expires_at="2020-01-01T00:00:00Z")
        )
        self.assertEqual(m.purge_expired(**s), 2)

    def test_external_planner_snapshot(self):
        def planner(text, threads):
            self.assertEqual(set(threads), {"poster", "finance"})
            self.assertEqual(len(threads["poster"]["records"]), 2)
            self.m.add("concurrent", **s)
            return {"operations": [op("DEACTIVATE_THREAD")]}

        self.assertRaises(ValueError, self.m.propose_plan, "x", planner=planner, **a)

    def test_missing_lifecycle_table_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.db"
            with Memory(path) as m:
                m.add("private", **s, ttl=60)
            with sqlite3.connect(path) as db:
                db.execute("DROP TABLE cma_states")
            db.close()
            with self.assertRaisesRegex(ValueError, "missing required"):
                Memory(path)

    def test_managed_schema_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "m.db"
            with Memory(path) as m:
                m.add("secret", key="color", **s)
                execute(m, op("DEACTIVATE_THREAD"))
                m.rebuild_index()
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 4)
            db.close()
            with Memory(path) as m:
                self.assertFalse(m.search("secret", **s)["context"])
