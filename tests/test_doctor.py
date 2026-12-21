import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cma.doctor import doctor, inspect_project
from cma.studio import Studio


class DoctorTests(unittest.TestCase):
    def test_conflicts_are_advisory_and_private(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)
            for directory in (".claude", ".cursor", ".codex"):
                (project / directory).mkdir()
            sentinel = "sensitive-local-string"
            command = {"command": "memory-capture " + sentinel}
            hook = {
                "hooks": {
                    "Stop": [
                        {
                            "matcher": "*",
                            "hooks": [command, command, {"command": "lint"}],
                        }
                    ]
                }
            }
            (project / ".claude/settings.json").write_text(json.dumps(hook))
            mcp = {
                "mcpServers": {
                    "local": {
                        "command": "mem0",
                        "args": [sentinel],
                        "env": {"TOKEN": sentinel},
                    },
                    "lint": {"command": "lint"},
                    "old": {"command": "mem0", "disabled": True},
                }
            }
            for f in (".mcp.json", ".cursor/mcp.json"):
                (project / f).write_text(json.dumps(mcp))
            (project / ".codex/config.toml").write_text(
                '[mcp_servers.agmem]\ncommand="agmem"'
            )

            def snapshot():
                return {p: p.read_bytes() for p in project.rglob("*") if p.is_file()}

            before = snapshot()
            with patch("subprocess.run", side_effect=AssertionError):
                report = doctor(project / "work", project)
            self.assertEqual(before, snapshot())
            self.assertFalse((project / "work").exists())
            self.assertNotIn(sentinel, json.dumps(report))
            data = report["project"]
            self.assertEqual(data["repeated_servers"], 1)
            self.assertEqual(data["repeated_hooks"], 1)
            self.assertEqual(data["overlapping_events"], 1)
            self.assertEqual(data["unverified"], int(sys.version_info < (3, 11)))
            with Studio(project / "work", project=project) as studio:
                self.assertEqual(studio.state()["project_check"], data)
                self.assertNotIn("project_check", studio.catalog())

    def test_skips_unsafe_configs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / ".mcp.json").write_text("bad json")
            (root / ".claude").mkdir()
            (root / ".claude/settings.json").write_text(" " * 1048577)
            try:
                (root / ".cursor").symlink_to(
                    root / ".claude", target_is_directory=True
                )
            except OSError:
                self.skipTest("No symlink support")
            self.assertEqual(inspect_project(root)["unverified"], 3)
            self.assertIsNone(doctor(root)["project"])
