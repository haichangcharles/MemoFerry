"""Run MemoFerry with the same defaults as the cma CLI."""

from importlib.metadata import version

from cma.__main__ import main as run


def main(argv=None):
    return run(argv, prog="memoferry", version=version("memoferry"))


if __name__ == "__main__":
    main()
