import unittest

from cma import (
    AutoPolicy,
    Memory,
    MemoryRouter,
    OpenCMAMemory,
    ProviderRegistry,
    leaderboard,
)
from cma._starter import PROVIDER


class Selection(unittest.TestCase):
    def setUp(self):
        self.m = Memory(":memory:")
        self.addCleanup(self.m.close)
        self.m.add("Atlas black", user_id="a")
        self.offers = {
            "local": {"quality": 0.85, "cost_usd": 0, "latency_ms": 10},
            "cloud": {"quality": 0.99, "cost_usd": 0.03, "latency_ms": 60},
        }

        class Cloud:
            name = "cloud"
            calls = 0

            def search(self, q, **kw):
                self.calls += 1
                raise TimeoutError("secret")

            add = search

        self.cloud = Cloud()
        self.r = MemoryRouter({"local": self.m, "cloud": self.cloud})

    def test_cost_and_filters(self):
        for opts in [
            dict(max_cost_usd=0.01),
            dict(latency_weight=10),
            dict(cost_weight=6),
        ]:
            app = self.r.bind(user_id="a", auto=AutoPolicy(self.offers, **opts))
            hit = app.search("Atlas", engine="auto")
            self.assertEqual(hit["routing"]["requested"], "auto")
            self.assertEqual(hit["routing"]["engine"], "local")
        app = self.r.bind(user_id="a", auto=dict(offers=self.offers))
        self.assertEqual(
            app.search("Atlas", engine="auto", where={"x": 1})["routing"]["engine"],
            "local",
        )
        self.assertEqual(self.cloud.calls, 0)
        self.assertRaises(
            ValueError, app.search, "q", engine="auto", fallback=["local"]
        )
        self.assertRaises(ValueError, app.add, "q", engine="auto")
        self.assertRaises(
            ValueError,
            self.r.bind,
            user_id="a",
            allow=["local"],
            auto=dict(offers=self.offers),
        )

    def test_no_budget_guess_or_silent_retry(self):
        app = self.r.bind(user_id="a", default="auto", auto=dict(offers=self.offers))
        self.assertRaises(TimeoutError, app.search, "Atlas")
        self.assertNotIn("local", app.usage())
        self.assertEqual(app.search("Atlas")["routing"]["engine"], "local")
        self.assertEqual(self.cloud.calls, 1)
        app = self.r.bind(
            user_id="a", auto=dict(offers={"cloud": {"quality": 1}}, max_cost_usd=1)
        )
        self.assertRaises(ValueError, app.search, "q", engine="auto")
        for n in [True, -1, 2, float("nan")]:
            self.assertRaises(ValueError, AutoPolicy, {"local": {"quality": n}})

    def test_benchmark(self):
        app = self.r.bind(user_id="a")
        cases = [dict(id="q", query="Atlas", required=["black"], forbidden=["red"])]
        r = leaderboard(app, cases, engines=["local", "cloud"])
        ok, fail = r["results"]
        self.assertEqual(ok["pass_rate"], 1)
        self.assertEqual(fail["failures"], 1)
        self.assertIsNone(fail["forbidden_rate"])
        self.assertNotIn("secret", str(r))
        self.assertNotIn("black", str(r))
        self.assertRaises(ValueError, leaderboard, app, cases * 2, engines=["cloud"])
        self.assertRaises(
            PermissionError, leaderboard, app, cases, engines=["cloud", "other"]
        )
        self.assertEqual(self.cloud.calls, 1)

    def test_hub(self):
        registry = ProviderRegistry().register(PROVIDER)
        with OpenCMAMemory(
            user_id="a",
            engine="auto",
            registry=registry,
            providers={"example": {}},
            auto={
                "offers": {
                    "example/native": {"quality": 0.7},
                    "example/cma": {"quality": 0.8},
                }
            },
        ) as m:
            self.assertRaises(ValueError, m.add, "x")
            m.add("Atlas red", engine="example")
            m.add("Atlas black", engine="example")
            self.assertEqual(m.search("Atlas")["routing"]["engine"], "example/cma")
            results = leaderboard(
                m,
                [dict(id="v1", query="Atlas", required=["black"], forbidden=["red"])],
                engines=["example/native"],
            )["results"]
            self.assertEqual(results[0]["forbidden_rate"], 1)
            self.assertEqual(results[0]["pass_rate"], 0)
