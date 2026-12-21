import asyncio
import unittest

from cma import AsyncMemory, Component, Memory, ThreadRoute, WriteOp, WriterSpec
from cma.components import ordered_compiler

S = dict(user_id="alice", thread_id="poster")
A = dict(user_id="alice", allowed_threads=["poster", "work"])


def stage(kind, fn):
    return Component(kind, "fixture", "1", fn)


def writer(req):
    key, value = req.text.split("=", 1)
    revision = next((r.revision for r in req.records if r.key == key), 0)
    return (WriteOp(key, value, revision, metadata={"source": "turn"}),)


W = WriterSpec("test", "v", writer, 1)
E = stage("extractor", lambda req: tuple(req.text.split(",")))


def commit(m, p, scope=A):
    return m.apply_plan(p["plan"], token=p["token"], **scope)


class Turns(unittest.TestCase):
    def test_pipeline_with_feedback_and_graph(self):
        def route(req):
            self.assertEqual([t.thread_id for t in req.threads], ["poster", "work"])
            self.assertEqual(req.threads[1].records, ())
            return ThreadRoute(
                "poster", ({"action": "CREATE_THREAD", "thread": "poster"},)
            )

        def graph(req):
            self.assertEqual(len(req.threads), 1)
            self.assertEqual(len(req.proposal.to_dict()["operations"]), 3)
            return (
                dict(
                    action="LINK",
                    thread=req.thread_id,
                    source="color.v1",
                    target="ink.v1",
                ),
            )

        def reflect(req):
            self.assertEqual(req.events[0]["details"]["rating"], -1)
            self.assertEqual(len(req.threads[0].edges), 1)
            return (
                dict(
                    action="INVALIDATE_DEPENDENTS",
                    thread=req.thread_id,
                    source="color.v1",
                ),
            )

        def rank(req):
            return tuple((r.id, 1) for r in req.records)

        with Memory(
            ":memory:",
            extractor=E,
            writer=W,
            thread_manager=stage("thread_manager", route),
            graph_manager=stage("graph_manager", graph),
            reflector=stage("reflector", reflect),
            retriever=stage("retriever", rank),
            reranker=stage("reranker", rank),
            compiler=ordered_compiler(),
        ) as m:
            m.add("other", user_id="bob", thread_id="work")
            p = m.plan_turn("color=black,ink=dark", **A)
            self.assertEqual(len(p["engine"]["stages"]), 8)
            self.assertFalse(m.graph(**S)["nodes"])
            self.assertEqual(m.events(**S), [])
            commit(m, p)
            self.assertEqual(len(m.graph(**S)["edges"]), 1)
            rows = m.search("any", **S)["results"]
            self.assertEqual({r["memory"] for r in rows}, {"dark", "black"})
            self.assertEqual(rows[0]["metadata"], {"source": "turn"})
            event = m.events(**S)[0]["id"]
            m.feedback(event, -1, **S)
            edit = m.reflect(**S)
            self.assertIn("dark", m.search("any", **S)["context"])
            commit(m, edit, dict(user_id="alice", allowed_threads=["poster"]))
            self.assertEqual(m.search("any", **S)["context"], "user: black")

    def test_duplicate_facts_are_atomic(self):
        with Memory(":memory:", extractor=E, writer=W) as m:
            for run in [
                lambda: m.write("k=a,k=b", **S),
                lambda: m.plan_turn("k=a,k=b", thread_id="poster", **A),
            ]:
                self.assertRaises(ValueError, run)
                self.assertEqual(m.graph(**S)["nodes"], [])
            m.write("color=red,ink=dark", **S)
            p = m.plan_turn("color=black", thread_id="poster", **A)
            self.assertEqual(p["results"][0]["action"], "SUPERSEDE")
            commit(m, p)
            self.assertEqual(
                m.search("color", key="color", **S)["results"][0]["memory"], "black"
            )
            self.assertEqual(
                m.search("color", key="color", version="previous", **S)["results"][0][
                    "memory"
                ],
                "red",
            )

    def test_thread_boundaries(self):
        for route in (
            ThreadRoute("denied"),
            ThreadRoute("work"),
            ThreadRoute("poster", ({"thread": "outside", "action": "CREATE_THREAD"},)),
        ):
            with Memory(
                ":memory:",
                thread_manager=stage("thread_manager", lambda r: route),
                writer=W,
            ) as m:
                with self.assertRaises(PermissionError):
                    m.plan_turn("x=1", thread_id="poster", **A)
                self.assertFalse(m.graph(**S)["nodes"])
        with Memory(
            ":memory:",
            thread_manager=stage(
                "thread_manager",
                lambda req: ThreadRoute(
                    "poster", (dict(action="PUT", thread="poster", key="x", value="1"),)
                ),
            ),
        ) as m:
            self.assertRaises(ValueError, m.plan_turn, "input", **A)
        with Memory(
            ":memory:",
            writer=W,
            graph_manager=stage(
                "graph_manager",
                lambda req: (
                    dict(action="DEACTIVATE", thread="poster", source="hidden.v1"),
                ),
            ),
        ) as m:
            m.add("hidden", key="hidden", **S)
            m.add("show", **S)
            self.assertRaises(
                ValueError, m.plan_turn, "color=red", thread_id="poster", limit=1, **A
            )
            self.assertEqual(len(m.graph(**S)["nodes"]), 2)

    def test_resume_is_explicit_and_reversible(self):
        def route(req):
            self.assertIs(req.threads[0].active, False)
            self.assertEqual(req.threads[0].records, ())
            return ThreadRoute(
                "poster", (dict(action="RESUME_THREAD", thread="poster"),)
            )

        with Memory(
            ":memory:", writer=W, thread_manager=stage("thread_manager", route)
        ) as m:
            m.add("red", key="color", **S)
            commit(
                m,
                m.preview_plan(
                    dict(
                        operations=[dict(action="DEACTIVATE_THREAD", thread="poster")]
                    ),
                    **A,
                ),
            )
            self.assertRaises(ValueError, m.write, "color=black", **S)
            preview = m.plan_turn("color=black", **A)
            self.assertFalse(m.graph(**S)["active"])
            self.assertEqual(preview["results"][1]["revision"], 2)
            commit(m, preview)
            self.assertTrue(m.graph(**S)["active"])

    def test_noop_invalid_extractor_and_concurrent_plan(self):
        with Memory(
            ":memory:", extractor=stage("extractor", lambda r: ()), writer=W
        ) as m:
            self.assertIsNone(m.plan_turn("x", thread_id="poster", **A)["token"])
            m.add("test", **S)
            self.assertIsNone(m.plan_turn("x", thread_id="poster", **A)["token"])
        for val in (["a"], ("",), ("x",) * 65):
            with Memory(
                ":memory:", extractor=stage("extractor", lambda r: val), writer=W
            ) as m:
                self.assertRaises(ValueError, m.write, "input", **S)

        def intervene(req):
            m.add("concurrent", **S)
            return (req.text,)

        with Memory(":memory:", extractor=stage("extractor", intervene), writer=W) as m:
            with self.assertRaisesRegex(ValueError, "State changed"):
                m.plan_turn("x=y", thread_id="poster", **A)
            self.assertEqual(len(m.graph(**S)["nodes"]), 1)

    def test_negative_feedback_changes_invalidate_reflection(self):
        def fn(req):
            return (dict(thread="poster", action="DEACTIVATE", source="color.v1"),)

        with Memory(":memory:", writer=W, reflector=stage("reflector", fn)) as m:
            scope = dict(user_id="alice", allowed_threads=["poster"])
            commit(m, m.plan_turn("color=black", **scope), scope)
            eid = m.events(**S)[0]["id"]
            m.feedback(eid, -1, **S)
            p = m.reflect(**S)
            m.feedback(eid, 1, **S)
            self.assertRaises(ValueError, commit, m, p, scope)
            self.assertIn("black", m.search("black", **S)["context"])

    def test_async(self):
        async def run():
            async with AsyncMemory(
                ":memory:", writer=W, reflector=stage("reflector", lambda req: ())
            ) as m:
                p = await m.plan_turn("color=black", thread_id="poster", **A)
                await m.apply_plan(p["plan"], token=p["token"], **A)
                self.assertFalse((await m.reflect(**S))["applied"])

        asyncio.run(run())
