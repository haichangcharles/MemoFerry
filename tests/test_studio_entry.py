import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from memoferry.studio import defaults, project_root


class StudioEntryTests(unittest.TestCase):
    def test_project_root_and_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            first = home / "a"
            second = home / "b"
            for project in (first, second):
                (project / ".git").mkdir(parents=True)
                (project / "src").mkdir()
            self.assertEqual(project_root(first / "src"), first)
            with patch.object(Path, "home", return_value=home):
                a = Namespace(project=None, root=None)
                with patch.object(Path, "cwd", return_value=first / "src"):
                    defaults(a)
                b = Namespace(project=second, root=None)
                defaults(b)
                self.assertEqual(a.project, first)
                self.assertNotEqual(a.root, b.root)
                self.assertTrue(Path(a.root).is_relative_to(home / ".opencma/projects"))
                again = Namespace(project=first, root=None)
                defaults(again)
                self.assertEqual(again.root, a.root)
                with self.assertRaises(SystemExit):
                    defaults(Namespace(project=first, root=str(first / "memory")))
                old = Namespace(project=first, root=str(home / ".opencma"))
                defaults(old)
                self.assertEqual(old.root, str(home / ".opencma"))
