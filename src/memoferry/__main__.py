"""Run MemoFerry with the same defaults as the cma CLI."""

import sys
from importlib.metadata import version

from cma.__main__ import main as run


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["studio"]:
        from .studio import main as studio

        return studio(argv[1:])
    if argv[:1] == ["benchmark"]:
        try:
            from pmb.cli import main as benchmark
            from pmb.retrievers import GROUP  # noqa: F401 - PMB 0.3+ protocol
        except ModuleNotFoundError as exc:
            if exc.name not in ("pmb", "pmb.cli", "pmb.retrievers"):
                raise
            print(
                "Install Personal Memory Benchmark 0.3+ in this environment. "
                "See https://github.com/haichangcharles/MemoFerry/blob/main/docs/pmb.md",
                file=sys.stderr,
            )
            return 2
        return benchmark(
            ["run", *argv[1:]], default_engines=("recent", "keyword", "memoferry")
        )
    return run(argv, prog="memoferry", version=version("memoferry"))


if __name__ == "__main__":
    raise SystemExit(main())
