import importlib.util
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor

from cma import EngineSpec, Memory, MemoryRouter, ProviderUnavailable, Route
from cma.components import ordered_compiler


class Backend:
    name = "other"

    def __init__(self):
        self.calls = []
        self.error = None

    def search(self, q, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return dict(
            results=[], usage=dict(prompt_tokens=3, completion_tokens=2, total_tokens=5)
        )

    def add(self, text, **kwargs):
        return self.search(text, **kwargs)


class TestRouter(unittest.TestCase):
    def setUp(self):
        self.native = Backend()
        self.m = m = Memory(
            ":memory:", engines=[EngineSpec("tiny", "1", compiler=ordered_compiler())]
        )
        self.addCleanup(m.close)
        self.router = MemoryRouter(
            {
                "local/cma": m,
                "local/tiny": Route(m, engine="tiny", writable=False),
                "third": self.native,
            },
            default="local/cma",
        )
        self.app = self.router.bind(user_id="me", thread_id="a", write=True)
        self.read = self.router.bind(user_id="me", thread_id="a", allow=["local/tiny"])
        self.app.add("Atlas black")

    def test_bound_and_pinned(self):
        self.assertEqual(list(self.read.catalog()["engines"]), ["local/tiny"])
        self.assertRaises(PermissionError, self.read.add, "x")
        self.assertRaises(PermissionError, self.read.search, "x", engine="third")
        self.assertRaises(PermissionError, self.app.add, "x", engine="local/tiny")
        self.assertRaises(PermissionError, self.read.search, "x", fallback=["third"])
        self.assertFalse(self.native.calls)
        self.m.set_engine("tiny")
        self.assertEqual(self.app.search("Atlas")["policy"], "r33")
        output = self.read.search("Atlas")
        self.assertEqual(output["routing"]["engine"], "local/tiny")
        self.assertEqual(output["route"], "ordered")
        self.assertEqual(len(self.read.get_all()["results"]), 1)
        self.assertFalse(self.router.bind(user_id="someone").search("Atlas")["results"])

    def test_transport_failover_only(self):
        for exc in [TimeoutError(), ConnectionError(), ProviderUnavailable()]:
            self.native.error = exc
            r = self.app.search("Atlas", engine="third", fallback=["local/cma"])
            self.assertEqual(
                [a["status"] for a in r["routing"]["attempts"]], ["unavailable", "ok"]
            )
            self.assertIn("black", r["context"])
        for exc in [ValueError(), PermissionError(), RuntimeError()]:
            self.native.error = exc
            self.assertRaises(
                type(exc), self.app.search, "x", engine="third", fallback=["local/cma"]
            )
        self.assertEqual(self.app.usage()["third"]["failures"], 6)
        self.native.error = None
        self.assertFalse(
            self.app.search("Atlas", engine="third", fallback=["local/cma"])["results"]
        )
        self.assertEqual(self.app.usage()["local/cma"]["requests"], 4)
        self.assertEqual(self.app.usage()["third"]["reported_tokens"], 5)
        self.assertIsNone(self.app.usage()["local/cma"]["reported_tokens"])
        self.assertNotIn("Atlas", str(self.app.usage()))

    def test_managed_filters_require_support_on_every_route(self):
        where = {"priority": {"$gte": 4}}
        self.m.add(
            "Atlas graphics", metadata={"priority": 4}, user_id="me", thread_id="a"
        )
        self.assertEqual(len(self.app.get_all(where=where)["results"]), 1)
        self.assertIn("graphics", self.app.search("Atlas", where=where)["context"])
        self.assertNotIn("black", self.app.search("Atlas", where=where)["context"])
        self.assertFalse(self.app.catalog()["engines"]["third"]["metadata_filters"])
        self.assertRaises(
            ValueError, self.app.search, "private", where=where, fallback=["third"]
        )
        self.assertRaises(
            ValueError, self.app.search, "private", where=where, engine="third"
        )
        self.assertFalse(self.native.calls)

    def test_hindsight_one_loop_across_gateway_workers(self):
        import asyncio
        import sys
        from types import SimpleNamespace
        from unittest.mock import patch

        from cma import HindsightSession

        loops = []

        class Client:
            def __init__(self, **kwargs):
                loops.append(asyncio.get_event_loop())

            def recall(self, **opts):
                loops.append(asyncio.get_event_loop())
                return 1

            retain = recall
            close = recall

        with patch.dict(
            sys.modules, hindsight_client=SimpleNamespace(Hindsight=Client)
        ):
            with HindsightSession(base_url="test") as h:
                h.retain()
                with ThreadPoolExecutor(4) as pool:
                    self.assertEqual(sum(pool.map(lambda i: h.recall(), range(8))), 8)
            h.close()
            self.assertRaises(RuntimeError, h.recall)
        self.assertEqual(len(loops), 11)
        self.assertEqual(len(set(loops)), 1)
        self.assertTrue(loops[0].is_closed())

    def test_native_capability_can_restrict_grants(self):
        self.native.supported_operations = ("search",)
        self.assertEqual(
            self.app.catalog()["engines"]["third"]["operations"], ["search"]
        )
        self.assertRaises(PermissionError, self.app.add, "x", engine="third")
        self.assertFalse(self.native.calls)

    def test_one_write_attempt(self):
        self.native.error = TimeoutError("uncertain")
        self.assertRaises(TimeoutError, self.app.add, "private", engine="third")
        self.assertEqual(len(self.native.calls), 1)
        self.assertEqual(self.native.calls[0], dict(user_id="me", thread_id="a"))
        self.assertEqual(len(self.app.get_all()["results"]), 1)

    def test_concurrent_usage(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(lambda i: self.app.search("x", engine="third"), range(50)))
        self.assertEqual(self.app.usage()["third"]["reported_tokens"], 250)
        self.assertFalse(self.read.usage())

    def test_bad_config_and_prevalidation(self):
        self.assertRaises(ValueError, MemoryRouter, {"../x": self.m})
        self.assertRaises(ValueError, self.router.bind, user_id="x", allow=[])
        self.assertRaises(
            ValueError, self.app.search, "x", engine="third", fallback=["third"]
        )
        self.assertRaises(
            PermissionError, self.app.search, "x", engine="third", fallback=["missing"]
        )
        self.assertRaises(PermissionError, self.app.answer, "x", engine="third")
        self.assertFalse(self.native.calls)

    @unittest.skipUnless(
        importlib.util.find_spec("fastapi") and importlib.util.find_spec("httpx"),
        "server extra",
    )
    def test_gateway(self):
        from fastapi.testclient import TestClient

        from cma.gateway import create_gateway

        r, w = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with TestClient(create_gateway({r: self.read, w: self.app})) as c:
            self.assertEqual(c.get("/v1/usage").status_code, 401)
            c.headers["Authorization"] = "Bearer " + r
            catalog = c.get("/v1/engines")
            self.assertEqual(catalog.headers["cache-control"], "no-store")
            self.assertNotIn("third", catalog.text)
            self.assertEqual(
                c.post("/v1/memories", json={"text": "red"}).status_code, 403
            )
            self.assertEqual(
                c.post(
                    "/v1/search", json={"query": "q", "engine": "third"}
                ).status_code,
                403,
            )
            self.assertEqual(
                c.post(
                    "/v1/search", json={"query": "q", "user_id": "other"}
                ).status_code,
                422,
            )
            self.assertIn(
                "black", c.post("/v1/search", json={"query": "Atlas"}).json()["context"]
            )
            c.headers["Authorization"] = "Bearer " + w
            self.assertEqual(
                c.post("/v1/memories", json={"text": "travel"}).status_code, 200
            )
            self.assertEqual(len(c.post("/v1/list", json={}).json()["results"]), 2)
            where = {"color": {"$exists": True}}
            self.assertEqual(
                c.post("/v1/list", json={"where": where}).json()["results"], []
            )
            self.assertEqual(
                c.post("/v1/search", json={"query": "Atlas", "where": where}).json()[
                    "results"
                ],
                [],
            )
            self.assertEqual(
                c.post(
                    "/v1/search",
                    json={"query": "Atlas", "where": where, "fallback": ["third"]},
                ).status_code,
                422,
            )
            from cma import WriteUnconfirmed

            self.native.error = WriteUnconfirmed("memcog", "a" * 32)
            receipt = c.post(
                "/v1/memories", json=dict(text="sensitive", engine="third")
            )
            self.assertEqual(receipt.status_code, 502)
            self.assertEqual(
                receipt.json(),
                dict(error="write_unconfirmed", provider="memcog", session_id="a" * 32),
            )
            self.native.error = TimeoutError("do not leak")
            failed = c.post("/v1/search", json={"query": "q", "engine": "third"})
            self.assertEqual(failed.status_code, 503)
            self.assertNotIn("do not leak", failed.text)
            result = c.post(
                "/v1/search",
                json={"query": "Atlas", "engine": "third", "fallback": ["local/cma"]},
            )
            self.assertIn("black", result.json()["context"])
            self.assertEqual(c.get("/v1/usage").json()["third"]["failures"], 3)
