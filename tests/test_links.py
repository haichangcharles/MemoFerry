import sys
import json
from importlib.util import find_spec
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from cma import branches, follow, links
from cma.studio import Studio


@unittest.skipUnless(find_spec("mcp"), "Requires MCP extra")
class Subscriptions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name).resolve() / "repo"
        self.project.mkdir()
        self.s = Studio(self.project.parent / "data", project=self.project)
        self.addCleanup(self.s.close)
        self.db = self.s._routes["cma/local"].client
        for key, value in (("task", "launch"), ("personal", "private")):
            self.db.upsert(value, key=key, user_id="local")
        self.db.upsert("outside", key="task", user_id="other")
        self.file = self.project / ".mcp.json"

    def args(self, client="claude"):
        return dict(source=self.s._default, keys=["task"], client=client, hours=1)

    def link(self, client="claude"):
        params = self.args(client)
        report = links.run(self.s, "preview", **params)
        result = links.run(self.s, "install", review_id=report["review_id"], **params)
        return result["links"]["rows"][-1]

    def pull(self, row, cursor=None):
        return follow.pull(self.s._file, row["link"], cursor)

    def test_all_formats_and_ownership(self):
        for client in self.s.state()["links"]["clients"]:
            with self.subTest(client=client):
                r = self.link(client)
                cfg = links.Config(self.project, client)
                self.assertNotIn("launch", cfg.path.read_text())
                self.assertEqual(list(self.pull(r)["facts"]), ["task"])
                links.revoke(self.s, r["item"])
                self.assertEqual(list(self.project.iterdir()), [])
                with self.assertRaises(PermissionError):
                    self.pull(r)

    def test_edit_cursor_restart_expiry_and_recreation(self):
        r = self.link()
        before = self.pull(r)
        self.assertTrue(self.pull(r, before["cursor"])["unchanged"])
        self.db.upsert("updated", key="task", user_id="local")
        self.assertEqual(
            self.pull(r, before["cursor"])["facts"],
            {"task": dict(value="updated", revision=2)},
        )
        with patch("cma.follow.time.time", return_value=time.time() + 5000):
            with self.assertRaises(PermissionError):
                self.pull(r)
        self.db.delete(self.s._bindings[r["item"]]["ids"]["task"], user_id="local")
        self.db.upsert("new secret", key="task", user_id="local")
        self.s.close()
        with Studio(self.s.root, project=self.project) as s:
            self.assertEqual(self.pull(r)["facts"], {})
            self.assertEqual(self.pull(r)["unavailable"], ["task"])
            links.revoke(s, r["item"])
            with self.assertRaises(PermissionError):
                self.pull(r)

    def test_changed_file_preserves_user_and_blocks_drift(self):
        self.file.write_text('{"custom":1,"mcpServers":{"other":{"command":"local"}}}')
        r = self.link()
        data = json.loads(self.file.read_bytes())
        data["custom"] = 2
        self.file.write_text(json.dumps(data))
        links.revoke(self.s, r["item"])
        self.assertEqual(
            json.loads(self.file.read_bytes()),
            {"custom": 2, "mcpServers": {"other": {"command": "local"}}},
        )
        r = self.link()
        changed = json.loads(self.file.read_bytes())
        changed["mcpServers"][r["link"]]["args"].append("manual")
        self.file.write_text(json.dumps(changed))
        with self.assertRaises(PermissionError):
            self.pull(r)
        self.assertEqual(
            links.revoke(self.s, r["item"])["links"]["rows"][0]["state"], "cleanup"
        )
        self.assertEqual(json.loads(self.file.read_bytes()), changed)
        changed["mcpServers"].pop(r["link"])
        self.file.write_text(json.dumps(changed))
        self.assertEqual(links.revoke(self.s, r["item"])["links"]["rows"], [])

    def test_stale_review_link_and_duplicate_refused(self):
        review = links.preview(self.s, **self.args())
        self.file.write_text("{}")
        with self.assertRaises(ValueError):
            links.install(self.s, review["review_id"], **self.args())
        self.file.write_text('{"a":1,"a":2}')
        with self.assertRaises(ValueError):
            self.link()
        self.file.unlink()
        self.file.symlink_to(self.s.root / "outside")
        with self.assertRaises(ValueError):
            self.link()
        self.file.unlink()
        self.link()
        with self.assertRaises(ValueError):
            self.link()

    @unittest.skipUnless(shutil.which("git"), "Requires git")
    def test_git_routing_same_process(self):
        def git(*args):
            subprocess.run(
                ["git", "-C", str(self.project), *args], check=True, capture_output=True
            )

        git("init", "-b", "main")
        git(
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.org",
            "commit",
            "--allow-empty",
            "-m",
            "seed",
        )
        main = self.link()
        git("switch", "-c", "design")
        with self.assertRaises(PermissionError):
            self.pull(main)
        s = self.s
        route = branches.fork(
            s, s._default, branches.inspect(s, s._default)["review_id"], "design"
        )["default"]
        s._routes[route].client.upsert("black", key="task", user_id="local")
        alt = self.link()
        self.assertEqual(main["link"], alt["link"])
        self.assertEqual(self.pull(main)["facts"]["task"]["value"], "black")
        git("switch", "main")
        self.assertEqual(self.pull(main)["facts"]["task"]["value"], "launch")
        git("switch", "--detach")
        with self.assertRaises(ValueError):
            self.pull(main)
        git("switch", "main")
        links.revoke(s, alt["item"])
        self.assertTrue(self.file.exists())
        links.revoke(s, main["item"])
        self.assertFalse(self.file.exists())

    @unittest.skipUnless((find_spec("tomllib") or find_spec("tomli")), "TOML reader")
    def test_codex_preserves_comments(self):
        folder = self.project / ".codex"
        folder.mkdir()
        cfg = folder / "config.toml"
        before = b"# keep\n[features]\nexperimental = false\n"
        cfg.write_bytes(before)
        r = self.link("codex")
        with cfg.open("ab") as f:
            f.write(b"# Keep this comment too\n")
        links.revoke(self.s, r["item"])
        self.assertEqual(cfg.read_bytes(), before + b"# Keep this comment too\n")

    @unittest.skipUnless(find_spec("fastapi") and find_spec("httpx"), "Studio extras")
    def test_client_cannot_grant_or_modify(self):
        from fastapi.testclient import TestClient
        from cma.studio_app import create_studio

        with TestClient(
            create_studio(self.s, "a" * 32, client_token="b" * 32),
            base_url="http://localhost",
        ) as client:
            for url, params in (
                ("/studio/links/preview", self.args()),
                ("/studio/branch/inspect", dict(source="cma/local")),
            ):
                answer = client.post(
                    url, headers={"Authorization": "Bearer " + "b" * 32}, json=params
                )
                self.assertEqual(answer.status_code, 403)
                self.assertNotIn("launch", answer.text)


@unittest.skipUnless(
    find_spec("mcp")
    and (find_spec("tomllib") or find_spec("tomli"))
    and sys.platform != "win32",
    "POSIX Studio with MCP",
)
class Continuity(unittest.TestCase):
    def test_scope_and_revocation(self):
        from cma.continuity import handle

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            project = base / "project"
            project.mkdir()
            data = base / "state"
            with Studio(data, project=project) as s:
                for key, value in (("launch", "approved"), ("private", "internal")):
                    s._routes["cma/local"].client.upsert(
                        value, user_id="local", key=key
                    )

                def allow(client, keys):
                    params = dict(source="cma/local", keys=keys, client=client, hours=1)
                    preview = links.run(s, "preview", **params)
                    r = links.run(
                        s, "install", review_id=preview["review_id"], **params
                    )["links"]["rows"][-1]
                    opts = dict(item=r["item"])
                    plan = links.run(s, "automatic", **opts)
                    links.run(s, "automatic", **opts, review_id=plan["review_id"])
                    return r

                first = allow("claude", ["launch"])
                other = allow("codex", ["private"])
                action = dict(
                    cwd=str(project), session_id="test", hook_event_name="SessionStart"
                )
                handle(s._file, first["link"], action)
                handle(
                    s._file,
                    first["link"],
                    dict(
                        action, hook_event_name="Stop", last_assistant_message="handoff"
                    ),
                )
                self.assertNotIn("handoff", str(handle(s._file, other["link"], action)))
                self.assertEqual(
                    handle(s._file, first["link"], dict(action, cwd=str(base))), {}
                )
                self.assertIn("handoff", str(handle(s._file, first["link"], action)))
                hooks = project / ".codex/hooks.json"
                hooks.write_text('{"hooks":{"Stop":[{"hooks":[]}]}}')
                self.assertEqual(links.status(s)["rows"][-1]["state"], "modified")
                with self.assertRaises(ValueError):
                    handle(s._file, other["link"], action)
                links.run(s, "revoke", item=first["item"])
                self.assertFalse(list(data.glob("last-*.json")))
                with self.assertRaises(PermissionError):
                    handle(s._file, first["link"], action)
