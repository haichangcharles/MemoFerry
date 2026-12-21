import asyncio
import concurrent.futures
import importlib.util
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from cma import Memory, project_memory
from cma._store import APP_ID, CREATE

A = {"user_id": "alice", "thread_id": "main"}
B = {"user_id": "bob", "thread_id": "main"}
C = {"user_id": "alice", "thread_id": "draft"}


class ClientTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "store.sqlite"
        self.m = Memory(self.path)
        self.addCleanup(self.m.close)

    def test_dependent_assistant_acknowledgement(self):
        m = self.m
        a, b = m.add(
            [
                {"role": "user", "content": "My poster color is red."},
                {"role": "assistant", "content": "I will use red for your poster."},
            ],
            **A,
        )["results"]
        self.assertEqual(b["source_seq"], a["seq"])
        m.add("My poster color is now black.", **A)
        self.assertNotIn("red", m.search("poster", **A)["context"])
        self.assertIn("black", m.search("poster", **A)["context"])
        self.assertFalse(m.search("red", **A)["results"])
        self.assertEqual(len(m.search("red", as_of=b["seq"], **A)["results"]), 2)
        self.assertEqual(len(m.get_all(**A)["results"]), 1)
        with Memory(":memory:") as other:
            other.restore(m.export(**A), **A)
            self.assertFalse(other.search("red", **A)["results"])
            self.assertTrue(other.delete(a["id"], **A))
            self.assertEqual(other.export(**A)["records"], [])

    def test_general_updates(self):
        for text in (
            "My home city is Boston.",
            "My home city is now Chicago.",
            "我的收货地址是北京",
            "我的收货地址改为上海",
        ):
            self.m.add(text, **A)
        self.assertEqual(len(self.m.get_all(**A)["results"]), 2)
        self.assertNotIn("Boston", self.m.search("home city", **A)["context"])
        self.assertIn("Chicago", self.m.search("home city", **A)["context"])
        self.assertIn("北京", self.m.search("之前的收货地址", **A)["context"])
        self.assertNotIn("北京", self.m.search("收货地址", **A)["context"])

    def test_whole_store_backup(self):
        self.m.add("private cat", **A)
        self.m.add("dog", **B)
        backup = self.m.backup(self.path.with_name("before.sqlite"))
        with self.assertRaises(FileExistsError):
            self.m.backup(backup)
        self.m.delete_all(**B)
        with Memory(backup, policy="r26") as prior:
            self.assertEqual(prior.export(**A), self.m.export(**A))
            self.assertEqual(prior.get_all(**B)["results"][0]["memory"], "dog")
            self.assertFalse(self.m.get_all(**B)["results"])

    def test_cli_roundtrip(self):
        import subprocess
        import sys

        def cmd(db, *args, body=None):
            return json.loads(
                subprocess.check_output(
                    [
                        sys.executable,
                        "-m",
                        "cma",
                        "--storage",
                        str(db),
                        "--user",
                        "test",
                        *args,
                    ],
                    input=body,
                    text=True,
                )
            )

        a = cmd(self.path, "add", "-", "--key", "work.city", body="Shanghai")
        mid = a["results"][0]["id"]
        cmd(self.path, "update", mid, "Beijing", "--expected-revision", "1")
        result = cmd(self.path, "search", "city", "--explain")
        self.assertNotIn("Shanghai", str(result))
        self.assertIn("Beijing", result["context"])
        dest = self.path.with_name("cli.db")
        self.assertEqual(
            cmd(dest, "restore", body=json.dumps(cmd(self.path, "export"))), 2
        )
        self.assertEqual(len(cmd(dest, "history", mid)), 2)
        self.assertTrue(cmd(dest, "delete", mid))
        self.assertEqual(cmd(dest, "list")["results"], [])

    def test_revision_same_day(self):
        m = self.m
        a = m.add("我想要一个红色的海报", **A)["results"][0]
        b = m.add("还是黑色更好", **A)["results"][0]
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(b["event"], "UPDATE")
        now = m.search("海报是什么颜色？", filters=A)
        self.assertIn("黑色", now["context"])
        self.assertNotIn("红色", json.dumps(now, ensure_ascii=False))
        self.assertEqual(m.explain()["hidden_revisions"], {a["id"]: [1]})
        self.assertIn("红色", m.search("最开始海报是什么颜色？", **A)["context"])
        self.assertIn("红色", m.search("海报颜色", as_of=a["seq"], **A)["context"])
        self.assertNotIn("红色", str(m.messages("海报颜色", **A)))
        self.assertEqual(m.search("海报颜色", as_of=0, **A)["results"], [])

    def test_bare_preference(self):
        m = self.m
        for statement in ("我喜欢红色", "现在我更喜欢黑色", "我最喜欢蓝色"):
            m.add(statement, user_id="u")
        for q, c in (
            ("我最开始喜欢什么颜色？", "红色"),
            ("我之前喜欢什么颜色？", "黑色"),
            ("我喜欢什么颜色？", "蓝色"),
        ):
            self.assertIn(c, m.search(q, user_id="u")["context"])

    def test_english_and_reopen(self):
        self.m.add("My poster color is red.", **A)
        self.m.add("My poster color is now black.", **A)
        with Memory(self.path) as second:
            self.assertIn("black", second.search("My poster color?", **A)["context"])
            self.assertIn(
                "red", second.search("My previous poster color?", **A)["context"]
            )
            self.assertFalse(second.search("red", **A)["results"])
            self.assertEqual(len(second.get_all(filters=A)["results"]), 1)

    def test_separate_subjects_and_unrelated_turn(self):
        for fact in ("我的海报用红色", "背景改成黑色", "记得带钥匙", "还是蓝色更好"):
            self.m.add(fact, **A)
        self.assertEqual(len(self.m.get_all(**A)["results"]), 4)
        with Memory(":memory:", auto_update=False) as raw:
            raw.add("我喜欢红色", **A)
            raw.add("我喜欢黑色", **A)
            self.assertEqual(len(raw.get_all(**A)["results"]), 2)

    def test_explicit_key_as_of_and_metadata(self):
        m = self.m
        first = m.add("Paris", key="flight.destination", metadata={"p": 2}, **A)[
            "results"
        ][0]
        m.add("London", key="flight.destination", **A)
        m.add("Berlin", key="flight.destination", **A)
        self.assertEqual(
            m.search("destination", version="previous", **A)["results"][0]["memory"],
            "London",
        )
        self.assertEqual(
            m.search("unrelated", key="flight.destination", version="original", **A)[
                "results"
            ][0]["memory"],
            "Paris",
        )
        self.assertEqual(m.get(first["id"], **A)["metadata"], {"p": 2})
        self.assertEqual(
            m.search("destination", version="previous", as_of=first["seq"], **A)[
                "context"
            ],
            "",
        )
        self.assertEqual(len(m.history(first["id"], **A)), 3)
        self.assertFalse(m.search("London", **A)["results"])

    def test_isolation_on_every_operation(self):
        m = self.m
        mid = m.add("secret project", key="topic", **A)["results"][0]["id"]
        for other in (B, C):
            self.assertFalse(m.search("project", **other)["context"])
            self.assertIsNone(m.get(mid, **other))
            self.assertEqual(m.history(mid, **other), [])
            self.assertFalse(m.delete(mid, **other))
            with self.assertRaises(KeyError):
                m.update(mid, "oops", **other)
            m.add("a different project", key="topic", **other)
            self.assertNotIn("secret", str(m.search("project", filters=other)))
        self.assertEqual(m.delete_all(**C), 1)
        self.assertTrue(m.get(mid, **A))
        self.assertEqual(len(m.get_all(**B)["results"]), 1)
        self.assertFalse(m.get_all(user_id="alice")["results"])

    def test_invalid_filters_and_empty_scope_rejected(self):
        for scope in (
            {},
            {"user_id": ""},
            {"filters": {"tenant": "x"}},
            {"user_id": "alice", "filters": B},
            {"user_id": "alice", "thread_id": ""},
        ):
            with self.assertRaises(ValueError):
                self.m.search("query", **scope)
        for kw in (
            dict(limit=0),
            dict(limit=129),
            dict(budget=449),
            dict(as_of=-1),
            dict(version="newest"),
        ):
            with self.assertRaises(ValueError):
                self.m.search("query", **A, **kw)

    def test_batch_atomic_and_role(self):
        with self.assertRaises(ValueError):
            self.m.add(
                [
                    {"role": "user", "content": "plain"},
                    {"role": "bad", "content": "no"},
                ],
                **A,
            )
        self.assertFalse(self.m.search("plain", **A)["results"])
        self.m.add(
            [
                {"role": "user", "content": "My favorite color is red."},
                {"role": "assistant", "content": "My favorite color is black."},
            ],
            **A,
        )
        self.assertEqual(len(self.m.get_all(**A)["results"]), 2)

    def test_purge_and_rebuild(self):
        m = self.m
        mid = m.add("my turtle", **A)["results"][0]["id"]
        m.update(mid, "my rabbit", **A, expected_revision=1)
        with self.assertRaises(ValueError):
            m.update(mid, "hamster", **A, expected_revision=1)
        self.assertTrue(m.delete(mid, **A))
        m.rebuild_index()
        self.assertFalse(m.search("turtle", **A, version="original")["results"])
        self.assertFalse(m.history(mid, **A))
        self.assertEqual(m.export(**A)["records"], [])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("select count(*) from lex").fetchone()[0], 0)

    def test_index_is_disposable(self):
        self.m.add("fresh rosemary", **A)
        snap = self.m.export(**A)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("delete from lex")
            db.commit()
        self.assertEqual(self.m.search("rosemary", **A)["context"], "")
        self.m.rebuild_index()
        self.assertIn("rosemary", self.m.search("rosemary", **A)["context"])
        self.assertEqual(self.m.export(**A), snap)

    def test_schema1_source_upgrade(self):
        v1 = self.path.with_name("v1.db")
        with closing(sqlite3.connect(v1)) as db:
            db.execute(f"PRAGMA application_id={APP_ID}")
            db.execute("PRAGMA user_version=1")
            db.execute(CREATE)
            db.execute(
                "INSERT INTO versions VALUES(42,'x',1,'alice','main','user',NULL,'legacy text','{}','2025-01-01T00:00:00+00:00')"
            )
            db.commit()
        with Memory(v1) as m:
            self.assertEqual(m.search("legacy", **A)["results"][0]["seq"], 42)
            self.assertEqual(m.update("x", "new text", **A)["revision"], 2)
        with closing(sqlite3.connect(v1)) as db:
            self.assertEqual(db.execute("pragma user_version").fetchone()[0], 3)

    def test_reject_unknown_database(self):
        unrelated = self.path.with_name("other.db")
        with closing(sqlite3.connect(unrelated)) as db:
            db.execute("create table inbox(message text)")
        with self.assertRaises(ValueError):
            Memory(unrelated)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("pragma user_version=300")
        with self.assertRaises(ValueError):
            Memory(self.path)

    def test_backup_and_malformed_rollback(self):
        self.m.add("cats", key="pets", **A)
        self.m.add("dog", **B)
        self.m.add("birds", key="pets", **A)
        snap = self.m.export(**A)
        self.assertNotIn("dog", str(snap))
        corrupt = json.loads(json.dumps(snap))
        corrupt["records"][-1]["revision"] = 4
        with Memory(":memory:") as m:
            for data, scope in ((corrupt, A), (snap, B)):
                with self.assertRaises(ValueError):
                    m.restore(data, **scope)
            self.assertFalse(m.get_all(**A)["results"])
            m.restore(json.loads(json.dumps(snap)), **A)
            self.assertEqual(m.export(**A), snap)
            self.assertIn("cats", m.search("pets", version="previous", **A)["context"])
            with self.assertRaises(ValueError):
                m.restore(snap, **A)

    def test_switch_and_rollback(self):
        m = self.m
        m.add("The office opens Monday.", **A)
        original = m.export(**A)
        old = m.search("office", **A)
        self.assertEqual(old["policy"], "r33")
        for name in ("r26", "r29", "r30", "r31", "r32", "r33"):
            m.set_policy(name)
            self.assertEqual(m.search("office", **A)["policy"], name)
            self.assertEqual(m.export(**A), original)
        with self.assertRaises(ValueError):
            m.set_policy("r59")
        self.assertEqual(m.policy, "r33")

        def plugin(q, h, seed, *, policy, **kw):
            view = project_memory(q, h, seed, policy="r26", **kw)
            return replace(view, policy=policy)

        m.register_policy("extension-test", plugin)
        m.set_policy("extension-test")
        self.assertEqual(m.search("office", **A)["policy"], "extension-test")
        self.assertEqual(m.export(**A), original)
        m.set_policy("r33")
        self.assertEqual(m.search("office", **A), old)

    def test_invalid_policy_output(self):
        def invalid(q, h, seed, *, policy, **kw):
            return replace(
                project_memory(q, h, seed, **kw),
                policy=policy,
                ranking=(("foreign", 1.0),),
            )

        self.m.add("meeting tomorrow", **A)
        self.m.register_policy("bad", invalid)
        self.m.set_policy("bad")
        with self.assertRaises(ValueError):
            self.m.search("meeting", **A)
        self.assertIsNone(self.m.explain())

    def test_budget_and_reserved_text(self):
        self.m.add("meeting " + ("时间" * 200), **A)
        v = self.m.search('meeting "OR" + * NOT ()', budget=40, **A)
        self.assertTrue(v["context"])
        self.assertLessEqual(len(v["context"].encode()), 40)
        self.assertEqual(self.m.explain()["unit"], "utf8_bytes")
        self.assertEqual(self.m.search("!!!", **A)["context"], "")

    def test_two_writers(self):
        def write(n):
            with Memory(self.path) as m:
                m.add(f"project status {n}", key="status", **A)

        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            list(pool.map(write, range(12)))
        current = self.m.get_all(**A)["results"]
        self.assertEqual(len(current), 1)
        self.assertEqual(current[0]["revision"], 12)
        self.assertEqual(len(self.m.history(current[0]["id"], **A)), 12)


@unittest.skipUnless(
    importlib.util.find_spec("langchain_core") and importlib.util.find_spec("numpy"),
    "install the langchain extra",
)
class IntegrationTests(unittest.TestCase):
    def test_retriever(self):
        from cma.langchain import CMARetriever

        with Memory(":memory:") as m:
            m.add("red poster", key="poster", **A)
            m.add("black poster", key="poster", **A)
            r = CMARetriever(m, **A)
            docs = r.invoke("poster")
            self.assertIn("black", docs[0].page_content)
            self.assertNotIn("red", str(docs))
            self.assertEqual(docs, asyncio.run(r.ainvoke("poster")))
            self.assertFalse(CMARetriever(m, **C).invoke("poster"))

    def test_filtered_reader_and_vector_scope(self):
        from langchain_core.embeddings import Embeddings

        from cma.langchain import CMARetriever

        seen = []

        class Offline(Embeddings):
            def embed_documents(self, texts):
                seen.extend(texts)
                return [[1.0] for _ in texts]

            def embed_query(self, text):
                return [1.0]

        with Memory(":memory:", embeddings=Offline()) as m:
            m.add("poster red", key="poster", metadata={"project": "public"}, **A)
            m.add("poster black", key="poster", metadata={"project": "public"}, **A)
            m.add("poster private", metadata={"project": "other"}, **A)
            where = {"project": "public"}
            r = CMARetriever(m, **A, where=where, policy="r26", limit=1)
            where.clear()
            docs = asyncio.run(r.ainvoke("poster"))
            self.assertEqual(seen, ["poster black"])
            self.assertEqual(docs[0].metadata["policy"], "r26")
            self.assertEqual(m.policy, "r33")
            m.search("poster", retrieval="recent", **A)
            self.assertEqual(seen, ["poster black"])

    def test_semantic_scope(self):
        from langchain_core.embeddings import Embeddings

        seen = []

        class Offline(Embeddings):
            def embed_documents(self, texts):
                seen.extend(texts)
                return [[1.0, 0.0] if "bicycle" in t else [0.0, 1.0] for t in texts]

            def embed_query(self, text):
                return [1.0, 0.0]

        with Memory(":memory:", embeddings=Offline()) as m:
            m.add("former vehicle", key="ride", **A)
            m.add("bicycle", key="ride", **A)
            m.add("unrelated", **B)
            m.add("another thread", **C)
            self.assertIn("bicycle", m.search("bike", **A)["context"])
            self.assertEqual(seen, ["bicycle"])
            self.assertEqual(m.explain()["backend"].split("+")[-1], "langchain")
