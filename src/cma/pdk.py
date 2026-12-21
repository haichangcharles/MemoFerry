"""Developer tools. Run checks only against disposable storage."""

import argparse
import json
import re
from pathlib import Path
from uuid import uuid4

from .native import open_engine
from .provider_api import BUILTINS, HybridEngine, discover_providers, provider_name


def scaffold(name, directory):
    if provider_name(name) in BUILTINS or not re.fullmatch("[a-z][a-z0-9]{0,39}", name):
        raise ValueError("Use a unique simple lowercase name")
    dest = Path(directory)
    dest.mkdir(parents=True, exist_ok=False)
    module = "opencma_" + name
    (dest / "pyproject.toml").write_text(
        f'''[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "opencma-{name}"
version = "0.1.0"
description = "{name} memory provider for OpenCMAmemory"
requires-python = ">=3.10"
dependencies = ["context-map-agent>=0.23.0.dev1,<1"]

[project.entry-points."opencma.providers"]
{name} = "{module}:PROVIDER"

[tool.setuptools]
py-modules = ["{module}"]
''',
        encoding="utf-8",
    )
    src = Path(__file__).with_name("_starter.py").read_text(encoding="utf-8")
    if '"example"' not in src:
        raise RuntimeError("Invalid template")
    (dest / (module + ".py")).write_text(
        src.replace('"example"', json.dumps(name)), encoding="utf-8"
    )
    return {"directory": str(dest), "name": name}


def check_provider(engine, **options):
    """Write three nonce-scoped test records. Never point this at production."""
    provider_name(engine)
    nonce = uuid4().hex
    query = "probe" + nonce
    scope = dict(user_id="user" + nonce, thread_id="one")
    native = open_engine(engine, **options)
    try:
        if "add" not in getattr(native, "supported_operations", ("add",)):
            raise ValueError("Full conformance requires a writable sandbox")
        for user, thread, value in [
            (scope["user_id"], "one", "black"),
            (scope["user_id"], "two", "red"),
            ("other" + nonce, "one", "green"),
        ]:
            native.add(query + " " + value, user_id=user, thread_id=thread)

        def check(rows):
            if len(rows) != 1 or rows[0]["memory"] != query + " black":
                raise ValueError(
                    "Conformance failure: expected exactly one scoped result"
                )
            return rows[0]["id"]

        first = check(native.search(query, **scope)["results"])
        if first != check(native.search(query, limit=1, **scope)["results"]):
            raise ValueError("Unstable provider IDs")
        with HybridEngine(native) as mixed:
            hit = mixed.search(query, **scope)
            if first != check(hit["results"]) or "black" not in hit["context"]:
                raise ValueError("Hybrid conformance failed")
        return dict(
            provider=engine, native=True, hybrid=True, stable_id=True, isolated=True
        )
    finally:
        if callable(getattr(native, "close", None)):
            native.close()


def main(argv=None):
    p = argparse.ArgumentParser(prog="cma-provider")
    subs = p.add_subparsers(dest="action", required=True)
    new = subs.add_parser("init")
    new.add_argument("name")
    new.add_argument("directory")
    subs.add_parser("list")
    check = subs.add_parser("check")
    check.add_argument("name")
    check.add_argument(
        "--disposable",
        action="store_true",
        required=True,
        help="Allow three writes to temporary scopes",
    )
    args = p.parse_args(argv)
    if args.action == "init":
        result = scaffold(args.name, args.directory)
    elif args.action == "check":
        result = check_provider(args.name)
    else:
        result = discover_providers()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
