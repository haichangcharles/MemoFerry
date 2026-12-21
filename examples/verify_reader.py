"""Check a trusted, explicitly pinned plugin against transient test data."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from cma import Memory, load_reader
from cma.info import runtime_info


def check(condition, label):
    if not condition:
        raise RuntimeError(label)


def verify(spec):
    """Fail on incompatible behavior. No existing database is opened."""
    scope = dict(user_id="test", thread_id="poster")
    query = "poster color"
    with TemporaryDirectory() as tmp:
        db = Path(tmp) / "new.db"
        with Memory(db, readers=[spec], policy="r33") as m:
            first = m.upsert("poster red", key="color", **scope)["results"][0]
            m.add({"role": "assistant", "content": "poster red draft"}, **scope)
            m.upsert("poster black", key="color", **scope)
            m.add("poster secret", user_id="other", thread_id="poster")
            m.add("poster private", user_id="test", thread_id="elsewhere")
            gone = m.add("poster deleted", **scope)["results"][0]
            m.delete(gone["id"], **scope)
            before = m.export(**scope)
            backup = m.backup(Path(tmp) / "rollback.db")
            original = m.search(query, **scope)
            report = []
            for options, rev, forbidden in [
                ({}, 2, "red"),
                ({"version": "previous"}, 1, "black"),
                ({"as_of": first["seq"]}, 1, "black"),
                ({"retrieval": "recent", "budget": 5}, 2, "red"),
            ]:
                pair = m.compare(query, candidate=spec.name, **scope, **options)
                tr = pair["diagnostics"]["candidate"]
                result = pair["candidate"]
                check(tr["revisions"] == {first["id"]: rev}, "eligibility mismatch")
                check(tr["reader_revision"] == spec.revision, "wrong revision")
                check(result["token_count"] <= tr["budget"], "budget exceeded")
                check(
                    not any(
                        term in result["context"].casefold()
                        for term in (forbidden, "secret", "private", "deleted")
                    ),
                    "hidden text",
                )
                if not options:
                    check(
                        result["context"].strip(), "empty response to a direct lookup"
                    )
                report.append(
                    dict(
                        revision=rev,
                        budget=tr["budget"],
                        context_changed=pair["context_changed"],
                        token_delta=pair["token_delta"],
                    )
                )
            check(m.policy == "r33", "default changed during comparison")
            m.set_policy(spec.name)
            check(
                m.search(query, **scope)["policy"] == spec.name.casefold(), "activation"
            )
            m.set_policy("r33")
            check(m.search(query, **scope) == original, "reader rollback")
            check(m.export(**scope) == before, "source records changed")
        for path in (db, backup):
            with Memory(path) as m:
                check(m.export(**scope) == before, "database replay")
                check(m.search(query, **scope) == original, "reopen without plugin")
        return dict(
            reader=spec.name,
            revision=spec.revision,
            api=spec.api_version,
            cases=report,
            rollback=True,
            sdk=runtime_info()["distribution_version"],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default="example")
    parser.add_argument("--distribution", default="opencma-example-reader")
    parser.add_argument("--version", default="0.1.0")
    parser.add_argument("--revision", default="example.1")
    print(json.dumps(verify(load_reader(**vars(parser.parse_args())))))
