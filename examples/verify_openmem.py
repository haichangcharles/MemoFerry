"""Test both PMM directions with a clean OpenMem checkout and fixture transports."""

import json
import subprocess
import sys
from pathlib import Path

from cma import Memory
from cma.pmm import export_pmm, import_pmm, preview_pmm


def main(repo):
    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()

    if git("rev-parse", "HEAD") != "c6a90b3b72f38fbe4230876742ea640ddace4666" or git(
        "status", "--porcelain", "--", "cli"
    ):
        raise ValueError("Use the clean c6a90b3 OpenMem reference")

    def node(op, payload=None):
        return subprocess.run(
            ["node", str(Path(__file__).with_suffix(".mjs")), repo, op],
            input=payload,
            check=True,
            text=True,
            capture_output=True,
        ).stdout

    print("OpenMem fixture observations", node("probe").strip())
    raw = node("export")
    scope = dict(user_id="alice", thread_id="prototype")
    options = dict(**scope, instance="fixture")
    with Memory(":memory:") as m:

        def run():
            plan = preview_pmm(m, raw, **options)
            return import_pmm(
                m,
                raw,
                **options,
                bank="alpha",
                accept_flatten=True,
                review_id=plan["review_id"],
            )["imported"]

        assert (run(), run()) == (501, 0)
        out = export_pmm(m, **scope, bank="destination")
        assert out["records"] == 501
        assert json.loads(node("import", out["archive"])) == {
            "source": "opencma",
            "imported": 501,
        }
        print("501 texts verified in both directions, zero new rows on replay")


if __name__ == "__main__":
    main(sys.argv[1])
