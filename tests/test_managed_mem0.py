import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from cma import managed_mem0 as m
from cma.studio import Studio


@unittest.skipUnless(os.name == "posix", "POSIX only")
class Service(unittest.TestCase):
    def test_retain_modified_or_busy_package_and_user_data(self):
        with tempfile.TemporaryDirectory() as tmp, Studio(tmp) as s:
            folder = m._dir(s.root)
            (folder / "lib").mkdir(parents=True)
            data = s.root / "mem0-local"
            data.mkdir()
            note = data / "data"
            note.write_text("keep")
            (folder / "ready").write_text(m.PIN + " " + m.fingerprint(folder))
            with m._lease(folder):
                with self.assertRaises(BlockingIOError):
                    s.uninstall("mem0")
            extra = folder / "user.txt"
            extra.write_text("manual")
            with self.assertRaises(ValueError):
                s.uninstall("mem0")
            self.assertEqual(extra.read_text(), "manual")
            extra.unlink()
            s.uninstall("mem0")
            self.assertFalse(folder.exists())
            self.assertEqual(note.read_text(), "keep")

    def test_failed_install_preserves_selected_route(self):
        with tempfile.TemporaryDirectory() as tmp, Studio(tmp) as s:
            with patch(
                "cma.managed_mem0.subprocess.run", side_effect=OSError("offline")
            ):
                with self.assertRaises(OSError):
                    s.fetch_official("mem0")
            self.assertEqual(s.state()["default"], "cma/local")
            self.assertFalse(m.installed(Path(tmp).resolve()))
            self.assertNotIn("offline", json.dumps(s.state()))
