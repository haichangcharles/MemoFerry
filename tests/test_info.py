import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cma import Memory
from cma.info import _fingerprint, _version, runtime_info


class TestInfo(unittest.TestCase):
    def test_defaults_and_handle_are_independent(self):
        facts = runtime_info()
        self.assertIsNone(facts["handle_policy"])
        self.assertEqual(facts["memory_default"], "r33")
        self.assertEqual(facts["project_memory_default"], "r26")
        with Memory(":memory:") as memory:
            memory.add("Private note", user_id="private-user")
            original = memory.export(user_id="private-user")
            for policy in facts["builtin_policies"]:
                memory.set_policy(policy)
                self.assertEqual(runtime_info(memory)["handle_policy"], policy)
            memory.register_policy("private-plugin", lambda *a, **kw: None)
            memory.set_policy("private-plugin")
            data = runtime_info(memory)
            self.assertEqual(data, dict(facts, handle_policy="custom"))
            self.assertNotIn("private", json.dumps(data).lower())
            self.assertEqual(memory.export(user_id="private-user"), original)

    def test_cli_needs_no_credentials_and_creates_no_database(self):
        with tempfile.TemporaryDirectory() as home:
            env = dict(HOME=home, USERPROFILE=home, DEMO_SECRET="sensitive-test-value")
            for key in ("PATH", "PYTHONPATH", "SYSTEMROOT", "LD_LIBRARY_PATH"):
                if key in os.environ:
                    env[key] = os.environ[key]
            for flag, code in [([], 0), (["R33"], 0), (["uninstalled"], 1)]:
                command = [sys.executable, "-m", "cma.info"]
                if flag:
                    command.extend(["--require-builtin", *flag])
                run = subprocess.run(command, env=env, capture_output=True, text=True)
                self.assertEqual(run.returncode, code, run.stderr)
                self.assertEqual(json.loads(run.stdout), runtime_info())
                self.assertNotIn(home, run.stdout)
                self.assertNotIn("sensitive-test-value", run.stdout)
            self.assertFalse((Path(home) / ".cma").exists())

    def test_fingerprint_covers_code_and_ranker_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "ranker.json").write_bytes(b"{}")
            before = _fingerprint(root)
            (root / "test.sqlite").write_bytes(b"ignored")
            self.assertEqual(before, _fingerprint(root))
            (root / "client.py").write_bytes(b"# source")
            new = _fingerprint(root)
            self.assertNotEqual(before, new)
            (root / "ranker.json").write_bytes(b"[]")
            self.assertNotEqual(new, _fingerprint(root))

    def test_shadowed_install_does_not_supply_version(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            with patch("cma.info.metadata.distributions") as distributions:
                dist = distributions.return_value[0]
                distributions.return_value = [dist]
                dist.version = "0.0.1"
                dist.locate_file.return_value = root / "old" / "cma"
                dist.read_text.return_value = None
                self.assertIsNone(_version(root / "src" / "cma"))
                dist.read_text.return_value = json.dumps(
                    {"url": root.as_uri(), "dir_info": {"editable": True}}
                )
                self.assertEqual(_version(root / "src" / "cma"), "0.0.1")
