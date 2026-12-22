"""Exercise both installed CLIs on a PMB checkout's public demo."""

import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from pmb.data import read


def check(fixture, root):
    subprocess.run(
        ["memoferry", "benchmark", "-i", fixture, "-d", root, "--budget", "145"],
        check=True,
    )
    subprocess.run(
        [
            "pmb",
            "evaluate",
            "-d",
            root,
            "--run-id",
            "paired",
            "--budget",
            "145",
            "--engine",
            "memoferry",
            "--adapter",
            "memoferry-pmb",
        ],
        check=True,
    )
    subprocess.run(["pmb", "compare", "-d", root, "--run-id", "paired"], check=True)
    rows = read(root / "runs/default/runs.jsonl")
    assert {r["engine"] for r in rows} == {"recent", "keyword", "memoferry"}
    paired = read(root / "runs/paired/runs.jsonl")
    assert len(paired) == 12
    for native, adapter in zip(paired[::2], paired[1::2], strict=True):
        assert (native["engine"], adapter["engine"]) == ("memoferry", "adapter")
        assert native["retriever"]["distribution"] == "memoferry"
        assert not native["error"] and not adapter["error"]
        for field in ("candidates", "selected", "used", "case_id", "answer"):
            assert native[field] == adapter[field], field
        assert native["used"] <= 145


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        check(Path(sys.argv[1]), Path(tmp) / "dataset")
