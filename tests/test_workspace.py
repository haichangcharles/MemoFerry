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

    def seed(self):
        s = self.s
        s.add("Atlas.color=red")
        s.add("Atlas owner Iris")
        s.configure("otter", {}, hybrid=True)
        s.add("Atlas.color=black")
        s.add("Atlas owner Iris")
        return dict(source="otter/cma", target="cma/local")

    def approve(self, **args):
        r = self.s.migrate("preview", **args)
        return dict(
            args,
            approve=True,
            review_id=r["review_id"],
            selected=[row["ref"] for row in r["rows"] if "source" in row["sides"]],
        )

    def test_roundtrip(self):
        s = self.s
        args = self.seed()
        r = s.migrate("preview", **args)
        self.assertEqual((r["duplicates"], r["conflicts"]), (1, 1))
        choices = self.approve(**args)
        with self.assertRaises(ValueError):
            s.migrate("apply", **dict(choices, approve=False))
        with self.assertRaises(ValueError):
            s.migrate("apply", **dict(choices, selected=[x["ref"] for x in r["rows"]]))
        result = s.migrate("apply", **choices)
        branch = result["default"]
        self.assertTrue(branch.endswith("/local"))
        s.add("Atlas updated after migration")
        self.assertEqual(
            {r["memory"] for r in s.get_all()["results"]},
            {"Atlas.color=black", "Atlas owner Iris", "Atlas updated after migration"},
        )
        self.assertIn("red", s.search("Atlas", engine="cma/local")["context"])
        self.assertEqual(s.migrate("rollback", source=branch)["default"], "otter/cma")
        self.assertEqual(len(s.get_all(engine="otter/native")["results"]), 2)
        with self.assertRaises(ValueError):
            s.migrate("apply", **choices)
        s.close()
        resumed = self.new()
        self.assertEqual(resumed.catalog()["default"], "otter/cma")
        resumed.select(branch)
        self.assertIn("updated", resumed.search("Atlas")["context"])
        self.assertEqual(
            resumed.migrate("rollback", source=branch)["default"], "otter/cma"
        )

    def test_reverse_copy_and_failure(self):
        from unittest.mock import patch

        s = self.s
        self.seed()
        s.select("cma/local")
        choices = self.approve(source="cma/local", target="otter/native")
        with patch.object(s, "_save", side_effect=OSError):
            with self.assertRaises(OSError):
                s.migrate("apply", **choices)
        self.assertFalse(s.state()["trials"])
        self.assertFalse(list(s.root.glob("trials/*/trial-*")))
        out = s.migrate("apply", **choices)
        trial = out["trials"][0]
        self.assertEqual(len(s.get_all()["results"]), 2)
        s.select(trial["name"] + "/cma")
        self.assertIn("red", s.search("Atlas")["context"])
        s.migrate("rollback", source=s.catalog()["default"])
        self.assertEqual(s.catalog()["default"], "cma/local")

    def test_stale_and_scope(self):
        s = self.s
        args = self.seed()
        c = self.approve(**args)
        s.add("late arrival", engine="cma/local")
        with self.assertRaises(ValueError):
            s.migrate("apply", **c)
        c = self.approve(**args)
        stale = self.new()
        s.migrate("apply", **c)
        with self.assertRaises(ValueError):
            stale.select("cma/local")
        with Studio(s.root, thread_id="different") as other:
            self.assertFalse(other.state()["trials"])
            with self.assertRaises(PermissionError):
                other.get_all(engine=s.catalog()["default"])
        s.disconnect("otter")
        self.assertFalse(s.state()["trials"][0]["can_return"])
        with self.assertRaises(ValueError):
            s.migrate("rollback", source=s.catalog()["default"])

    def test_expiring(self):
        self.seed()
        self.s._routes["cma/local"].client.add(
            "sensitive deadline", user_id="local", ttl=60
        )
        r = self.s.migrate("preview", source="otter/cma", target="cma/local")
        self.assertEqual(r["excluded"], 1)
        self.assertNotIn("sensitive", str(r))

    def offer(self, agent="Codex"):
        s = self.s
        args = {"agent": agent, "source": s.catalog()["default"]}
        page = s.handoff("preview", **args)
        return s.handoff(
            "issue",
            **args,
            selected=[page["rows"][0]["ref"]],
            review_id=page["review_id"],
        )["ticket"]

    def test_incremental(self):
        s = self.s
        s.add("Note A")
        token = self.offer()
        with self.assertRaises(PermissionError):
            s.handoff("claim", agent="Other", token=token)
        s.add("Note B")
        r = s.handoff("claim", agent="Codex", token=token)
        self.assertEqual([row["memory"] for row in r["results"]], ["Note A"])
        with self.assertRaises(PermissionError):
            s.handoff("claim", agent="Codex", token=token)
        raw = s._file.read_text()
        for string in [token, "Note A", "Note B", "Codex"]:
            self.assertNotIn(string, raw)
        s.close()
        s = self.new()
        for who, n in [("Codex", 1), ("Other", 0)]:
            rows = s.handoff("preview", source="cma/local", agent=who)["rows"]
            self.assertEqual(sum(r["received"] for r in rows), n)

    def test_recheck(self):
        from unittest.mock import patch

        s = self.s
        m = s._routes["cma/local"].client
        m.add("Red", key="color", user_id="local")
        token = self.offer()
        m.add("Black", key="color", user_id="local")
        with self.assertRaises(PermissionError):
            s.handoff("claim", agent="Codex", token=token)
        old = self.offer()
        token = self.offer()
        with self.assertRaises(PermissionError):
            s.handoff("claim", agent="Codex", token=old)
        s.handoff("revoke", agent="Codex")
        with self.assertRaises(PermissionError):
            s.handoff("claim", agent="Codex", token=token)
        token = self.offer()
        with patch("cma.handoff.monotonic", return_value=10**20):
            with self.assertRaises(PermissionError):
                s.handoff("claim", agent="Codex", token=token)
        token = self.offer()
        s.configure("otter", {})
        s.select("cma/local")
        with self.assertRaises(PermissionError):
            s.handoff("claim", agent="Codex", token=token)

    @unittest.skipUnless(API, "Studio extras")
    def test_ticket_only(self):
        from fastapi.testclient import TestClient
        from cma.studio_app import create_studio

        s = self.s
        s.add("Atlas")
        ticket = self.offer()
        with TestClient(
            create_studio(s, "a" * 32, client_token="b" * 32),
            base_url="http://localhost",
        ) as c:
            c.headers.update({"Authorization": "Bearer " + ticket})
            self.assertEqual(c.get("/v1/engines").status_code, 401)
            self.assertEqual(
                c.post("/studio/handoff/preview", json={"agent": "Codex"}).status_code,
                403,
            )
            self.assertEqual(
                c.post(
                    "/studio/migrate/preview", json={"source": "cma/local"}
                ).status_code,
                403,
            )
            self.assertEqual(
                c.post("/v1/memories", json={"text": "no"}).status_code, 401
            )
            for code in (200, 403):
                r = c.post("/v1/handoff", json={"agent": "Codex"})
                self.assertEqual(r.status_code, code)
                self.assertEqual(r.headers["cache-control"], "no-store")

    def test_review_only_new_evidence_after_restart(self):
        s = self.s
        case = self.seed()
        out = s.migrate("apply", **self.approve(**case))
        s.add("Atlas signed yesterday")
        s.close()
        self.s = s = self.new()
        kw = dict(source=out["default"], target="otter/native", delta=True)
        view = s.migrate("preview", **kw)
        self.assertEqual(view["counts"], [1, 2])
        incoming = [r["text"] for r in view["rows"] if "source" in r["sides"]]
        self.assertEqual(incoming, ["Atlas signed yesterday"])
        with self.assertRaises(ValueError):
            s.migrate("preview", **dict(kw, target="cma/local"))
        picked = dict(
            kw,
            approve=True,
            selected=[r["ref"] for r in view["rows"]],
            review_id=view["review_id"],
        )
        with self.assertRaises(ValueError):
            s.migrate("apply", **dict(picked, delta=False))
        new = s.migrate("apply", **picked)
        self.assertEqual(len(s.get_all()["results"]), 3)
        self.assertEqual(len(s.get_all(engine="otter/native")["results"]), 2)
        self.assertEqual(
            s.migrate("rollback", source=new["default"])["default"], out["default"]
        )

    def test_repeat_guard(self):
        s = self.s
        s.configure("otter", {})
        s.submit("otter/native", "same")
        s.select("otter/cma")
        pending = s.submit("otter/cma", "same")["repeat_review"]
        self.assertEqual(len(s.get_all(engine="otter/native")["results"]), 1)
        done = s.submit("otter/cma", "same", pending)
        self.assertTrue(done["routing"]["repeated_submission"])
        self.assertIn("repeat_review", s.submit("otter/cma", "same", pending))
        self.assertEqual(len(s.get_all(engine="otter/native")["results"]), 2)
        s.select("cma/local")
        with self.assertRaises(ValueError):
            s.submit("otter/cma", "same")

    def test_choose_local_project(self):
        from unittest.mock import patch

        with (
            Studio(self.path / "chooser") as s,
            patch("cma.doctor.choose_folder", return_value=self.path),
        ):
            self.assertIsNone(s.state()["project_check"])
            self.assertEqual(s.choose_project()["project_check"]["repeated_hooks"], 2)
            with self.assertRaises(ValueError):
                s.choose_project()

    def test_ticket_contention(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        self.s.add("One recipient")
        ticket = self.offer()
        gate = Barrier(8)

        def claim(_):
            gate.wait(timeout=15)
            try:
                return self.s.handoff("claim", agent="Codex", token=ticket)
            except PermissionError:
                return None

        with ThreadPoolExecutor(max_workers=8) as pool:
            got = [r for r in pool.map(claim, range(8)) if r is not None]
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["results"][0]["memory"], "One recipient")

    def test_two_windows_publish_once(self):
        import os
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        if os.name != "posix":
            self.skipTest("Configuration lock uses flock")
        request = self.approve(**self.seed())
        other = self.new()
        gate = Barrier(2)

        def publish(s):
            gate.wait(timeout=15)
            try:
                return s.migrate("apply", **request)
            except ValueError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            published = [v for v in pool.map(publish, (self.s, other)) if v is not None]
        self.assertEqual(len(published), 1)
        self.assertEqual(len(list(self.s.root.glob("trials/*/trial-*"))), 1)
        resumed = self.new()
        self.assertEqual(resumed.state()["default"], published[0]["default"])
        self.assertEqual(len(resumed.get_all()["results"]), 2)
