import asyncio
import importlib.util
import secrets
import unittest

from cma import Component, Memory, WriteOp, WriterSpec
from cma.access import Access


def writer(req):
    return (WriteOp("color", req.text, 0),)


def reflect(req):
    return (dict(action="DEACTIVATE", thread=req.thread_id, source="color.v1"),)


class PlannerService(unittest.TestCase):
    def setUp(self):
        self.m = m = Memory(
            ":memory:",
            writer=WriterSpec("fixture", "v1", writer, 1),
            reflector=Component("reflector", "reflect", "v1", reflect),
        )
        self.addCleanup(m.close)
        self.scope = dict(user_id="u", thread_id="poster")
        self.write = Access("u", ("poster", "other"), True)
        self.read = Access("u", ("poster",))

    @unittest.skipUnless(
        importlib.util.find_spec("fastapi") and importlib.util.find_spec("httpx"),
        "server extra",
    )
    def test_bound_rest(self):
        from fastapi.testclient import TestClient

        from cma.service import create_app

        r, w = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        grants = {r: self.read, w: self.write}
        headers = {"Authorization": "Bearer " + w}
        readonly = {"Authorization": "Bearer " + r}
        base = "/v1/agent/"
        body = dict(text="black", thread="poster")
        with TestClient(create_app(self.m, grants)) as c:
            self.assertEqual(
                c.post(base + "plan", headers=headers, json=body).status_code, 404
            )
        with TestClient(create_app(self.m, grants, enable_planning=True)) as c:

            def send(payload, url="plan", h=headers):
                return c.post(base + url, json=payload, headers=h)

            self.assertEqual(send(body, h=readonly).status_code, 403)
            self.assertEqual(send(dict(body, engine="attacker")).status_code, 422)
            self.assertEqual(send(dict(body, thread="private")).status_code, 403)
            p = send(body).json()
            self.assertFalse(p["applied"])
            self.assertFalse(self.m.graph(**self.scope)["nodes"])
            proposal = dict(plan=p["plan"], token=p["token"])
            self.assertEqual(send(proposal, "apply").status_code, 409)
            proposal["thread"] = "poster"
            self.assertEqual(send(proposal, "apply", readonly).status_code, 403)
            self.assertTrue(send(proposal, "apply").json()["applied"])
            self.assertEqual(send(proposal, "apply").status_code, 409)
            self.assertEqual(send({}, "reflect/poster", readonly).status_code, 403)
            p = send({}, "reflect/poster").json()
            self.assertTrue(self.m.search("black", **self.scope)["context"])
            self.assertTrue(
                send(
                    dict(plan=p["plan"], token=p["token"], thread="poster"), "apply"
                ).json()["applied"]
            )
            self.assertFalse(self.m.search("black", **self.scope)["context"])
            self.assertEqual(
                self.m.events(**self.scope)[0]["details"]["actor"], "agent"
            )

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "mcp extra")
    def test_bound_mcp(self):
        from mcp.shared.memory import create_connected_server_and_client_session

        from cma.mcp_server import create_server

        async def run():
            for grant, enabled in [
                (self.write, False),
                (self.read, True),
                (self.write, True),
            ]:
                server = create_server(self.m, grant, enable_planning=enabled)
                async with create_connected_server_and_client_session(
                    server
                ) as session:
                    names = {t.name for t in (await session.list_tools()).tools}
                    if not (grant.write and enabled):
                        self.assertFalse({"plan_turn", "reflect"} & names)
                        continue
                    args = dict(thread="poster", text="black")
                    bad = await session.call_tool(
                        "plan_turn", dict(args, thread="private")
                    )
                    self.assertTrue(bad.isError)
                    for fn, params in [
                        ("plan_turn", args),
                        ("reflect", dict(thread="poster")),
                    ]:
                        p = await session.call_tool(fn, params)
                        self.assertFalse(p.isError)
                        proposal = p.structuredContent
                        self.assertFalse(proposal["applied"])
                        out = await session.call_tool(
                            "apply_plan",
                            dict(
                                thread="poster",
                                plan=proposal["plan"],
                                token=proposal["token"],
                            ),
                        )
                        self.assertFalse(out.isError)
            self.assertFalse(self.m.search("black", **self.scope)["context"])

        asyncio.run(run())
