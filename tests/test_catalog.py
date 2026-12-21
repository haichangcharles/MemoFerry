import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
from pathlib import Path

from cma import HybridEngine, Marketplace, open_engine
from cma.catalog import Catalog, approve
from cma.http_form import JsonSearch, endpoint


class CatalogTest(unittest.TestCase):
    def test_offline_and_changed_package(self):
        catalog = Catalog()
        with open_engine("otter/cma", registry=catalog.registry("otter")) as engine:
            engine.add("Atlas black", user_id="me")
            self.assertIn("black", engine.search("Atlas", user_id="me")["context"])
        with tempfile.TemporaryDirectory() as d:
            name = "otter"
            row = catalog.items[name]
            local = Path(d) / row["filename"]
            m = Marketplace(d)
            m.publish(catalog.roots[name] / row["filename"])
            approve(d, row["sha256"], database="path")
            self.assertEqual(
                json.loads((Path(d) / "catalog.json").read_text())["providers"][0][
                    "name"
                ],
                name,
            )
            catalog.roots[name] = Path(d)
            local.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "changed"):
                catalog.registry(name)
            with self.assertRaisesRegex(ValueError, "collision"):
                Catalog(d)

    def test_hosts(self):
        for bad in [
            "https://untrusted.example",
            "http://localhost@other",
            "http://127.0.0.1?password=test",
            "http://api.example",
            "file:///tmp/abc",
        ]:
            with self.assertRaises(ValueError):
                endpoint(bad, ["api.example"])
        self.assertEqual(
            endpoint("https://api.example/", ["api.example"]), "https://api.example"
        )

    @unittest.skipUnless(find_spec("httpx"), "router extra")
    def test_nonconforming_rest_api(self):
        class Service(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                assert set(data) == {"q", "principal", "space", "n"}
                self.send_response(200)
                self.end_headers()
                owner = "other" if data["q"] == "leak" else data["principal"]
                self.wfile.write(
                    json.dumps(
                        {
                            "page": {
                                "rows": [
                                    {
                                        "key": "id1",
                                        "record": {"body": "Atlas black"},
                                        "owner": owner,
                                        "room": data["space"],
                                    }
                                ]
                            }
                        }
                    ).encode()
                )

        server = ThreadingHTTPServer(("127.0.0.1", 0), Service)
        self.addCleanup(server.server_close)
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        self.addCleanup(server.shutdown)
        api = JsonSearch(
            url=f"http://127.0.0.1:{server.server_port}/query",
            query="q",
            user="principal",
            thread="space",
            count="n",
            results="page.rows",
            key="key",
            text="record.body",
            result_user="owner",
            result_thread="room",
        )
        self.addCleanup(api.close)
        self.assertEqual(api.search("Atlas", user_id="me")["results"][0]["id"], "id1")
        self.assertIn(
            "black", HybridEngine(api).search("Atlas", user_id="me")["context"]
        )
        with self.assertRaises(PermissionError):
            api.search("leak", user_id="me")

    @unittest.skipUnless(find_spec("httpx"), "router extra")
    def test_writes_require_path_and_scope(self):
        from unittest.mock import patch

        from cma import WriteUnconfirmed

        url = "http://127.0.0.1:8760/find"
        for path in ("//other/add", "/../write", "/find", "https://example.com/add"):
            self.assertRaises(ValueError, JsonSearch, url=url, write_path=path)
        reader = JsonSearch(url=url)
        self.addCleanup(reader.close)
        self.assertRaises(PermissionError, reader.add, "note", user_id="u")
        writer = JsonSearch(
            url=url, write_path="/notes", content="line", receipt="stored.id"
        )
        self.addCleanup(writer.close)
        with patch.object(
            writer,
            "_post",
            return_value={
                "stored": {"id": "x"},
                "user_id": "outside",
                "thread_id": "default",
            },
        ) as call:
            self.assertRaises(WriteUnconfirmed, writer.add, "note", user_id="u")
            call.assert_called_once_with(
                "http://127.0.0.1:8760/notes",
                {"line": "note", "user_id": "u", "thread_id": "default"},
            )
        with patch.object(
            writer,
            "_post",
            return_value={
                "stored": {"id": "x"},
                "user_id": "u",
                "thread_id": "default",
            },
        ):
            self.assertEqual(writer.add("note", user_id="u")["results"][0]["id"], "x")
