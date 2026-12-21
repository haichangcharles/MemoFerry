import json
import unittest
from importlib.util import find_spec
from unittest.mock import patch

from cma import Memory, PostgresStorage
from cma.pmm import export_pmm, import_pmm, preview_pmm

S = dict(user_id="alice", thread_id="poster")
SOURCE = dict(**S, instance="desk")


def doc(n=1):
    return dict(
        pmm_version=1,
        source_provider="mem0",
        scope={"user_id": "alpha"},
        records=[
            dict(id=str(i), content=f"Atlas {i}", scope_key="alpha") for i in range(n)
        ],
    )


def commit(m, raw, summary, **options):
    return import_pmm(
        m,
        raw,
        **(
            dict(
                SOURCE,
                bank="alpha",
                accept_flatten=True,
                review_id=summary["review_id"],
            )
            | options
        ),
    )


class Portable(unittest.TestCase):
    def exercise(self, m):
        data = doc(130)
        data["records"].append(data["records"][0])
        raw = json.dumps(data)
        summary = preview_pmm(m, raw, **SOURCE)
        self.assertEqual((summary["new"], summary["duplicates"]), (130, 1))
        self.assertEqual(summary["source_coverage"], "unknown")
        self.assertEqual(m.get_all(**S)["results"], [])
        append = m._store.append
        count = 0

        def fail(*a, **kw):
            nonlocal count
            count += 1
            if count == 129:
                raise RuntimeError("write interrupted")
            return append(*a, **kw)

        with patch.object(m._store, "append", side_effect=fail):
            with self.assertRaises(RuntimeError):
                commit(m, raw, summary)
        self.assertEqual(m.get_all(**S, limit=150)["results"], [])
        self.assertEqual(commit(m, raw, summary)["imported"], 130)
        with self.assertRaises(ValueError):
            commit(m, raw, summary)
        again = preview_pmm(m, raw, **SOURCE)
        self.assertEqual(again["unchanged"], 130)
        self.assertEqual(commit(m, raw, again)["imported"], 0)
        self.assertEqual(export_pmm(m, **S, bank="desk")["records"], 130)
        self.assertFalse(m.get_all(user_id="other", thread_id="poster")["results"])
        self.assertFalse(m.get_all(user_id="alice", thread_id="other")["results"])
        existing = m.get_all(**S)["results"][0]
        self.assertEqual(existing["role"], "tool")
        m.update(existing["id"], "changed", **S)
        with self.assertRaises(ValueError):
            commit(m, raw, again)
        more = json.dumps(doc(131))
        conflict = preview_pmm(m, more, **SOURCE)
        self.assertEqual((conflict["new"], conflict["conflicts"]), (1, 1))
        with self.assertRaises(ValueError):
            commit(m, more, conflict)
        self.assertEqual(len(m.get_all(**S, limit=150)["results"]), 130)

    def test_sqlite(self):
        with Memory(":memory:") as m:
            self.exercise(m)

    @unittest.skipUnless(
        find_spec("pgserver") and find_spec("psycopg"), "Postgres extras"
    )
    def test_pg(self):
        from _ephemeral_pg import live_pg

        with live_pg() as dsn, Memory(PostgresStorage(dsn)) as m:
            self.exercise(m)

    def test_scope_and_review_binding(self):
        raw = json.dumps(doc())
        with Memory(":memory:") as m:
            r = preview_pmm(m, raw, **SOURCE)
            for flag in (False, 1, "true"):
                with self.assertRaises(PermissionError):
                    commit(m, raw, r, accept_flatten=flag)
            for key in ("user_id", "thread_id", "instance", "bank"):
                with self.assertRaises((ValueError, PermissionError)):
                    commit(m, raw, r, **{key: "edited"})
            with self.assertRaises(ValueError):
                commit(m, raw.replace("Atlas", "Ocean"), r)
            self.assertEqual(m.get_all(**S)["results"], [])
            commit(m, raw, r)
            other = preview_pmm(m, raw, **dict(SOURCE, instance="laptop"))
            self.assertEqual(other["new"], 1)

    def test_reject_bad_input(self):
        with Memory(":memory:") as m:
            for row in [
                {"id": None},
                {"id": ""},
                {"scope_key": "elsewhere"},
                {"metadata": {"ttl": 60}},
                {"metadata": {"deleted": True}},
                {"metadata": {"cognee": {"externalMetadata": {"expires": 1}}}},
                {"role": "system"},
                {"content": None},
                {"metadata": {"visibility": "private"}},
            ]:
                d = doc()
                d["records"][0].update(row)
                with self.assertRaises((ValueError, PermissionError)):
                    preview_pmm(m, json.dumps(d), **SOURCE)
            d = doc()
            hdr = {k: v for k, v in d.items() if k != "records"}
            for invalid in [
                dict(d, scope={"all_banks": True}),
                dict(d, pmm_version=True),
                dict(d, scope={"bank": "x", "user_id": "x"}),
                dict(d, records=d["records"] + [dict(id="0", content="competing")]),
                dict(d, pmm_version=2),
                dict(d, records=[]),
            ]:
                with self.assertRaises(ValueError):
                    preview_pmm(m, json.dumps(invalid), **SOURCE)
            for raw in [
                '{"k":1,"k":2}',
                "[]",
                json.dumps(hdr) + "\n" + json.dumps(hdr),
            ]:
                with self.assertRaises(ValueError):
                    preview_pmm(m, raw, **SOURCE)
            self.assertEqual(m.get_all(**S)["results"], [])

    def test_export_exclusions(self):
        with Memory(":memory:") as m:
            m.upsert("red", key="color", **S)
            m.upsert("black", key="color", **S)
            m.add("expires soon", ttl=60, **S)
            m.add("protected", metadata={"visibility": "restricted"}, **S)
            m.add([{"role": "assistant", "content": "model suggestion"}], **S)
            m.add("different owner", user_id="bob")
            out = export_pmm(m, **S, bank="chosen")
            self.assertEqual(out["omitted_revisions"], 1)
            self.assertEqual(out["records"], 1)
            self.assertEqual(sum(out["excluded"].values()), 3)
            self.assertEqual(
                json.loads(out["archive"])["records"][0]["content"], "black"
            )
            self.assertNotIn("alice", out["archive"])

    def test_jsonl_restart(self):
        d = doc(3)
        d["records"][0]["metadata"] = {"source": "note"}
        rows = d.pop("records")
        raw = "\n".join(map(json.dumps, [d, *rows]))
        with Memory(":memory:") as m:
            review = preview_pmm(m, raw, **SOURCE)
            self.assertEqual(review["metadata_rows"], 1)
            commit(m, raw, review)
            self.assertEqual(
                preview_pmm(m, json.dumps(doc(3)), **SOURCE)["unchanged"], 3
            )


class StudioPermissions(unittest.TestCase):
    @unittest.skipUnless(find_spec("fastapi") and find_spec("httpx"), "Studio extra")
    def test_only_owner_and_local_cma(self):
        from tempfile import TemporaryDirectory

        from fastapi.testclient import TestClient

        from cma.studio import Studio
        from cma.studio_app import create_studio

        with TemporaryDirectory() as d, Studio(d) as s:
            admin = "a" * 40
            client = "c" * 40
            with TestClient(
                create_studio(s, admin, client_token=client),
                base_url="http://127.0.0.1",
            ) as api:
                path = "/studio/pmm/"
                api.headers["Authorization"] = "Bearer " + client
                payload = dict(raw=json.dumps(doc(2)), instance="work")
                for action in ("preview", "apply", "export"):
                    self.assertEqual(
                        api.post(path + action, json=payload).status_code, 403
                    )
                api.headers["Authorization"] = "Bearer " + admin
                preview = api.post(path + "preview", json=payload)
                self.assertEqual(preview.status_code, 200)
                self.assertNotIn("Atlas", preview.text)
                apply = dict(
                    payload,
                    bank="alpha",
                    accept_flatten=True,
                    review_id=preview.json()["review_id"],
                )
                unapproved = dict(apply)
                del unapproved["accept_flatten"]
                self.assertEqual(
                    api.post(path + "apply", json=unapproved).status_code, 403
                )
                s.configure("otter", {})
                self.assertEqual(api.post(path + "apply", json=apply).status_code, 403)
                s.select("cma/local")
                self.assertFalse(s.search("Atlas")["results"])
                self.assertEqual(
                    api.post(path + "apply", json=apply).json()["imported"], 2
                )
                self.assertEqual(api.post(path + "apply", json=apply).status_code, 422)
                self.assertEqual(
                    api.post(path + "export", json={"bank": "out"}).json()["records"], 2
                )
