import importlib.util
import unittest
from unittest.mock import patch

from cma import Access, Memory, PostgresStorage, export_workspace, restore_workspace

S = dict(user_id="alice", thread_id="poster")
A = dict(user_id="alice", allowed_threads=["poster"])
GRANTS = [
    Access("alice", ("poster", "vendor"), True),
    Access("bob", ("reading",), False),
]


def populate(src):
    src.upsert("Atlas red", key="color", **S)
    src.add("book", user_id="bob", thread_id="reading")
    src.add("design", key="draft", **S)
    src.add("not included", user_id="unknown")
    src.add("other", user_id="alice", thread_id="vendor", ttl=3600)
    plan = {
        "operations": [
            dict(action="LINK", source="color.v1", target="draft.v1", thread="poster"),
            dict(action="SUPERSEDE", value="Atlas black", key="color", thread="poster"),
            dict(action="INVALIDATE_DEPENDENTS", source="color.v1", thread="poster"),
        ]
    }
    preview = src.preview_plan(plan, **A)
    src.apply_plan(plan, token=preview["token"], **A)
    src.feedback(src.events(**S)[0]["id"], 1, **S)
    last = src.add("obsolete", **S)["results"][0]
    src.delete(last["id"], **S)
    return last["seq"]


class WorkspaceTest(unittest.TestCase):
    def test_restore_many(self):
        with Memory(":memory:") as a, Memory(":memory:") as b:
            top = populate(a)
            data = export_workspace(a, grants=GRANTS)
            self.assertNotIn("not included", data)
            self.assertNotIn("obsolete", data)
            counts = restore_workspace(b, data, grants=GRANTS)
            self.assertEqual(counts["scopes"], 3)
            self.assertEqual(counts["cma_edges"], 1)
            self.assertEqual(counts["cma_events"], 4)
            self.assertEqual(b.graph(**S), a.graph(**S))
            self.assertEqual(b.events(**S), a.events(**S))
            self.assertEqual(data, export_workspace(b, grants=GRANTS))
            self.assertIn("black", b.search("Atlas", key="color", **S)["context"])
            self.assertIn(
                "red",
                b.search("Atlas", key="color", version="previous", **S)["context"],
            )
            self.assertGreater(b.add("next", **S)["results"][0]["seq"], top)
            self.assertRaises(ValueError, restore_workspace, b, data, grants=GRANTS)

    def test_transaction_and_expiry(self):
        with Memory(":memory:") as a, Memory(":memory:") as b:
            populate(a)
            data = export_workspace(a, grants=GRANTS)
            self.assertRaises(
                ValueError,
                restore_workspace,
                b,
                data.replace("black", "white"),
                grants=GRANTS,
            )
            for bad in (GRANTS[:1], [GRANTS[0], Access("bob", ("reading",), True)]):
                self.assertRaises(
                    PermissionError, restore_workspace, b, data, grants=bad
                )
                self.assertFalse(b.events(**S))
                self.assertFalse(b.export(**S)["records"])
            with patch("cma.lifecycle.time.time", return_value=250000000000):
                self.assertEqual(
                    restore_workspace(b, data, grants=GRANTS)["expired_on_import"], 1
                )

    def test_over_128(self):
        with Memory(":memory:") as a, Memory(":memory:") as b:
            for i in range(158):
                a.add("record " + str(i), **S)
            data = export_workspace(a, grants=GRANTS)
            self.assertEqual(restore_workspace(b, data, grants=GRANTS)["versions"], 158)

    @unittest.skipUnless(
        all(
            importlib.util.find_spec(k)
            for k in ("pgserver", "psycopg", "sqlite_vec", "langchain_core")
        ),
        "postgres and vectors extras",
    )
    def test_sqlite_pg_sqlite(self):
        import psycopg
        from _ephemeral_pg import live_pg
        from test_storage import Fake

        with live_pg() as dsn:
            with psycopg.connect(dsn) as db:
                db.execute("CREATE EXTENSION IF NOT EXISTS vector")
            opts = dict(vector_index="atlas.v1", embeddings=Fake())
            with (
                Memory(":memory:", **opts) as a,
                Memory(PostgresStorage(dsn), **opts) as b,
                Memory(":memory:", **opts) as c,
            ):
                populate(a)
                a.search("Atlas", **S)
                data = export_workspace(a, grants=GRANTS)
                counts = restore_workspace(b, data, grants=GRANTS)
                self.assertGreater(counts["cma_vectors"], 0)
                second = export_workspace(b, grants=GRANTS)
                self.assertEqual(data, second)
                self.assertEqual(restore_workspace(c, second, grants=GRANTS), counts)
                self.assertEqual(export_workspace(c, grants=GRANTS), data)
                self.assertEqual(b.graph(**S), a.graph(**S))
                self.assertIn("black", b.search("Atlas", key="color", **S)["context"])
