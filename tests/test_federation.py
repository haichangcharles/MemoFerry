import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cma import (
    AsyncMemory,
    Component,
    EngineSpec,
    Memory,
    external_retriever,
    open_engine,
)
from cma.backends import namespace
from cma.components import ordered_compiler

S = dict(user_id="alice", thread_id="desk")


class Bank:
    def __init__(self):
        self.items = []
        self.calls = []

    def retain(self, **kwargs):
        self.calls.append(kwargs)
        self.items.append(
            SimpleNamespace(
                text=kwargs["content"],
                tags=kwargs["tags"],
                metadata=kwargs["metadata"],
                id=kwargs["document_id"],
            )
        )
        return SimpleNamespace(bank_id=kwargs["bank_id"], success=True)

    def recall(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(results=self.items)


class Ever:
    def __init__(self):
        self.rows = []
        self.calls = []

    def post(self, path, json):
        self.calls.append((path, json))
        if path.endswith("/add"):
            data = {"message_count": 1}
        elif path.endswith("/flush"):
            data = {"status": "extracted"}
        else:
            data = {"episodes": self.rows}
        return SimpleNamespace(
            raise_for_status=lambda: None, json=lambda: dict(data=data)
        )


class Federation(unittest.TestCase):
    def setUp(self):
        self.bank = Bank()
        self.backend = open_engine("hindsight", client=self.bank)
        self.backend.add("Atlas black", **S)
        self.m = Memory(
            ":memory:",
            retriever=external_retriever(self.backend),
            compiler=ordered_compiler(),
        )
        self.addCleanup(self.m.close)

    def test_scopes(self):
        self.assertNotEqual(namespace("a.b", "c"), namespace("a", "b.c"))
        self.assertNotEqual(namespace("甲", "乙"), namespace("乙", "甲"))
        self.assertEqual(self.bank.calls[0]["bank_id"], namespace("alice", "desk"))
        self.assertRaises(
            PermissionError, self.backend.search, "q", user_id="different"
        )
        self.assertRaises(
            PermissionError,
            self.m.import_external,
            self.backend,
            "q",
            user_id="alice",
            thread_id="outside",
        )
        self.assertFalse(self.m.get_all(**S)["results"])
        self.assertEqual(self.bank.calls[-1]["tags_match"], "all_strict")

    def test_first_read_only_normalizes_known_missing_bank(self):
        error = RuntimeError("not found")
        error.status = 404
        error.body = '{"detail":"no endpoint"}'
        with patch.object(self.bank, "recall", side_effect=error):
            self.assertRaises(RuntimeError, self.backend.search, "q", **S)
            error.body = '{"detail":"Bank \'%s\' not found"}' % namespace(
                "alice", "desk"
            )
            self.assertFalse(self.backend.search("q", **S)["results"])

    def test_explicit_import_revision_and_retraction(self):
        m = self.m
        self.assertFalse(m.search("Atlas", **S)["context"])
        self.assertEqual(len(self.bank.calls), 1)
        a = m.import_external(self.backend, "Atlas", **S)["results"][0]
        self.assertEqual(a["role"], "tool")
        self.assertEqual(
            m.import_external(self.backend, "Atlas", **S)["results"][0]["event"],
            "UNCHANGED",
        )
        self.assertIn("black", m.search("Atlas", **S)["context"])
        self.assertRaises(ValueError, m.search, "Atlas", as_of=1, **S)
        self.bank.items[0].text = "Atlas blue"
        self.assertFalse(m.search("Atlas", **S)["context"])
        self.assertRaises(ValueError, m.import_external, self.backend, "Atlas", **S)
        m.import_external(self.backend, "Atlas", on_conflict="replace", **S)
        self.assertIn("blue", m.search("Atlas", **S)["context"])
        self.assertEqual(len(m.history(a["id"], **S)), 2)
        self.bank.items.clear()
        self.assertFalse(m.search("Atlas", **S)["context"])
        self.assertRaises(ValueError, m.add, "fake", key=a["key"], **S)

    def test_fusion_does_not_resurrect_external_or_foreign_data(self):
        def local(req):
            self.assertEqual([r.text for r in req.records], ["local"])
            return ((req.records[0].id, 1),)

        engine = EngineSpec(
            "fusion",
            "1",
            retriever=external_retriever(
                self.backend, local=Component("retriever", "only", "1", local)
            ),
            compiler=ordered_compiler(),
        )
        m = self.m
        m.register_engine(engine)
        m.import_external(self.backend, "Atlas", **S)
        m.import_external(self.backend, "Atlas", instance="second", **S)
        m.add("local", **S)
        both = m.search("Atlas", engine="fusion", **S)
        self.assertEqual(len(both["results"]), 2)
        self.bank.items.clear()
        self.assertEqual(
            m.search("Atlas", engine="fusion", **S)["context"], "user: local"
        )

    def test_everos_scopes_and_flush(self):
        c = Ever()
        n = open_engine("everos", client=c)
        receipt = n.add("Atlas", **S)["results"][0]
        self.assertEqual(receipt["status"], "extracted")
        self.assertEqual(receipt["search_visibility"], "unverified")
        self.assertEqual(c.calls[0][1]["session_id"], c.calls[1][1]["session_id"])
        self.assertFalse(n.search("Atlas", **S)["results"])
        owner = namespace("alice", "desk")
        c.rows.append(
            dict(
                id="e1",
                app_id="opencma",
                user_id=owner,
                project_id=owner,
                episode="Atlas",
                score=0.9,
            )
        )
        self.assertEqual(n.search("Atlas", **S)["results"][0]["score"], 0.9)
        self.assertRaises(PermissionError, n.search, "Atlas", user_id="alien")
        c.rows *= 2
        self.assertRaises(ValueError, n.search, "Atlas", **S)

    def test_failed_flush_keeps_receipt(self):
        from cma import WriteUnconfirmed

        c = Ever()
        first = c.post

        def flaky(path, json):
            if path.endswith("/flush"):
                raise TimeoutError("contains provider details")
            return first(path, json)

        with patch.object(c, "post", side_effect=flaky):
            with self.assertRaises(WriteUnconfirmed) as result:
                open_engine("everos", client=c).add("private", **S)
        self.assertEqual(result.exception.session_id, c.calls[0][1]["session_id"])
        self.assertNotIn("private", str(result.exception))
        self.assertEqual(len(c.calls), 1)

    def test_inventory_cannot_bypass_live_validation(self):
        from cma import MemoryRouter, Route

        self.m.import_external(self.backend, "Atlas", **S)
        self.bank.items.clear()
        app = MemoryRouter(
            {"mixed": self.m, "n": Route(self.backend, search_only=True)}
        ).bind(**S, write=True)
        self.assertFalse(app.search("Atlas", engine="mixed")["results"])
        self.assertRaises(PermissionError, app.get_all, engine="mixed")
        self.assertRaises(PermissionError, app.add, "text", engine="n")

    def test_async_import(self):
        async def run():
            async with AsyncMemory(
                ":memory:", retriever=external_retriever(self.backend)
            ) as m:
                await m.import_external(self.backend, "Atlas", **S)
                result = await m.search("Atlas", **S)
                self.assertIn("black", result["context"])

        asyncio.run(run())
