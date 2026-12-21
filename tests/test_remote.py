import importlib.util
import secrets
import unittest

from cma import ROUTER_API, RouterClient, WriteUnconfirmed


class Remote(unittest.TestCase):
    def test_check_connection_parameters_before_import(self):
        token = secrets.token_urlsafe(32)
        for url in [
            "http://remote.example",
            "http://127.0.0.1@remote.example",
            "ftp://localhost",
            "https://user:pass@example.org",
            "https://host?token=1",
            "https://a\\b",
            "http://127.0.0.1#host",
        ]:
            self.assertRaises(ValueError, RouterClient, url, token=token)
        self.assertRaises(ValueError, RouterClient, "https://host", token="bad")
        for t in [0, False, float("nan"), float("inf")]:
            self.assertRaises(
                ValueError, RouterClient, "https://host", token=token, timeout=t
            )

    @unittest.skipUnless(importlib.util.find_spec("httpx"), "router extra")
    def test_remote_contract(self):
        import json
        from unittest.mock import patch

        import httpx

        token = secrets.token_urlsafe(32)
        calls = []

        def serve(req):
            self.assertEqual(req.headers["Authorization"], "Bearer " + token)
            calls.append(
                (req.url.path, json.loads(req.content) if req.content else None)
            )
            if req.url.path.endswith("/engines"):
                return httpx.Response(200, json={"api_version": ROUTER_API + 1})
            if (
                req.url.path.endswith("/memories")
                and json.loads(req.content)["text"] == "partial"
            ):
                return httpx.Response(
                    502,
                    json=dict(
                        error="write_unconfirmed",
                        provider="everos",
                        session_id="1" * 32,
                    ),
                )
            if req.url.path.endswith("/memories"):
                return httpx.Response(
                    307, headers={"Location": "https://another.invalid"}
                )
            return httpx.Response(200, json={"routing": {"api_version": ROUTER_API}})

        client = httpx.Client

        def make(**options):
            self.assertFalse(options["trust_env"])
            self.assertFalse(options["follow_redirects"])
            return client(transport=httpx.MockTransport(serve), **options)

        with (
            patch("httpx.Client", make),
            RouterClient("https://host/path/", token=token) as c,
        ):
            self.assertRaises(ValueError, c.catalog)
            self.assertRaises(httpx.HTTPStatusError, c.add, "Atlas")
            self.assertRaises(WriteUnconfirmed, c.add, "partial")
            c.answer("question", engine="a")
            c.search("q", fallback=["x"], where={"q": 1})
            self.assertRaises(ValueError, c.search, "q", fallback="x")
            self.assertRaises(TypeError, c.search, "q", user_id="other")
            c.get_all()
            c.usage()
        self.assertEqual(
            [p for p, _ in calls],
            [
                "/path/v1/" + k
                for k in (
                    "engines",
                    "memories",
                    "memories",
                    "answer",
                    "search",
                    "list",
                    "usage",
                )
            ],
        )
        self.assertEqual(calls[4][1]["where"], {"q": 1})
        self.assertEqual(calls[4][1]["fallback"], ["x"])
