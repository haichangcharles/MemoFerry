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
description = "{name} memory provider for MemoFerry"
requires-python = ">=3.10"
dependencies = ["memoferry>=0.30,<1"]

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
    return check_native(open_engine(engine, **options))


def check_native(native):
    engine = native.name
    nonce = uuid4().hex
    query = "probe" + nonce
    scope = dict(user_id="user" + nonce, thread_id="one")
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


def main(argv=None, *, prog="cma-provider", studio_defaults=None):
    p = argparse.ArgumentParser(prog=prog)
    subs = p.add_subparsers(dest="action", required=True)
    audit = subs.add_parser("doctor")
    audit.add_argument("--root", default="~/.opencma")
    audit.add_argument("--project", type=Path)
    bridge = subs.add_parser("bridge")
    bridge.add_argument("--root", default="~/.opencma")
    actions = bridge.add_subparsers(dest="task", required=True)
    for verb in ("init", "edit", "check", "enable", "restore", "status", "disable"):
        task = actions.add_parser(verb)
        task.add_argument("name")
        if verb == "init":
            task.add_argument("--vendor", type=Path, action="append", default=[])
        if verb == "edit":
            task.add_argument(
                "script", type=Path, help="Python editor run offline, in tmpfs"
            )
        if verb in ("enable", "restore"):
            task.add_argument("--sha256", required=True)
        if verb == "disable":
            task.add_argument(
                "--remove-code",
                action="store_true",
                help="Drop executable snapshots, keep draft and data",
            )
    studio = subs.add_parser("studio")
    studio.add_argument("--root", default=None if studio_defaults else "~/.opencma")
    studio.add_argument("--project", type=Path)
    studio.add_argument("--port", type=int, default=0 if studio_defaults else 8767)
    studio.add_argument("--user", default="local")
    studio.add_argument("--thread", default="default")
    studio.add_argument("--registry")
    studio.add_argument("--allow-host", action="append", default=[])
    studio.add_argument("--memcog")
    studio.add_argument("--no-browser", action="store_true")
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
    review = subs.add_parser("approve")
    review.add_argument("--registry", required=True)
    review.add_argument("--sha256", required=True)
    review.add_argument("--database")
    review.add_argument(
        "--form", help="Trusted JSON file with title, summary and fields"
    )
    publish = subs.add_parser("publish")
    publish.add_argument("wheel")
    publish.add_argument("--registry", required=True)
    for action in ("search", "install"):
        cmd = subs.add_parser(action)
        cmd.add_argument("--registry", required=True)
        cmd.add_argument("--token-env")
        if action == "install":
            cmd.add_argument("name")
            cmd.add_argument("--version", required=True)
            cmd.add_argument("--sha256", required=True)
        else:
            cmd.add_argument("query", nargs="?", default="")
    for mode in ("serve", "benchmark"):
        run = subs.add_parser(mode)
        run.add_argument("config")
        run.add_argument("--user", required=True)
        run.add_argument("--thread", default="default")
        if mode == "serve":
            run.add_argument("--port", type=int, default=8766)
            run.add_argument("--token-env", default="OPENCMA_TOKEN")
            run.add_argument("--registry")
            run.add_argument("--write", action="store_true")
        else:
            run.add_argument("cases")
            run.add_argument("--engines", nargs="+", required=True)
            run.add_argument("--limit", type=int, default=5)
    args = p.parse_args(argv)
    if args.action == "studio":
        from .studio_app import launch

        if studio_defaults:
            studio_defaults(args)
        launch(args)
        return
    if args.action in {"serve", "benchmark"}:
        from .hub import OpenCMAMemory

        with OpenCMAMemory.from_config(
            args.config,
            user_id=args.user,
            thread_id=args.thread,
            write=getattr(args, "write", False),
        ) as hub:
            if args.action == "benchmark":
                from .leaderboard import leaderboard

                cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
                print(
                    json.dumps(
                        leaderboard(hub, cases, engines=args.engines, limit=args.limit),
                        indent=2,
                    )
                )
            else:
                import os

                import uvicorn

                from .gateway import create_gateway
                from .market import Marketplace

                token = os.environ.get(args.token_env)
                market = Marketplace(args.registry) if args.registry else None
                app = create_gateway({token: hub}, marketplace=market)
                uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)
        return
    if args.action == "doctor":
        from .doctor import doctor

        result = doctor(args.root, args.project)
    elif args.action == "bridge":
        from .bridge import Bridge

        local = Bridge(args.root, args.name)
        if args.task == "init":
            result = local.init(args.vendor)
        elif args.task == "edit":
            result = local.edit(args.script.read_bytes())
        elif args.task == "check":
            result = local.verify()
        elif args.task in {"enable", "restore"}:
            result = local.verify(args.sha256, restore=args.task == "restore")
        elif args.task == "disable":
            result = local.disable(remove_code=args.remove_code)
        else:
            result = local.status()
    elif args.action == "approve":
        from .catalog import approve

        options = (
            json.loads(Path(args.form).read_text(encoding="utf8")) if args.form else {}
        )
        if not isinstance(options, dict) or set(options) - {
            "title",
            "summary",
            "fields",
        }:
            p.error("Expected title, summary, fields")
        result = approve(args.registry, args.sha256, database=args.database, **options)
    elif args.action in {"publish", "search", "install"}:
        import os
        from contextlib import ExitStack

        from .market import Marketplace, install_wheel

        with ExitStack() as stack:
            if "://" in args.registry:
                if args.action == "publish":
                    p.error("Publish from a trusted registry directory")
                from .remote import RouterClient

                registry = stack.enter_context(
                    RouterClient(
                        args.registry,
                        token=os.environ.get(args.token_env or "OPENCMA_TOKEN"),
                    )
                )
                if args.action == "search":
                    result = registry.marketplace(args.query)
                else:
                    info, raw = registry.fetch_wheel(args.sha256)
            else:
                registry = Marketplace(args.registry)
                if args.action == "publish":
                    result = registry.publish(args.wheel)
                elif args.action == "search":
                    result = registry.search(args.query)
                else:
                    info, raw = registry.fetch(args.sha256)
            if args.action == "install":
                result = install_wheel(
                    args.name, args.version, args.sha256, info["filename"], raw
                )
    elif args.action == "init":
        result = scaffold(args.name, args.directory)
    elif args.action == "check":
        result = check_provider(args.name)
    else:
        result = discover_providers()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
