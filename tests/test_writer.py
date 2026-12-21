import asyncio
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from cma import AsyncMemory, Memory, WriteOp, WriterSpec

S = dict(user_id="alice", thread_id="work")


def writer(fn):
    return WriterSpec("test", "v1", fn, 1, ("key", "revision"))


def revision(req):
    return (
        WriteOp(
            "color",
            req.text,
            next((r.revision for r in req.records if r.key == "color"), 0),
        ),
    )


class Writers(TestCase):
    def test_preview_apply_and_disable(self):
        with Memory(":memory:", writers=[writer(revision)]) as m:
            m.add("private", user_id="not_alice")
            opts = dict(S, writer="test")
            self.assertTrue(m.write("red", dry_run=True, **opts)["dry_run"])
            self.assertEqual(m.export(**S)["records"], [])
            events = [
                m.write(v, **opts)["results"][0]["event"]
                for v in ("red", "red", "black")
            ]
            self.assertEqual(events, ["ADD", "UNCHANGED", "UPDATE"])
            self.assertNotIn("red", m.search("color", key="color", **S)["context"])
            self.assertEqual(len(m.export(**S)["records"]), 2)
            self.assertEqual(m.policy, "r33")
            self.assertRaises(ValueError, m.write, "x", writer="absent", **S)

    def test_bad_plan_rolls_back(self):
        good = WriteOp("new", "abc", 0)
        for bad in (
            replace(good, key="b", metadata={"x": float("nan")}),
            good,
            replace(good, key="b", expected_revision=2),
            replace(good, key="b", action="purge"),
            replace(good, key="auto.color"),
        ):
            with Memory(":memory:", writers=[writer(lambda q: (good, bad))]) as m:
                with self.assertRaises(ValueError):
                    m.write("x", writer="test", **S)
                self.assertEqual(m.export(**S)["records"], [])

    def test_lost_update_and_aba(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "db"
            with Memory(path) as other:

                def intervene(q):
                    self.assertEqual(len(q.records), 1)
                    other.delete(q.records[0].id, **S)
                    other.upsert("new human value", key="color", **S)
                    return revision(q)

                with Memory(path, writers=[writer(intervene)]) as m:
                    m.upsert("red", key="color", **S)
                    m.add("private", user_id="alice", thread_id="elsewhere")
                    with self.assertRaisesRegex(ValueError, "snapshot"):
                        m.write("stale", writer="test", **S)
                    self.assertEqual(
                        m.get_all(**S)["results"][0]["memory"], "new human value"
                    )

    def test_unknown_keys_and_contract(self):
        with Memory(":memory:", writers=[writer(revision)]) as m:
            m.add("older", key="color", **S)
            m.add("latest", **S)
            self.assertRaises(ValueError, m.write, "stale", writer="test", limit=1, **S)
            for changes in [
                dict(api_version=2),
                dict(requires=("future",)),
                dict(name="test"),
            ]:
                self.assertRaises(
                    ValueError, m.register_writer, replace(writer(revision), **changes)
                )
            self.assertRaises(TypeError, m.register_writer, writer(lambda: None))
            m.register_writer(WriterSpec("ignore", "v1", lambda q: (), 1))
            self.assertFalse(m.write("noise", writer="ignore", **S)["results"])

    def test_async(self):
        async def run():
            async with AsyncMemory(":memory:") as m:
                await m.register_writer(writer(revision))
                await m.write("black", writer="test", **S)
                self.assertIn(
                    "black", (await m.search("color", key="color", **S))["context"]
                )

        asyncio.run(run())
