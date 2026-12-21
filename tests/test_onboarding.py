import tempfile
import unittest
from unittest.mock import patch

from cma._starter import PROVIDER
from cma.provider_api import NativeProvider
from cma.studio import Studio


class Onboarding(unittest.TestCase):
    def test_installed_discovery_pins(self):
        entry = dict(name="example", distribution="sample", version="0.3")
        with (
            tempfile.TemporaryDirectory() as d,
            patch("cma.studio.discover_providers", return_value=[entry]),
        ):
            with Studio(d) as s:
                self.assertIn("example", s.cards)
                with patch(
                    "cma.studio.open_engine",
                    return_value=NativeProvider(
                        PROVIDER, PROVIDER.factory(), owned=True
                    ),
                ) as activate:
                    s.configure("example", {})
                    activate.assert_called_once_with(
                        "example", pin={"distribution": "sample", "version": "0.3"}
                    )
                    s.add("atlas blue")
                    self.assertIn(
                        "blue", s.search("atlas", engine="example/cma")["context"]
                    )
            entry["version"] = "0.4"
            with Studio(d) as s:
                self.assertIn("example", s.state()["reconnect"])
                self.assertIsNone(s.catalog()["default"])
                self.assertRaises(ValueError, s.add, "hello")
            with patch("cma.studio.discover_providers", return_value=[entry, entry]):
                with Studio(d) as s:
                    self.assertNotIn("example", s.cards)

    def test_no_arbitrary_git_and_stale_auto(self):
        with tempfile.TemporaryDirectory() as d, Studio(d) as s:
            self.assertRaises(ValueError, s.fetch_official, "git.example")
            s.configure("otter", {})
            self.assertRaises(
                PermissionError,
                s.search,
                "atlas",
                engine="auto",
                expected_default="other/native",
            )
            self.assertFalse(s.usage())

    def test_transfer(self):
        with tempfile.TemporaryDirectory() as d, Studio(d) as s:
            s.configure("otter", {})
            s.add("Atlas black")
            facts = s.download("otter/native", "Atlas")
            s.select("cma/local")
            self.assertEqual(s.upload(facts), {"facts": 1})
            s.upload(facts)
            self.assertEqual(len(s.search("Atlas")["results"]), 1)
            data = s.download("cma/local")
            with Studio(d + "/empty") as dest:
                self.assertEqual(dest.upload(data)["versions"], 1)
                self.assertIn("black", dest.search("Atlas")["context"])
                self.assertRaises(ValueError, dest.upload, data)
