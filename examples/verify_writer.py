"""Smoke-test an explicitly trusted key/value writer in a disposable store."""

import argparse
import json
from cma import Memory, load_writer


def verify(spec, first="color=red", second="color=black", key="color"):
    scope = dict(user_id="qa", thread_id="work")
    opts = dict(scope, writer=spec.name)
    with Memory(":memory:", writers=[spec]) as m:
        preview = m.write(first, dry_run=True, **opts)
        if m.export(**scope)["records"] or not preview["results"]:
            raise ValueError("Preview changed history or produced no plan")
        for text in (first, first, second):
            m.write(text, **opts)
        rows = [r for r in m.export(**scope)["records"] if r["key"] == key]
        if (
            len(rows) != 2
            or rows[0]["id"] != rows[1]["id"]
            or rows[0]["memory"] == rows[1]["memory"]
            or m.get_all(user_id="qa")["results"]
        ):
            raise ValueError("Revision or scope check failed")
        return dict(
            name=spec.name,
            revision=spec.revision,
            writer_api=spec.api_version,
            revisions=len(rows),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--name", default="example")
    p.add_argument("--distribution", default="opencma-example-writer")
    p.add_argument("--version", default="0.1.0")
    p.add_argument("--revision", default="example.1")
    p.add_argument("--first", default="color=red")
    p.add_argument("--second", default="color=black")
    p.add_argument("--key", default="color")
    args = vars(p.parse_args())
    fixture = {k: args.pop(k) for k in ("first", "second", "key")}
    print(json.dumps(verify(load_writer(**args), **fixture)))
