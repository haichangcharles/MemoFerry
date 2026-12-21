import importlib.util
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cma import Memory, mem0_retriever, open_engine
from cma.components import ordered_compiler

S = dict(user_id="alice", thread_id="poster")


class Client:
    def __init__(self):
        self.rows = [
            dict(
                id="source",
                memory="confirmed",
                score=0.9,
                user_id="alice",
                run_id="poster",
            )
        ]
        self.calls = []

    def add(self, text, **kwargs):
        self.calls.append(kwargs)

    def get_all(self, **kwargs):
        self.calls.append(kwargs)
        return dict(results=self.rows)

    def search(self, query, **kwargs):
        return self.get_all(**kwargs)


class Native(unittest.TestCase):
    def test_explicit_client(self):
        self.assertRaises(TypeError, open_engine, "mem0")
        self.assertRaises(TypeError, open_engine, "langgraph", client=Client())
        self.assertRaises(ValueError, open_engine, "other")
        with open_engine(storage=":memory:") as m:
            self.assertEqual(m.engine, "cma")
        backend = Client()
        n = open_engine("mem0", client=backend)
        n.add("hi", **S)
        n.add("hi", infer=True, **S)
        self.assertEqual([c["infer"] for c in backend.calls], [False, True])
        n.search("hi", limit=7, **S)
        self.assertEqual(
            backend.calls[-1],
            dict(top_k=7, filters=dict(user_id="alice", run_id="poster")),
        )
        with self.assertRaises(ValueError):
            n.search("hi", user_id="alice ", thread_id="poster")
        self.assertRaises(ValueError, n.get_all, user_id="*")
        self.assertRaises(ValueError, n.search, "hi", limit=True, **S)
        self.assertEqual(len(backend.calls), 3)

    def test_unauthorized_or_malformed_page(self):
        for change in [
            dict(user_id="other"),
            dict(run_id="other"),
            dict(agent_id="other"),
            dict(thread_id="other"),
        ]:
            backend = Client()
            backend.rows[0].update(change)
            n = open_engine("mem0", client=backend)
            self.assertRaises(PermissionError, n.search, "hi", **S)
            self.assertRaises(PermissionError, n.get_all, **S)
        backend = Client()
        n = open_engine("mem0", client=backend)
        backend.rows[0]["score"] = float("nan")
        self.assertRaises(ValueError, n.search, "hi", **S)
        backend.rows *= 2
        self.assertRaises(ValueError, n.get_all, **S)

    def test_intersection_rejects_changes_and_extra_ids(self):
        backend = Client()
        with patch("cma.native.version", return_value="fixture"):
            rank = mem0_retriever(backend)
        with Memory(":memory:", retriever=rank, compiler=ordered_compiler()) as m:
            m.add("user supplied", **S)
            self.assertFalse(m.search("ask", **S)["context"])
            self.assertFalse(backend.calls)
            m.import_mem0(backend.rows, run_id="poster", **S)
            backend.rows.append(dict(backend.rows[0], id="another"))
            self.assertEqual(m.search("ask", **S)["context"], "tool: confirmed")
            backend.rows[0]["memory"] = "changed"
            self.assertFalse(m.search("ask", **S)["context"])
            self.assertRaises(ValueError, m.search, "ask", as_of=2, **S)
            backend.rows.clear()
            self.assertFalse(m.search("ask", **S)["context"])

    def test_namespace_prefix_is_not_authority(self):
        class Store:
            def put(self, *args):
                pass

            def search(self, ns, **kwargs):
                return [SimpleNamespace(namespace=ns + ("child",))]

        n = open_engine("langgraph", client=Store())
        self.assertRaises(PermissionError, n.get_all, **S)

    @unittest.skipUnless(
        importlib.util.find_spec("langgraph") and importlib.util.find_spec("sklearn"),
        "langgraph and local extras",
    )
    def test_langgraph_store(self):
        from langgraph.store.memory import InMemoryStore

        from cma.providers import embedding_model

        store = InMemoryStore(
            index={
                "dims": 128,
                "embed": embedding_model("local", dimensions=128),
                "fields": ["memory"],
            }
        )
        n = open_engine("langgraph", client=store)
        n.add("poster color black", **S)
        n.add("zoo giraffes", **S)
        n.add("poster green", user_id="alice", thread_id="poster.2")
        n.add("poster red", user_id="bob", thread_id="poster")
        self.assertEqual(len(n.get_all(**S)["results"]), 2)
        hit = n.search("poster color", limit=1, **S)["results"][0]
        self.assertEqual(hit["memory"], "poster color black")
        self.assertGreater(hit["score"], 0)
        from cma import OpenCMAMemory

        with OpenCMAMemory(
            engine="langgraph/cma", providers={"langgraph": {"client": store}}, **S
        ) as m:
            self.assertIn("black", m.search("poster color", limit=1)["context"])
