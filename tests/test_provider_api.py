import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from cma import (
    Memory,
    OpenCMAMemory,
    ProviderRegistry,
    ProviderSpec,
    discover_providers,
    external_retriever,
    load_provider,
    open_engine,
)
from cma._starter import Store
from cma.pdk import check_provider, scaffold

S = dict(user_id="u", thread_id="t")


class Providers(unittest.TestCase):
    def setUp(self):
        self.spec = ProviderSpec("demo", Store, "1", ("search", "add", "get_all"))
        self.registry = ProviderRegistry(discover=False).register(self.spec)

    def test_scaffold(self):
        with TemporaryDirectory() as d:
            root = Path(d) / "new"
            self.assertRaises(ValueError, scaffold, "../plugin", root)
            scaffold("mole", root)
            self.assertIn('"mole"', (root / "opencma_mole.py").read_text())
            self.assertRaises(FileExistsError, scaffold, "mole", root)
        self.assertTrue(check_provider("demo", registry=self.registry)["hybrid"])

    def test_config(self):
        with OpenCMAMemory.from_config(
            {
                "engine": "demo/cma",
                "providers": {"demo": {}, "cma": {"storage": ":memory:"}},
            },
            registry=self.registry,
            **S,
        ) as m:
            receipt = m.add("Atlas black")
            key = receipt["results"][0]["id"]
            hit = m.search("Atlas")
            self.assertEqual(hit["policy"], "r33")
            self.assertEqual(hit["results"][0]["id"], key)
            self.assertEqual(m.get_all(engine="demo")["results"][0]["id"], key)
            self.assertEqual(
                m.search("Atlas", engine="demo/native")["results"][0]["id"], key
            )
            self.assertFalse(m.search("Atlas", engine="cma")["results"])
            self.assertEqual(m.catalog()["engines"]["demo/cma"]["mode"], "hybrid")
            self.assertRaises(PermissionError, m.get_all)
            self.assertRaises(PermissionError, m.search, "x", engine="unregistered")
        self.assertRaises(RuntimeError, m.search, "Atlas")

    def test_universal_persistent_and_ephemeral(self):
        with (
            open_engine("demo", registry=self.registry) as n,
            Memory(":memory:", retriever=external_retriever(n)) as m,
        ):
            n.add("Atlas black", **S)
            m.import_external(n, "Atlas", **S)
            self.assertIn("black", m.search("Atlas", **S)["context"])
            self.assertFalse(m.search("Atlas", user_id="u")["results"])
        with open_engine("demo/cma", registry=self.registry) as h:
            h.add("Atlas black", **S)
            with patch.object(h.native, "search", wraps=h.native.search) as spy:
                self.assertIn("black", h.search("Atlas", **S)["context"])
                self.assertEqual(spy.call_count, 1)

    def test_reject_malformed_pages(self):
        with open_engine("demo/cma", registry=self.registry) as h:
            row = dict(id="k", memory="private", **S)
            for bad, exc in [
                ([row, row], ValueError),
                ([dict(row, thread_id="other")], PermissionError),
                ([dict(row, provider="foreign")], PermissionError),
                ([{}], PermissionError),
            ]:
                with patch.object(
                    h.native.client, "search", return_value=dict(results=bad)
                ):
                    self.assertRaises(exc, h.search, "q", **S)

    def test_local_and_provider_profile(self):
        with open_engine("cma/local", storage=":memory:") as local:
            self.assertEqual(local.policy, "r33")
        with OpenCMAMemory(
            engine="demo",
            registry=self.registry,
            **S,
            auto={"offers": {"demo/native": {"quality": 0.5}}},
        ) as hub:
            routes = hub.catalog()["engines"]
            self.assertEqual(routes["demo/native"]["offer"]["quality"], 0.5)
            self.assertEqual(routes["demo/cma"]["revision"], "1")
            self.assertEqual(routes["demo/native"]["provider_api"], 1)

    def test_duplicate_and_unknown(self):
        self.assertRaises(ValueError, self.registry.register, self.spec)
        self.assertRaises(ValueError, self.registry.open, "unknown")
        self.assertRaises(
            ValueError, self.registry.register, ProviderSpec("mem0", Store, "1")
        )
        self.assertRaises(
            ValueError,
            self.registry.register,
            ProviderSpec("foo", Store, "1", api_version=2),
        )

    def test_discovery_metadata_only(self):
        ep = Mock()
        ep.load.return_value = self.spec
        info = dict(name="demo", distribution="opencma-demo", version="1")
        pin = dict(distribution="opencma_demo", version="1")
        items = [(info, ep), (dict(info, distribution="another"), Mock())]
        with patch("cma.provider_api._entries", return_value=items):
            self.assertEqual(len(discover_providers()), 2)
            self.assertRaises(ValueError, load_provider, "demo")
            self.assertRaises(
                ValueError, load_provider, "demo", distribution="bad", version="1"
            )
            ep.load.assert_not_called()
            self.assertIs(load_provider("demo", **pin), self.spec)
            self.assertRaises(ValueError, load_provider, "demo", **pin, revision="2")

    def test_version_chain_order_and_explicit_lifecycle(self):
        from cma.provider_api import current_rows

        rows = [
            dict(id="r2", supersedes=["r1"]),
            dict(id="r1"),
            dict(id="r3", supersedes=["r2"]),
        ]
        self.assertEqual(current_rows(rows[::-1]), [rows[-1]])
        self.assertEqual(current_rows(rows), [rows[-1]])
        self.assertEqual(current_rows([dict(id="stale", inactive=True)]), [])
        self.assertRaises(
            ValueError,
            current_rows,
            [dict(id="x", supersedes=["y"]), dict(id="y", supersedes=["x"])],
        )
        self.assertRaises(ValueError, current_rows, [dict(id="x", inactive=1)])
