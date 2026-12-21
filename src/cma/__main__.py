"""Small JSON CLI for local scripts. Prompts and answers stay on the caller's machine."""

import argparse
import json
import sys
from sqlite3 import Error

from .client import Memory


def main(argv=None):
    parser = argparse.ArgumentParser(prog="cma", description=__doc__)
    parser.add_argument("--storage", default="~/.cma/memory.sqlite3")
    parser.add_argument("--user", required=True)
    parser.add_argument("--thread", default="default")
    parser.add_argument("--policy", default="r33")
    subs = parser.add_subparsers(dest="action", required=True)
    add = subs.add_parser("add")
    add.add_argument("text", help="Use - to read from stdin")
    add.add_argument("--key")
    search = subs.add_parser("search")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=5)
    search.add_argument("--budget", type=int, default=448)
    search.add_argument(
        "--version", choices=("auto", "current", "previous", "original"), default="auto"
    )
    search.add_argument("--as-of", type=int)
    search.add_argument("--key")
    search.add_argument("--explain", action="store_true")
    subs.add_parser("list").add_argument("--limit", type=int, default=100)
    for action in ("history", "get", "update", "delete"):
        p = subs.add_parser(action)
        p.add_argument("id")
        if action == "update":
            p.add_argument("text", help="Use - to read from stdin")
            p.add_argument("--expected-revision", type=int)
    subs.add_parser("export")
    subs.add_parser("restore", help="Read one scope from stdin into a new database")
    args = parser.parse_args(argv)
    scope = dict(user_id=args.user, thread_id=args.thread)
    try:
        with Memory(args.storage, policy=args.policy) as memory:
            if args.action in ("add", "update"):
                body = sys.stdin.read().rstrip("\n") if args.text == "-" else args.text
                if args.action == "add":
                    out = memory.add(body, key=args.key, **scope)
                else:
                    out = memory.update(
                        args.id, body, expected_revision=args.expected_revision, **scope
                    )
            elif args.action == "search":
                out = memory.search(
                    args.query,
                    limit=args.limit,
                    budget=args.budget,
                    version=args.version,
                    as_of=args.as_of,
                    key=args.key,
                    **scope,
                )
                if args.explain:
                    out["explain"] = memory.explain()
            elif args.action == "list":
                out = memory.get_all(limit=args.limit, **scope)
            elif args.action == "export":
                out = memory.export(**scope)
            elif args.action == "restore":
                out = memory.restore(json.load(sys.stdin), **scope)
            else:
                out = getattr(memory, args.action)(args.id, **scope)
        print(json.dumps(out, ensure_ascii=False, allow_nan=False))
    except (Error, ValueError, KeyError, OSError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
