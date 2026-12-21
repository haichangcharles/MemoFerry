import asyncio
import importlib.util
import secrets
import unittest

from cma import Memory
from cma.access import Access


class Service(unittest.TestCase):
    def setUp(self):
        self.m = m = Memory(":memory:", record_reads=True)
        self.addCleanup(m.close)
        self.scope = {"user_id": "a", "thread_id": "poster"}
        m.add("poster red", key="color", **self.scope)
        m.add("poster secret", user_id="b", thread_id="poster")
        self.read = Access("a", ("poster",))
        self.write = Access("a", ("poster", "finance"), True)
        self.plan = {
            "operations": [
                {
                    "action": "SUPERSEDE",
                    "thread": "poster",
                    "key": "color",
                    "value": "black",
                }
            ]
        }

    def test_scoped_trace(self):
        self.m.search("poster", **self.scope)
        events = self.m.events(**self.scope)
        self.assertEqual(events[0]["id"], self.m.explain()["event_id"])
        self.assertGreaterEqual(events[0]["details"]["elapsed_ms"], 0)
        self.assertNotIn("poster red", str(events))
        self.assertNotIn("secret", str(events))
        self.assertFalse(self.m.events(user_id="b", thread_id="poster"))

    @unittest.skipUnless(
        importlib.util.find_spec("fastapi") and importlib.util.find_spec("httpx"),
        "server extra",
    )
    def test_api(self):
        from fastapi.testclient import TestClient

        from cma.service import create_app

        k1, k2 = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        r, w = ({"Authorization": "Bearer " + k} for k in (k1, k2))
        with TestClient(create_app(self.m, {k1: self.read, k2: self.write})) as client:
            home = client.get("/")
            self.assertIn("Context Map", home.text)
            self.assertIn(
                "frame-ancestors 'none'", home.headers["content-security-policy"]
            )
            self.assertNotIn(k1, home.text)
            self.assertNotIn("poster secret", home.text)
            url = "/v1/threads/poster/"
            self.assertEqual(client.get(url + "map").status_code, 401)
            self.assertEqual(
                client.get("/v1/threads/finance/map", headers=r).status_code, 403
            )
            self.assertEqual(
                client.post(
                    url + "memories", headers=r, json={"key": "x", "text": "a"}
                ).status_code,
                403,
            )
            bad = client.post(
                url + "search", headers=r, json={"query": "x", "user_id": "b"}
            )
            self.assertEqual(bad.status_code, 422)
            self.assertNotIn("user_id", bad.text)
            out = client.post(url + "search", headers=r, json={"query": "poster"})
            self.assertEqual(out.status_code, 200)
            self.assertNotIn("secret", out.text)
            self.assertEqual(out.headers["cache-control"], "no-store")
            self.assertEqual(
                client.post(
                    url + "feedback/" + out.json()["trace"]["event_id"],
                    headers=w,
                    json={"rating": 1},
                ).status_code,
                200,
            )
            pre = client.post(
                "/v1/plans/preview", headers=w, json={"plan": self.plan}
            ).json()
            body = dict(plan=self.plan, token=pre["token"])
            self.assertEqual(
                client.post("/v1/plans/apply", headers=w, json=body).status_code, 200
            )
            self.assertEqual(
                client.post("/v1/plans/apply", headers=w, json=body).status_code, 409
            )
            self.assertEqual(
                client.post(
                    url + "memories",
                    headers=w,
                    json={"key": "x", "text": "ok", "expected_revision": 0},
                ).status_code,
                200,
            )

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "mcp extra")
    def test_mcp(self):
        from mcp.shared.memory import create_connected_server_and_client_session

        from cma.mcp_server import create_server

        async def run():
            for access in (self.read, self.write):
                server = create_server(self.m, access)
                async with create_connected_server_and_client_session(
                    server
                ) as session:
                    tools = {tool.name for tool in (await session.list_tools()).tools}
                    self.assertEqual("remember" in tools, access.write)
                    result = await session.call_tool(
                        "recall", dict(thread="poster", query="poster")
                    )
                    self.assertFalse(result.isError)
                    self.assertNotIn("secret", str(result.content))
                    if access.write:
                        pre = await session.call_tool(
                            "preview_plan", dict(plan=self.plan)
                        )
                        self.assertFalse(pre.isError)
                        out = await session.call_tool(
                            "apply_plan",
                            dict(plan=self.plan, token=pre.structuredContent["token"]),
                        )
                        self.assertFalse(out.isError)

        asyncio.run(run())
