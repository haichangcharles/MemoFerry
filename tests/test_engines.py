import asyncio
import importlib.util
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from cma import AsyncMemory, Component, EngineSpec, Memory, ReaderSpec, ReadResult
from cma.components import bm25_retriever, fuzzy_reranker, ordered_compiler

S = {"user_id": "a", "thread_id": "t"}


def stage(fn, kind="retriever"):
    return Component(kind, "fixture", "v1", fn)


def everything(req):
    return tuple((r.id, 1.0) for r in req.records)


class Engines(unittest.TestCase):
    def test_custom_retrieval_precedes_limit_and_filters(self):
        seen = []

        def select(req):
            seen.extend(r.text for r in req.records)
            self.assertEqual(req.limit, 1)
            return everything(req)[::-1]

        with Memory(
            ":memory:", retriever=stage(select), compiler=ordered_compiler()
        ) as m:
            m.add("obsolete", key="id", metadata={"show": True}, **S)
            m.add(
                {"role": "assistant", "content": "stale reply"},
                metadata={"show": True},
                **S,
            )
            updated = m.add("updated", key="id", metadata={"show": True}, **S)[
                "results"
            ][0]
            m.add("neighbor", metadata={"show": True}, **S)
            m.add("hidden", metadata={"show": False}, **S)
            m.add("private", metadata={"show": True}, user_id="b", thread_id="t")
            m.add("separate", metadata={"show": True}, user_id="a", thread_id="b")
            out = m.search("unrelated", where={"show": True}, limit=1, **S)
            self.assertEqual(seen, ["neighbor", "updated"])
            self.assertEqual(out["context"], "user: updated")
            self.assertEqual(m.explain()["seed_ids"], [updated["id"]])
            self.assertEqual(m.explain()["stages"][0]["input_count"], 2)
            seen.clear()
            m.search("x", as_of=updated["seq"], limit=1, version="previous", **S)
            self.assertEqual(seen, ["obsolete"])
            self.assertFalse(m.search("unrelated", engine="cma", **S)["context"])

    def test_reranking_subset_and_budget(self):
        def reverse(req):
            self.assertEqual(
                tuple(r.id for r in req.records), tuple(p[0] for p in req.ranking)
            )
            return req.ranking[::-1]

        e = EngineSpec(
            "custom",
            "r1",
            retriever=stage(everything),
            reranker=stage(reverse, "reranker"),
            compiler=ordered_compiler(),
        )
        with Memory(":memory:", engines=[e], record_reads=True) as m:
            m.add("brief", **S)
            m.add("long " * 100, **S)
            before = m.export(**S)
            self.assertEqual(m.engine, "cma")
            x = m.search("missing", engine="custom", budget=18, **S)
            self.assertEqual(x["context"], "user: brief")
            self.assertEqual(
                [c["action"] for c in m.explain()["decisions"]], ["include", "exclude"]
            )
            self.assertEqual(m.export(**S), before)
            self.assertNotIn("brief", str(m.events(**S)))
            m.set_engine("custom")
            self.assertEqual(m.search("missing", policy="r26", **S)["policy"], "r26")
            m.set_engine("cma")
            self.assertFalse(m.search("missing", **S)["context"])

    def test_no_restore_of_removed_ids(self):
        with Memory(":memory:") as m:
            mid = m.add("first", **S)["results"][0]["id"]
            m.add("second", **S)

            def first_only(req):
                return everything(req)[:1]

            for i, value in enumerate(
                [((mid, 1),), (("unknown", 1.0),), (("unknown", float("nan")),)]
            ):
                name = f"deny{i}"
                m.register_engine(
                    EngineSpec(
                        name,
                        "v1",
                        retriever=stage(first_only),
                        reranker=stage(lambda q, v=value: v, "reranker"),
                    )
                )
                with self.assertRaises(ValueError):
                    m.search("missing", engine=name, **S)
            for i, bad in enumerate(
                [
                    lambda q: ((q.records[0].id, float("inf")),),
                    lambda q: everything(q) * 2,
                    lambda q: [],
                ]
            ):
                name = f"reject{i}"
                m.register_engine(EngineSpec(name, "v1", retriever=stage(bad)))
                with self.assertRaises(ValueError):
                    m.search("x", engine=name, **S)
                self.assertIsNone(m.explain())

    def test_one_snapshot_across_engines(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "store"
            with Memory(db) as m, Memory(db) as writer:
                m.upsert("poster red", key="poster", **S)

                def change(req):
                    writer.upsert("poster black", key="poster", **S)
                    return everything(req)

                e = EngineSpec(
                    "one", "test", retriever=stage(change), compiler=ordered_compiler()
                )
                m.register_engine(e)
                m.register_engine(replace(e, name="two", retriever=stage(everything)))
                out = m.compare_engines("poster", engines=["one", "cma", "two"], **S)
                for name in out:
                    self.assertIn("red", out[name]["result"]["context"])
                self.assertIn("black", m.search("poster", **S)["context"])
                self.assertEqual(m.engine, "cma")

    def test_compiler_failure_reuses_validated_records(self):
        bad = ReaderSpec("bad", "v", lambda req: ReadResult("x", ()), 1)
        with Memory(":memory:", compiler=bad, retriever=stage(everything)) as m:
            m.add("poster red", **S)
            self.assertRaises(ValueError, m.search, "poster", **S)
            self.assertEqual(
                m.search("poster", fallback_policy="r33", **S)["policy"], "r33"
            )
            self.assertEqual(m.explain()["fallback_from"], "bad")

    def test_wrong_role_version_and_unknown_engine(self):
        with Memory(":memory:") as m:
            for e in [
                EngineSpec("bad", "test", retriever=stage(everything, "reranker")),
                EngineSpec("cma", "v1"),
                EngineSpec("future", "v", api_version=2),
                EngineSpec("bad", "v", pool_size=3000),
            ]:
                with self.assertRaises(ValueError):
                    m.register_engine(e)
            self.assertRaises(ValueError, m.set_engine, "missing")
            self.assertRaises(
                ValueError, m.compare_engines, "x", engines=["cma", "CMA"], **S
            )
            self.assertEqual(m.engine, "cma")

    def test_async_engine(self):
        async def run():
            async with AsyncMemory(":memory:") as m:
                await m.register_engine(
                    EngineSpec(
                        "ours",
                        "v",
                        retriever=stage(everything),
                        compiler=ordered_compiler(),
                    )
                )
                await m.add("first", **S)
                await m.set_engine("ours")
                out = await m.compare_engines("other", engines=["ours", "cma"], **S)
                self.assertIn("first", out["ours"]["result"]["context"])
                self.assertEqual((await m.describe_engine())["name"], "ours")

        asyncio.run(run())

    @unittest.skipUnless(
        importlib.util.find_spec("rank_bm25") and importlib.util.find_spec("rapidfuzz"),
        "ranking extra",
    )
    def test_upstream_packages(self):
        e = EngineSpec(
            "hybrid",
            "v1",
            retriever=bm25_retriever(),
            reranker=fuzzy_reranker(),
            compiler=ordered_compiler(),
        )
        with Memory(":memory:", engine=e) as m:
            m.add("poster black", **S)
            m.add("poster deadline", **S)
            m.add("other", **S)
            self.assertEqual(
                m.search("poster black", limit=1, **S)["context"], "user: poster black"
            )
            self.assertEqual(
                [r["name"] for r in m.explain()["stages"]],
                ["rank-bm25-plus", "rapidfuzz-wratio"],
            )
            self.assertFalse(m.search("airplane", **S)["results"])
