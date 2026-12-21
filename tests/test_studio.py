import json
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from cma.studio import Studio


class StudioTest(unittest.TestCase):
    def test_one_click_and_reopen(self):
        with tempfile.TemporaryDirectory() as d:
            with Studio(d) as studio:
                studio.configure("otter", {})
                studio.add("Atlas black")
                studio.select("otter/cma")
                self.assertIn("black", studio.search("Atlas")["context"])
                self.assertFalse(studio.search("Atlas", engine="cma/local")["results"])
                with self.assertRaises(ValueError):
                    studio.configure(
                        "everos", {"url": "http://invalid.invalid", "token": "secret"}
                    )
                self.assertEqual(studio.catalog()["default"], "otter/cma")
            with Studio(d) as studio:
                self.assertIn("black", studio.search("Atlas")["context"])
                studio.disconnect("otter")
                with self.assertRaises(ValueError):
                    studio.add("blocked")
                studio.configure("otter", {})
                self.assertEqual(len(studio.search("Atlas")["results"]), 1)
            with Studio(d, user_id="other") as other:
                self.assertNotIn("otter/native", other.catalog()["engines"])
                other.configure("otter", {})
                self.assertFalse(other.search("Atlas")["results"])

    def test_batch_rollback_and_secret(self):
        class Fake:
            name = "everos"

            def search(self, *a, **kw):
                return {"results": []}

            def add(self, *a, **kw):
                raise AssertionError("no writes")

        with tempfile.TemporaryDirectory() as d:
            with Studio(d) as studio:
                with self.assertRaises(ValueError):
                    studio.connect_many({"otter": {}, "everos": {"invalid": "option"}})
                self.assertEqual(list(studio.catalog()["engines"]), ["cma/local"])
                with patch.object(
                    studio,
                    "_open",
                    side_effect=lambda k, v: (
                        Fake() if k == "everos" else Studio._open(studio, k, v)
                    ),
                ):
                    state = studio.connect_many(
                        {"everos": {"token": "private-credential"}, "otter": {}}, True
                    )
                self.assertEqual(state["default"], "everos/cma")
                self.assertNotIn("private-credential", json.dumps(state))
                self.assertNotIn(
                    "private-credential", next(Path(d).glob("*.json")).read_text()
                )
            with Studio(d) as studio:
                self.assertIsNone(studio.catalog()["default"])
                self.assertIn("everos", studio.state()["reconnect"])
                self.assertIn("otter/native", studio.catalog()["engines"])

    @unittest.skipUnless(find_spec("fastapi") and find_spec("httpx"), "studio extra")
    def test_admin_and_client(self):
        from fastapi.testclient import TestClient

        from cma.studio_app import create_studio

        with tempfile.TemporaryDirectory() as d, Studio(d) as studio:
            admin = "x" * 33
            client = "y" * 33
            app = create_studio(studio, admin, client_token=client)
            with TestClient(app, base_url="http://127.0.0.1") as api:
                self.assertEqual(api.get("/studio").status_code, 403)
                self.assertEqual(
                    api.get("/", headers={"Host": "example.com"}).status_code, 403
                )
                api.headers["Authorization"] = "Bearer " + client
                self.assertEqual(
                    api.post("/studio/connect", json={"name": "otter"}).status_code, 403
                )
                self.assertEqual(api.get("/v1/engines").status_code, 200)
                api.headers["Authorization"] = "Bearer " + admin
                self.assertEqual(
                    api.get(
                        "/studio", headers={"Origin": "https://example.com"}
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    api.post(
                        "/studio/connect",
                        json={"name": "otter", "values": {"path": "forbidden"}},
                    ).status_code,
                    422,
                )
                self.assertEqual(
                    api.post(
                        "/studio/batch",
                        json={"name": "batch", "sources": {"otter": {}}},
                    ).status_code,
                    200,
                )
                self.assertEqual(
                    api.post("/studio/select", json={"name": "otter/cma"}).status_code,
                    200,
                )
                api.headers["Authorization"] = "Bearer " + client
                self.assertEqual(
                    api.post("/v1/search", json={"query": "a"}).json()["routing"][
                        "engine"
                    ],
                    "otter/cma",
                )


class Shutdown(unittest.TestCase):
    @unittest.skipUnless(find_spec("fastapi") and find_spec("httpx"), "studio extra")
    def test_server_lifespan_releases_workspace_before_return(self):
        from fastapi.testclient import TestClient
        from cma.studio_app import create_studio, _own_lifetime

        with tempfile.TemporaryDirectory() as directory, Studio(directory) as s:
            app = create_studio(s, "k" * 42)
            _own_lifetime(app, s)
            with TestClient(app, base_url="http://127.0.0.1"):
                self.assertFalse(s._closed)
            self.assertTrue(s._closed)
            self.assertFalse(s._stacks)

    def test_shutdown_after_independent_failure(self):
        from contextlib import ExitStack

        with tempfile.TemporaryDirectory() as directory, Studio(directory) as s:
            done = []
            clean = ExitStack()
            clean.callback(done.append, "clean")
            broken = ExitStack()

            def stop():
                raise RuntimeError("stop failed")

            broken.callback(stop)
            s._stacks.update(good=clean, bad=broken)
            with self.assertRaisesRegex(RuntimeError, "stop failed"):
                s.close()
            self.assertEqual(done, ["clean"])
            self.assertFalse(s._stacks)
