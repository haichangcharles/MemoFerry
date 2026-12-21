import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from cma import (
    FactPage,
    Marketplace,
    Memory,
    ProviderRegistry,
    TransferInterrupted,
    export_facts,
)
from cma._starter import PROVIDER
from cma.market import install_wheel, wheel_info

S = dict(user_id="a", thread_id="b")


class Interchange(unittest.TestCase):
    def test_roundtrip(self):
        with (
            ProviderRegistry().register(PROVIDER).open("example") as n,
            Memory(":memory:") as m,
        ):
            n.add("Atlas black", **S)
            n.add("Atlas red", user_id="other")
            p = FactPage.loads(export_facts(n, **S).dumps())
            self.assertEqual(len(p.facts), 1)
            self.assertRaises(PermissionError, p.restore, m, user_id="other")
            self.assertEqual(p.restore(m, **S)["results"][0]["role"], "tool")
            self.assertEqual(p.restore(m, **S)["results"][0]["event"], "UNCHANGED")
            self.assertIn("black", m.search("Atlas", **S)["context"])
            back = export_facts(m, query="Atlas", **S)
            self.assertRaises(ValueError, back.copy_text, n, **S)
            self.assertEqual(len(back.copy_text(n, confirm_lossy=True, **S)), 1)
            self.assertEqual(len(n.get_all(**S)["results"]), 2)

    def test_failures(self):
        with Memory(":memory:") as m:
            m.add("Atlas", ttl=120, **S)
            self.assertRaises(ValueError, export_facts, m, **S)
        self.assertRaises(ValueError, FactPage.loads, '{"format":"unknown"}')
        self.assertRaises(
            ValueError,
            FactPage,
            "source",
            "primary",
            "a",
            "b",
            (("1", "q"), ("1", "r")),
        )
        p = FactPage(
            "test", "default", "a", "b", (("1", "ok"), ("2", "fail"), ("3", "skip"))
        )
        with ProviderRegistry().register(PROVIDER).open("example") as n:
            with patch.object(
                n, "add", side_effect=[dict(results=[dict(id="t")]), TimeoutError()]
            ) as add:
                with self.assertRaises(TransferInterrupted) as exc:
                    p.copy_text(n, confirm_lossy=True, **S)
                self.assertEqual(exc.exception.uncertain, "2")
                self.assertEqual(
                    exc.exception.completed, [{"source": "1", "target": ["t"]}]
                )
                self.assertEqual(add.call_count, 2)


class Market(unittest.TestCase):
    def test_registry(self):
        with tempfile.TemporaryDirectory() as d:
            data = io.BytesIO()
            filename = "opencma_test-0.1-py3-none-any.whl"
            with zipfile.ZipFile(data, "w") as wheel:
                wheel.writestr(
                    "opencma_test-0.1.dist-info/METADATA",
                    "Name: opencma-test\nVersion: 0.1\n",
                )
                wheel.writestr(
                    "opencma_test-0.1.dist-info/entry_points.txt",
                    "[opencma.providers]\ntest = example:SPEC\n",
                )
            raw = data.getvalue()
            path = Path(d) / filename
            path.write_bytes(raw)
            market = Marketplace(Path(d) / "registry")
            package = market.publish(path)
            self.assertEqual(package, market.publish(path))
            self.assertEqual(market.search("TEST"), [package])
            self.assertEqual(market.fetch(package["sha256"]), (package, raw))
            self.assertRaises(ValueError, market.fetch, "a" * 64)
            self.assertRaises(ValueError, wheel_info, "../" + filename, raw)
            with patch("subprocess.run") as runner:
                self.assertRaises(
                    ValueError, install_wheel, "test", "0.1", "e" * 64, filename, raw
                )
                self.assertRaises(
                    ValueError,
                    install_wheel,
                    "test",
                    "0.2",
                    package["sha256"],
                    filename,
                    raw,
                )
                runner.assert_not_called()
            path.write_bytes(raw + b"mutated")
            self.assertRaises(ValueError, market.publish, path)
