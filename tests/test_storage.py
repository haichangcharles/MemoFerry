import importlib.util
import tempfile
import unittest
from pathlib import Path

from cma import Memory, PostgresStorage

S = dict(user_id="user", thread_id="work")
A = dict(user_id="user", allowed_threads=["work"])


class Fake:
    def __init__(self):
        self.sent = []

    def embed_documents(self, texts):
        self.sent.extend(texts)
        return [[1, 0] if "bicycle" in t else [0, 1] for t in texts]

    def embed_query(self, text):
        return [1, 0]


def has(*packages):
    return all(importlib.util.find_spec(p) for p in packages)


def check_vectors(t, db, backend):
    e = Fake()
    with Memory(db, embeddings=e, vector_index="demo.1") as m:
        m.add("bicycle red", key="ride", **S)
        new = m.add("bicycle black", key="ride", metadata={"valid": True}, **S)[
            "results"
        ][0]
        m.add("secret bicycle", user_id="other")
        m.add("bicycle excluded", **S)
        t.assertIn(
            "black", m.search("transport", where={"valid": True}, **S)["context"]
        )
        t.assertEqual(e.sent, ["bicycle black"])
        t.assertIn(backend, m.explain()["backend"])
    with Memory(db, embeddings=e, vector_index="demo.1") as m:
        t.assertIn(
            "black", m.search("transport", where={"valid": True}, **S)["context"]
        )
        t.assertEqual(len(e.sent), 1)
        m.rebuild_index()
        m.search("transport", where={"valid": True}, **S)
        t.assertEqual(len(e.sent), 2)
        m.delete(new["id"], **S)
        t.assertFalse(m.search("transport", where={"valid": True}, **S)["results"])
        with m._store.transaction() as conn:
            t.assertEqual(
                conn.execute("SELECT count(*) FROM cma_vectors").fetchone()[0], 0
            )


class Storage(unittest.TestCase):
    @unittest.skipUnless(has("sqlite_vec", "langchain_core"), "vectors extra")
    def test_sqlite_vec(self):
        with tempfile.TemporaryDirectory() as tmp:
            check_vectors(self, Path(tmp) / "v.db", "sqlite-vec")

    @unittest.skipUnless(
        has("psycopg", "pgserver", "langchain_core"), "postgres + pgserver extras"
    )
    def test_real_pg(self):
        import psycopg
        from _ephemeral_pg import live_pg

        with live_pg() as dsn:
            with psycopg.connect(dsn) as con:
                con.execute("CREATE EXTENSION IF NOT EXISTS vector")
            db = PostgresStorage(dsn)
            check_vectors(self, db, "pgvector")
            with Memory(db) as m, Memory(db) as other:
                m.upsert("poster red", key="color", **S)
                plan = {
                    "operations": [
                        dict(
                            action="SUPERSEDE",
                            thread="work",
                            key="color",
                            value="poster black",
                        )
                    ]
                }
                p = m.preview_plan(plan, **A)
                self.assertIn("red", other.search("poster", **S)["context"])
                m.apply_plan(plan, token=p["token"], **A)
                self.assertIn("black", other.search("poster", **S)["context"])
                self.assertTrue(other.events(**S))
                m.add("catalog", metadata={"tag": "图形", "v": True}, ttl=10, **S)
                self.assertTrue(
                    m.get_all(where={"tag": "图形", "v": True}, **S)["results"]
                )
                self.assertFalse(m.get_all(where={"v": 1}, **S)["results"])
                snap = m.export(**S)
                with Memory(":memory:") as local:
                    local.restore(snap, **S)
                    self.assertEqual(local.export(**S), snap)
                with Memory(PostgresStorage(dsn, schema="archive")) as restored:
                    restored.restore(snap, **S)
                    self.assertEqual(restored.export(**S), snap)
                m.delete_all(**S)
                self.assertFalse(other.get_all(**S)["results"])
