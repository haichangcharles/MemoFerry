import json
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

from cma.studio import Studio

API = find_spec("fastapi") and find_spec("httpx")


class Workspace(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name)
        self.file = self.path / ".claude/settings.json"
        self.file.parent.mkdir()
        cmd = {"command": "save-memory TOKEN_FIXTURE", "type": "command"}
        group = {"hooks": [cmd, cmd, dict(cmd, timeout=2), {"command": "other"}]}
        self.raw = json.dumps(dict(hooks={"Stop": [group, {"hooks": [cmd]}]})).encode()
        self.file.write_bytes(self.raw)
        self.s = self.new()

    def new(self):
        s = Studio(self.path / "store", project=self.path)
        self.addCleanup(s.close)
        return s

    def test_review_undo(self):
        s = self.s

        def report():
            v = s.diagnose()["project_check"]
            self.assertNotIn("TOKEN_FIXTURE", json.dumps(v))
            return v["files"][0]

        r = report()
        self.assertEqual(r["repair"]["remove"], 1)
        args = dict(file=r["file"], review_id=r["repair"]["review_id"])
        self.file.write_bytes(self.raw + b" ")
        with self.assertRaises(ValueError):
            s.diagnose("fix", **args)
        self.file.write_bytes(self.raw)
        s.diagnose("fix", **args)
        reduced = self.file.read_bytes()
        self.assertEqual(
            [len(g["hooks"]) for g in json.loads(reduced)["hooks"]["Stop"]], [3, 1]
        )
        args["review_id"] = report()["undo_id"]
        self.file.write_bytes(reduced + b" ")
        with self.assertRaises(ValueError):
            s.diagnose("undo", **args)
        self.file.write_bytes(reduced)
        s.diagnose("undo", **args)
        self.assertEqual(self.file.read_bytes(), self.raw)
        with self.assertRaises(ValueError):
            s.diagnose("fix", file="../example", review_id="0" * 64)

    def test_doctor(self):
        s = self.s
        s.configure("otter", {})
        s.add("private")
        s.add("private", engine="cma/local")
        s.add("private", engine="otter/cma")
        self.assertEqual(s.state()["health"]["repeats"], {"otter": 1})
        s.disconnect("otter")
        self.assertIn("otter", s.state()["health"]["detached"])
        self.assertNotIn("private", json.dumps(s.state()["health"]))
        self.assertNotIn("health", s.catalog())

    @unittest.skipUnless(API, "Studio extras")
    def test_doctor_grant(self):
        from fastapi.testclient import TestClient

        from cma.studio_app import create_studio

        with TestClient(
            create_studio(self.s, "a" * 32, client_token="b" * 32),
            base_url="http://localhost",
        ) as c:
            for k, code in [("b", 403), ("a", 200)]:
                r = c.post(
                    "/studio/doctor/scan",
                    json={},
                    headers={"Authorization": "Bearer " + k * 32},
                )
                self.assertEqual(r.status_code, code)
                self.assertNotIn("TOKEN_FIXTURE", r.text)
