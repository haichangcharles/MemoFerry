import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from cma import READER_API, Memory, ReadDecision, ReaderSpec, ReadResult, load_reader

S = dict(user_id="u", thread_id="t")


def echo(request):
    row = request.records[0]
    return ReadResult(row.text, ((row.id, 1.0),), "echo")


def spec(fn=echo, name="next-test"):
    return ReaderSpec(
        name, "trial.1", fn, api_version=1, requires=("metadata", "revision", "key")
    )


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.mem = Memory(":memory:", readers=[spec()])
        self.addCleanup(self.mem.close)
        self.row = self.mem.add("poster black", key="poster", **S)["results"][0]

    def test_per_request_switch_and_no_persistence(self):
        before = self.mem.export(**S)
        old = self.mem.search("poster", **S)
        candidate = self.mem.search("poster", **S, policy="NEXT-test")
        self.assertEqual(candidate["context"], "poster black")
        self.assertEqual(self.mem.explain()["reader_revision"], "trial.1")
        self.assertEqual(self.mem.policy, "r33")
        self.assertEqual(self.mem.export(**S), before)
        self.assertEqual(old, self.mem.search("poster", **S))

    def test_preflight_rejects_incompatible_plugins(self):
        for patch_ in (
            dict(api_version=2),
            dict(api_version=True),
            dict(requires=("future_field",)),
            dict(name="R33"),
            dict(name="NEXT-test"),
            dict(revision=""),
        ):
            with self.assertRaises(ValueError):
                self.mem.register_reader(replace(spec(name="new"), **patch_))
        self.assertEqual(self.mem.policy, "r33")
        self.assertEqual(READER_API, 1)

    def test_wrong_signature_fails_before_read(self):
        async def async_echo(q):
            return echo(q)

        for fn in (async_echo, lambda a, b: a, lambda: None):
            with self.assertRaises(TypeError):
                self.mem.register_reader(spec(fn, "new"))
        with self.assertRaises(ValueError):
            self.mem.search("poster", policy="r26", fallback_policy="r33", **S)

    def test_pinned_loading(self):
        entry = Mock()
        entry.group = "opencma.readers"
        entry.name = "next-test"
        entry.load.return_value = spec()
        dist = Mock(version="0.1", entry_points=[entry])
        args = dict(distribution="trial", version="0.1", revision="trial.1")
        with patch("cma.readers.metadata.distributions", return_value=[dist]) as find:
            with self.assertRaises(ValueError):
                load_reader("next-test", **dict(args, version="0.2"))
            entry.load.assert_not_called()
            self.assertEqual(load_reader("next-test", **args), spec())
            with self.assertRaises(ValueError):
                load_reader("next-test", **dict(args, revision="trial.2"))
            find.return_value = [dist, dist]
            with self.assertRaises(ValueError):
                load_reader("next-test", **args)
            find.return_value = [dist]
            dist.entry_points = [entry, entry]
            with self.assertRaises(ValueError):
                load_reader("next-test", **args)

    def test_invalid_outputs_and_opt_in_fallback(self):
        mid = self.row["id"]
        for i, bad in enumerate(
            (
                ReadResult("untrusted", (("unknown", 1.0),)),
                ReadResult("bad", ((mid, 1.0), (mid, 2.0))),
                ReadResult("bad", ((mid, float("nan")),)),
                ReadResult("bad", ((mid, float("inf")),)),
                ReadResult("bad", ((mid, True),)),
                ReadResult("bad", ()),
                ReadResult("大" * 150, ((mid, 1.0),)),
                ReadResult("ok", ((mid, 1.0),), route=""),
                None,
            )
        ):
            name = "invalid" + str(i)
            self.mem.register_reader(spec(lambda q, bad=bad: bad, name))
            with self.assertRaises(ValueError):
                self.mem.search("poster", policy=name, **S)
            self.assertIsNone(self.mem.explain())
            result = self.mem.search("poster", policy=name, fallback_policy="r33", **S)
            self.assertEqual(result["policy"], "r33")
            self.assertEqual(self.mem.explain()["fallback_from"], name)
            self.assertEqual(self.mem.policy, "r33")
        with self.assertRaises(ValueError):
            self.mem.search("poster", policy="missing", fallback_policy="r33", **S)

    def test_private_error_redaction(self):
        def bad(q):
            raise RuntimeError("private material")

        self.mem.register_reader(spec(bad, "err"))
        self.mem.search("poster", policy="err", fallback_policy="r26", **S)
        trace = self.mem.explain()
        self.assertEqual(trace["fallback_error"], "RuntimeError")
        self.assertNotIn("private", repr(trace))
        with self.assertRaises(ValueError):
            self.mem.search(
                "poster", policy="err", fallback_policy="r26", version="other", **S
            )

    def test_same_snapshot_with_concurrent_writer(self):
        with TemporaryDirectory() as path:
            file = Path(path) / "state.db"
            with Memory(file) as other, Memory(file) as m:
                old = m.add("poster red", key="poster", **S)["results"][0]

                def writer(q):
                    other.add("poster black", key="poster", **S)
                    return echo(q)

                m.register_reader(spec(writer, "first"))
                m.register_reader(spec())
                pair = m.compare("poster", baseline="first", candidate="next-test", **S)
                self.assertEqual(pair["token_delta"], 0)
                self.assertFalse(pair["context_changed"])
                for side in ("baseline", "candidate"):
                    self.assertEqual(pair[side]["context"], "poster red")
                    self.assertEqual(
                        pair["diagnostics"][side]["revisions"], {old["id"]: 1}
                    )
                self.assertIsNone(m.explain())
                self.assertEqual(
                    m.search("poster", policy="next-test", **S)["context"],
                    "poster black",
                )

    def test_isolation_and_clock(self):
        seen = []

        def record(q):
            seen.append(q)
            return echo(q)

        self.mem.register_reader(spec(record, "observer"))
        self.mem.add("poster new", key="poster", **S)
        for user, thread in [("other", "t"), ("u", "elsewhere")]:
            self.mem.add("poster private", user_id=user, thread_id=thread)
        self.mem.search("poster", policy="observer", as_of=self.row["seq"], **S)
        self.assertEqual(seen[0].as_of, self.row["seq"])
        r = seen[0].records[0]
        self.assertEqual((r.text, r.key, r.revision), ("poster black", "poster", 1))
        self.assertEqual(self.mem.explain()["hidden_revisions"][r.id], [])
        self.mem.search(
            "without lexical overlap", retrieval="recent", policy="observer", **S
        )
        self.assertEqual([r.text for r in seen[-1].records], ["poster new"])
        self.mem.search("poster", policy="observer", user_id="absent")
        self.assertEqual(len(seen), 2)
        self.assertEqual(self.mem.explain()["route"], "empty")

    def test_no_metadata_sharing(self):
        self.mem.add("data", key="item", metadata={"nested": {"tag": "initial"}}, **S)

        def mutator(q):
            q.records[0].metadata["nested"]["tag"] = "changed"
            return echo(q)

        self.mem.register_reader(spec(mutator, "mutator"))
        pair = self.mem.compare(
            "data", key="item", baseline="mutator", candidate="next-test", **S
        )
        pair["diagnostics"]["baseline"]["revisions"].clear()
        self.assertTrue(pair["diagnostics"]["candidate"]["revisions"])
        pair["baseline"]["results"][0]["metadata"]["nested"].clear()
        self.assertEqual(
            pair["candidate"]["results"][0]["metadata"]["nested"]["tag"], "initial"
        )
        self.assertNotIn("changed", json.dumps(self.mem.export(**S)))

    def test_legacy_canary(self):
        for name in ("r26", "r29", "r30", "r31", "r32", "r33"):
            self.mem.set_policy(name)
            preview = self.mem.compare("poster", candidate="next-test", **S)
            self.assertEqual(self.mem.search("poster", **S), preview["baseline"])
            self.assertEqual(name, self.mem.policy)

    def test_decisions_are_scoped_and_separate_from_the_prompt(self):
        mid = self.row["id"]

        def pick(q):
            return replace(
                echo(q), decisions=(ReadDecision(mid, "include", "current_key"),)
            )

        self.mem.register_reader(spec(pick, "pick"))
        prompt = self.mem.messages("poster", policy="pick", **S)
        self.assertNotIn("current_key", str(prompt))
        self.assertEqual(
            self.mem.explain()["decisions"],
            [dict(id=mid, revision=1, action="include", reason="current_key")],
        )
        self.assertNotIn("current_key", str(self.mem.export(**S)))

    def test_reject_invalid_or_conflicting_decisions(self):
        mid = self.row["id"]
        val = ReadDecision(mid, "include", "evidence")
        for i, decisions in enumerate(
            [
                (replace(val, id="unknown"),),
                (val, val),
                (replace(val, reason="raw text here"),),
                (replace(val, action="delete"),),
                (replace(val, action="exclude"),),
            ]
        ):
            name = "choice" + str(i)
            self.mem.register_reader(
                spec(lambda q, d=decisions: replace(echo(q), decisions=d), name)
            )
            with self.assertRaises(ValueError):
                self.mem.search("poster", policy=name, **S)
            self.assertIsNone(self.mem.explain())
