import importlib.util
import unittest

from cma import Component, Memory, PostgresStorage
from cma.components import ordered_compiler

S = dict(user_id="a", thread_id="t")


class Filters(unittest.TestCase):
    def exercise(self, storage):
        seen = []

        def choose(req):
            seen.append([x.text for x in req.records])
            return tuple((x.id, 1) for x in req.records)

        with Memory(
            storage,
            retriever=Component("retriever", "capture", "1", choose),
            compiler=ordered_compiler(),
        ) as m:
            m.add("Atlas hidden", key="prior", metadata={"n": 2}, **S)
            m.add("Atlas revised", key="prior", metadata={"n": False}, **S)
            m.add(
                "Atlas match",
                metadata={"n": 2.5, "state": "open", "field": None, "v": 1},
                **S,
            )
            m.add("Atlas above", metadata={"n": 4, "state": "closed", "v": True}, **S)
            m.add("Atlas absent", metadata={"n": "3", "state": "pause"}, **S)
            m.add("Atlas foreign", metadata={"n": 2.5}, user_id="alien")
            where = {
                "$and": [
                    {"n": {"$gt": 1, "$lte": 3}},
                    {
                        "$or": [
                            {"state": {"$in": ["open", "draft"]}},
                            {"v": {"$eq": False}},
                        ]
                    },
                ]
            }
            self.assertIn(
                "match", m.search("Atlas", limit=1, where=where, **S)["context"]
            )
            self.assertEqual(seen, [["Atlas match"]])
            self.assertIn(
                "match",
                m.search("Atlas", limit=1, engine="cma", where=where, **S)["context"],
            )

            def hits(f):
                return [v["memory"] for v in m.get_all(where=f, **S)["results"]]

            self.assertEqual(hits({"field": {"$exists": True}}), ["Atlas match"])
            self.assertEqual(hits({"field": {"$ne": None}}), [])
            self.assertEqual(
                hits({"state": {"$nin": ["open", "pause"]}}), ["Atlas above"]
            )
            self.assertEqual(hits({"v": {"$in": [True]}}), ["Atlas above"])
            self.assertEqual(hits({"n": {"$gte": 0, "$lt": 4}}), ["Atlas match"])
            self.assertEqual(
                hits({"$not": {"state": {"$exists": True}}}), ["Atlas revised"]
            )
            self.assertEqual(hits({"x' OR 1=1 --": {"$gt": 2}}), [])
            self.assertFalse(hits({"state": {"$in": ["' OR 1=1"]}}))
            m.add("Atlas base", key="reply", metadata={"n": 7}, **S)
            m.add(dict(role="assistant", content="Atlas reply"), metadata={"n": 2}, **S)
            self.assertEqual(hits({"n": {"$lte": 3}}), ["Atlas match"])

    def test_sqlite(self):
        self.exercise(":memory:")

    @unittest.skipUnless(
        importlib.util.find_spec("pgserver") and importlib.util.find_spec("psycopg"),
        "postgres",
    )
    def test_pg(self):
        from _ephemeral_pg import live_pg

        with live_pg() as dsn:
            self.exercise(PostgresStorage(dsn))

    def test_bad_filters(self):
        deep = {"x": 1}
        for _ in range(9):
            deep = {"$not": deep}
        with Memory(":memory:") as m:
            for f in [
                deep,
                {"$and": []},
                {"$or": ["x"]},
                {"v": {"$in": []}},
                {"v": {"$exists": 0}},
                {"v": {"$lt": True}},
                {"v": {"$gt": 10**500}},
                {"unknown": {"$maybe": "x"}},
                {"x": {"$gt": float("inf")}},
                {"x": {"$in": list(range(33))}},
            ]:
                self.assertRaises(ValueError, m.search, "q", where=f, **S)
