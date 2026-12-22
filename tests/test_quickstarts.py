"""Keep the two quickstarts and the website in sync with the installed SDK."""

import contextlib
import html
import io
import re
import unittest
from pathlib import Path

import cma
import memoferry

ROOT = Path(__file__).resolve().parents[1]


class QuickstartTests(unittest.TestCase):
    def test_compatibility(self):
        self.assertIs(memoferry.Client, cma.OpenCMAMemory)
        for name in ("Memory", "MemoryRouter", "Route", "AsyncMemory", "open_engine"):
            self.assertIs(getattr(memoferry, name), getattr(cma, name))

    def test_bilingual_examples(self):
        def examples(filename):
            return re.findall(
                r"```python\n(.*?)```",
                (ROOT / filename).read_text(encoding="utf8"),
                re.S,
            )

        english = examples("README.md")
        self.assertEqual(len(english), 2)
        self.assertEqual(english, examples("README.zh-CN.md"))
        pypi = examples("PYPI.md")
        self.assertEqual(len(pypi), 1)
        with contextlib.redirect_stdout(io.StringIO()) as output:
            exec(pypi[0], {})
        self.assertIn("black", output.getvalue())
        namespace = {}
        exec(english[0], namespace)
        self.assertIn("black", namespace["current"])
        self.assertIn("red", namespace["original"])

    def test_website_revisions(self):
        site = (ROOT / "website/index.html").read_text(encoding="utf8")
        snippet = re.search(r"<code>(.*?)</code>", site, re.S).group(1)
        code = html.unescape(re.sub(r"<[^>]+>", "", snippet))
        for revision, expected, excluded in (
            ("current", "black", "red"),
            ("original", "red", "black"),
        ):
            with (
                self.subTest(revision=revision),
                contextlib.redirect_stdout(io.StringIO()) as output,
            ):
                exec(code.replace('"current"', repr(revision)), {})
                self.assertIn(f"Use {expected} for the poster.", output.getvalue())
                self.assertNotIn(excluded, output.getvalue())
