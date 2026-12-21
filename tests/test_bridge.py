import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cma.bridge import Bridge, _run, available
from cma.studio import Studio


def supported():
    if not available():
        if os.getenv("CMA_REQUIRE_BRIDGE"):
            raise RuntimeError("Bridge tools missing")
        return False
    with tempfile.TemporaryDirectory() as d:
        try:
            b = Bridge(d, "probe")
            b.init()
            b.edit(b"pass")
        except (OSError, RuntimeError, subprocess.TimeoutExpired):
            if os.getenv("CMA_REQUIRE_BRIDGE"):
                raise
            return False
        return True


class DraftTest(unittest.TestCase):
    def test_refuse_unsafe_input(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("../abc", "auto", "otter", "cma", "mem0", "remote", "http"):
                with self.assertRaises(ValueError):
                    Bridge(d, name)
            b = Bridge(d, "acorn")
            b.init()
            with self.assertRaises(FileExistsError):
                b.init()
            with patch("cma.bridge.available", return_value=False):
                with self.assertRaises(RuntimeError):
                    b.edit(b"pass")
            self.assertFalse(b.active())
            with Studio(d) as studio:
                self.assertNotIn("acorn", studio.cards)


@unittest.skipUnless(supported(), "Requires Linux user namespaces and bubblewrap")
class BridgeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.b = Bridge(self.root, "acorn")
        self.b.init()
        self.entry = self.b.draft / "adapter.py"

    def test_editor_limits(self):
        sentinel = self.root / "core.py"
        sentinel.write_text("original")
        with patch.dict(os.environ, {"TEST_PARENT_KEY": "private"}):
            self.b.edit(
                f"""
import os, socket
from pathlib import Path
assert 'TEST_PARENT_KEY' not in os.environ and not Path('/data').exists()
assert not Path({str(sentinel)!r}).exists()
for path in ['/app/adapter.py','/usr/bin/forbidden',{str(sentinel)!r}]:
    try: Path(path).write_text('wrong')
    except OSError: pass
    else: raise AssertionError('write escaped')
try: socket.create_connection(('127.0.0.1',1),timeout=0.1)
except OSError: pass
else: raise AssertionError('unexpected network')
p=Path('adapter.py')
p.write_text(p.read_text()+'\\n# proposed change')
""".encode()
            )
        self.assertEqual(sentinel.read_text(), "original")
        self.assertIn("proposed change", self.entry.read_text())
        with self.assertRaises(RuntimeError):
            self.b.edit(b"raise ValueError('private')")
        with self.assertRaises(subprocess.TimeoutExpired):
            _run(self.b.draft, b"import time;time.sleep(5)", timeout=0.1)
        (self.b.draft / "link.py").symlink_to(sentinel)
        with self.assertRaises(ValueError):
            self.b.verify()

    def test_release_recovery(self):
        pin = self.b.verify()["sha256"]
        self.assertFalse(self.b.data.exists())
        with self.assertRaises(ValueError):
            self.b.verify("0" * 64)
        self.b.verify(pin)
        with Studio(self.root) as s:
            s.configure("acorn", {})
            s.add("Cedar black")
            s.select("acorn/cma")
            self.assertIn("black", s.search("Cedar")["context"])
            self.assertFalse(s.search("Cedar", engine="cma/local")["results"])
            original = self.entry.read_text()
            self.entry.write_text("def handle(r): return []")
            with self.assertRaises(ValueError):
                self.b.verify()
            self.assertEqual(self.b.active(), pin)
            self.assertIn("black", s.search("Cedar")["context"])
            self.entry.write_text(original + "\n# new revision")
            new = self.b.verify()["sha256"]
            self.b.verify(new)
            with self.assertRaises(ValueError):
                s.add("stale")
        with Studio(self.root) as s:
            self.assertIsNone(s.catalog()["default"])
            self.assertIn("acorn", s.state()["reconnect"])
            s.configure("acorn", {})
            self.assertEqual(len(s.search("Cedar")["results"]), 1)
            s.disconnect("acorn")
        self.b.verify(pin, restore=True)
        with Studio(self.root) as s:
            s.configure("acorn", {}, True)
            self.assertIn("black", s.search("Cedar")["context"])
            self.b.disable()
            with self.assertRaises(ValueError):
                s.add("blocked")
        with Studio(self.root) as s:
            self.assertNotIn("acorn", s.cards)
            self.assertIsNone(s.catalog()["default"])
        state = self.b.disable(remove_code=True)
        self.assertEqual(state["versions"], [])
        self.assertEqual(state["retained_scopes"], 1)
        self.assertTrue(self.entry.exists())

    def test_dependency_collision_and_bad_response(self):
        for n, val in (("alpha", "v1"), ("bravo", "v2")):
            pkg = self.root / n / "samename"
            pkg.mkdir(parents=True)
            (pkg / "__init__.py").write_text("VERSION=" + repr(val))
            bridge = Bridge(self.root, n)
            bridge.init(
                [pkg],
                adapter=(
                    f"import samename\nassert samename.VERSION=={val!r}\n"
                    + self.entry.read_text()
                ).encode(),
            )
            pin = bridge.verify()["sha256"]
            bridge.verify(pin)
        with Studio(self.root) as s:
            s.connect_many({"alpha": {}, "bravo": {}}, hybrid=True)
            for n in ("alpha", "bravo"):
                s.add("topic " + n, engine=n + "/native")
                self.assertIn(n, s.search("topic", engine=n + "/cma")["context"])
            import sys

            self.assertNotIn("samename", sys.modules)
        self.entry.write_text('def handle(r):return [{"id":"x","user_id":"forged"}]')
        with self.assertRaises(ValueError):
            self.b.verify()

    def test_preset_does_not_activate_existing_user_draft(self):
        other = Bridge(self.root, "agmem")
        other.init()
        with Studio(self.root) as s, patch("cma.provision._checkout") as fetch:
            with self.assertRaises(ValueError):
                s.fetch_official("agmem")
            self.assertEqual(s.catalog()["default"], "cma/local")
            self.assertIsNone(other.active())
            fetch.assert_not_called()

    def test_reject_unreviewed_install(self):
        with Studio(self.root) as s, patch("cma.provision._checkout") as fetch:
            with self.assertRaises(ValueError):
                s.fetch_official("acorn")
            fetch.assert_not_called()

    def test_tamper_detected(self):
        pin = self.b.verify()["sha256"]
        self.b.verify(pin)
        worker = self.b.open(pin)
        (self.b.versions / pin / "adapter.py").write_text("raise Exception()")
        with self.assertRaises(ValueError):
            worker.search("anything", user_id="a")
