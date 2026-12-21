import asyncio
import concurrent.futures
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from cma import AsyncMemory, Memory, ReaderSpec, ReadResult

S = {"user_id": "user", "thread_id": "work"}


class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.m = Memory(":memory:")
        self.addCleanup(self.m.close)

    def test_idempotent_and_optimistic(self):
        def write(body, **kw):
            return self.m.upsert(body, key="plan", **kw, **S)["results"][0]

        a = write("one", metadata={"x": 1, "num": True}, expected_revision=0)
        b = write("one", metadata={"num": True, "x": 1})
        self.assertEqual(b, dict(a, event="UNCHANGED"))
        self.assertEqual(write("one")["seq"], a["seq"])
        with self.assertRaisesRegex(ValueError, "conflict"):
            write("old copy", expected_revision=0)
        self.assertEqual(write("one", metadata={"num": 1, "x": 1})["event"], "UPDATE")
        self.assertEqual(write("two", expected_revision=2)["revision"], 3)
        self.assertEqual(len(self.m.history(a["id"], **S)), 3)
        self.assertEqual(
            self.m.add("two", key="plan", **S)["results"][0]["revision"], 4
        )

    def test_parallel_retries(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "state.db"

            def run(_):
                with Memory(path) as m:
                    return m.upsert("same", key="ref", **S)["results"][0]["event"]

            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                self.assertCountEqual(
                    list(pool.map(run, range(16))), ["ADD"] + 15 * ["UNCHANGED"]
                )

    def test_where_before_limit_and_after_version(self):
        a = self.m.add("coffee", key="old", metadata={"k": "A", "v": True}, **S)[
            "results"
        ][0]
        self.m.add("coffee", key="old", metadata={"k": "B", "v": True}, **S)
        self.m.add("coffee", metadata={"k": "A", "v": 1}, **S)
        self.m.add("coffee", metadata={"k": "B", "v": True}, **S)
        where = {"k": "A", "v": True}
        for retrieval in ("ranked", "recent"):
            kw = dict(S, where=where, retrieval=retrieval, limit=1)
            self.assertEqual(self.m.search("coffee", **kw)["results"], [])
            earlier = self.m.search("coffee", as_of=a["seq"], **kw)
            self.assertEqual(earlier["results"][0]["seq"], a["seq"])
            self.assertEqual(
                len(self.m.search("coffee", **dict(kw, where={"k": "A"}))["results"]), 1
            )
        self.assertEqual(self.m.get_all(**S, where=where)["results"], [])
        self.assertEqual(self.m.get_all(**S, where={"missing": None})["results"], [])
        self.assertEqual(
            self.m.search("coffee", key="old", where={"k": "A"}, **S)["results"], []
        )
        for bad in ({}, {"x": []}, {"x": {}}, {"": 1}, {"x": float("nan")}, "x"):
            with self.assertRaises(ValueError):
                self.m.search("coffee", **S, where=bad)

    def test_dependent_visibility(self):
        self.m.add("red poster", key="poster", metadata={"area": 1}, **S)
        self.m.add(
            dict(role="assistant", content="poster red"), metadata={"area": 2}, **S
        )
        self.assertFalse(self.m.search("poster", **S, where={"area": 2})["results"])
        self.assertEqual(len(self.m.search("poster", **S)["results"]), 2)
        self.m.upsert("black poster", key="poster", **S)
        self.assertNotIn("red", str(self.m.search("poster", **S)))

    def test_mem0_scoped_offline_page(self):
        row = dict(
            S,
            id="src",
            memory="I like cycling",
            agent_id="agent",
            run_id="run",
            created_at="2024-10-10T00:00:00Z",
            metadata={"category": "sport"},
        )
        args = dict(S, agent_id="agent", run_id="run")
        with self.assertRaises(ValueError):
            self.m.import_mem0([row], **S)
        first = self.m.import_mem0({"results": [row]}, **args)["results"][0]
        self.assertEqual(first["role"], "tool")
        self.assertEqual(first["metadata"]["mem0"]["created_at"], row["created_at"])
        self.assertEqual(
            self.m.import_mem0([row], **args)["results"][0]["event"], "UNCHANGED"
        )
        changed = dict(row, memory="I like swimming")
        with self.assertRaises(ValueError):
            self.m.import_mem0([dict(row, id="other"), changed], **args)
        self.assertEqual(len(self.m.export(**S)["records"]), 1)
        second = self.m.import_mem0([changed], **args, on_conflict="replace")[
            "results"
        ][0]
        self.assertEqual(second["revision"], 2)
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(
            self.m.search("swimming", where={"source": "mem0"}, **S)["results"][0][
                "id"
            ],
            first["id"],
        )
        self.assertEqual(len(self.m.get_all(user_id="user")["results"]), 0)

    def test_mem0_reject_wrong_user_expired_and_duplicates(self):
        row = {"id": "abc", "memory": "content", "user_id": "user"}
        for changes in [
            dict(user_id="other"),
            dict(thread_id="other"),
            dict(event="delete"),
            dict(run_id="r"),
            dict(agent_id="a"),
            dict(expiration_date="2028-03-03"),
            dict(metadata={"expiration_date": "2025-01-01"}),
            dict(is_deleted=True),
            dict(event="DELETE"),
            dict(memory=""),
        ]:
            with self.assertRaises(ValueError):
                self.m.import_mem0([row, dict(row, id="bad", **changes)], **S)
        with self.assertRaises(ValueError):
            self.m.import_mem0([row, row], **S)
        self.assertEqual(self.m.export(**S)["records"], [])

    def test_expiring_import_preserves_earliest_absolute_deadline(self):
        row = dict(
            id="source",
            user_id="user",
            memory="expires",
            expires_at=300,
            metadata={"expiration_date": 200},
        )
        with patch("time.time", return_value=100):
            self.m.import_mem0([row], preserve_expiry=True, **S)
            self.m.import_mem0(
                [dict(row, metadata={})],
                preserve_expiry=True,
                on_conflict="replace",
                **S,
            )
            self.assertEqual(
                self.m.export(**S)["lifecycle"]["states"][0]["expires"], 200
            )
        with patch("time.time", return_value=200):
            self.assertFalse(self.m.get_all(**S)["results"])
            with self.assertRaises(ValueError):
                self.m.import_mem0([row], preserve_expiry=True, **S)
            for value in ("2030-01-01", "2030-01-01T00:00:00", 1e20):
                with self.assertRaises(ValueError):
                    self.m.import_mem0(
                        [dict(row, metadata={}, expires_at=value)],
                        preserve_expiry=True,
                        **S,
                    )

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as tmp:

            def run(*items, data=None):
                return json.loads(
                    subprocess.check_output(
                        [
                            sys.executable,
                            "-m",
                            "cma",
                            "--user",
                            "u",
                            "--storage",
                            tmp,
                            *items,
                        ],
                        input=data,
                        text=True,
                    )
                )

            cmd = (
                "upsert",
                "city Berlin",
                "--key",
                "city",
                "--metadata",
                '{"tag":"social"}',
            )
            self.assertEqual(run(*cmd)["results"][0]["event"], "ADD")
            self.assertEqual(run(*cmd)["results"][0]["event"], "UNCHANGED")
            self.assertEqual(
                run("compare", "city", "--candidate", "r26")["candidate"]["policy"],
                "r26",
            )
            self.assertFalse(
                run("search", "city", "--where", '{"tag":"work"}')["results"]
            )
            page = {"results": [{"user_id": "u", "id": "1", "memory": "Japan in May"}]}
            self.assertEqual(
                run("import-mem0", data=json.dumps(page))["results"][0]["event"], "ADD"
            )
            self.assertEqual(
                len(run("list", "--where", '{"source":"mem0"}')["results"]), 1
            )


class AsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_trace_and_per_request_policy(self):
        async with AsyncMemory(":memory:") as a:
            await a.upsert("coffee", key="drink", **S)

            async def worker(policy):
                result = await a.search("coffee", **S, policy=policy)
                await asyncio.sleep(0)
                self.assertEqual(result["policy"], a.explain()["policy"])
                return a.explain()["policy"]

            policies = ["r26", "r33", "r31"] * 4
            self.assertEqual(
                await asyncio.gather(*(worker(n) for n in policies)), policies
            )
            self.assertIsNone(a.explain())
            self.assertFalse(
                (await a.compare("coffee", candidate="r26", **S))["ranking_changed"]
            )
            self.assertTrue(await a.messages("coffee", **S))
            self.assertEqual(a.explain()["policy"], "r33")
            self.assertEqual(await a.delete_all(**S), 1)
        await a.close()
        with self.assertRaisesRegex(RuntimeError, "closed"):
            await a.add("test", **S)

    async def test_pool_operation_and_cancellation(self):
        entered = threading.Event()
        release = threading.Event()
        main = threading.get_ident()

        def wait_reader(q):
            self.assertNotEqual(threading.get_ident(), main)
            entered.set()
            release.wait(5)
            return ReadResult("", ())

        async with AsyncMemory(":memory:") as a:
            await a.add("latte", **S)
            await a.register_reader(ReaderSpec("slow", "v1", wait_reader, 1))
            task = asyncio.create_task(a.search("latte", **S, policy="slow"))
            self.assertTrue(await asyncio.to_thread(entered.wait, 3))
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            finish = asyncio.create_task(a.close())
            await asyncio.sleep(0)
            self.assertFalse(finish.done())
            release.set()
            await asyncio.wait_for(finish, 3)

    async def test_lazy_open_and_api(self):
        a = AsyncMemory(":memory:")
        with patch("cma.async_client.Memory", wraps=Memory) as make:
            await a.add("new", **S)
            await a.register_policy(name="demo", projector=lambda *a: None)
            await a.set_policy(name="r26")
            self.assertEqual((await a.search("new", **S))["policy"], "r26")
            self.assertEqual(make.call_count, 1)
        await a.close()
