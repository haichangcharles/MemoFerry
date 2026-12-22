"""Small JSON CLI for local scripts. Prompts and answers stay on the caller's machine."""

import argparse
import json
import sys
from sqlite3 import Error

from .client import Memory


def main(argv=None, *, prog="cma", version=None):
    parser = argparse.ArgumentParser(prog=prog, description=__doc__)
    if version:
        parser.epilog = "Open the workbench with memoferry studio. Run memoferry benchmark --help for evaluation."
        parser.add_argument("--version", action="version", version=f"%(prog)s {version}")
    parser.add_argument("--storage", default="~/.cma/memory.sqlite3")
    parser.add_argument("--user", required=True)
    parser.add_argument("--thread", default="default")
    parser.add_argument("--policy", default="r33")
    subs = parser.add_subparsers(dest="action", required=True)
    add = subs.add_parser("add")
    add.add_argument("text", help="Use - to read from stdin")
    add.add_argument("--key")
    upsert = subs.add_parser("upsert")
    upsert.add_argument("text")
    upsert.add_argument("--key", required=True)
    add.add_argument("--ttl", type=float)
    upsert.add_argument("--ttl", type=float)
    upsert.add_argument("--metadata", type=json.loads)
    upsert.add_argument("--expected-revision", type=int)
    imp = subs.add_parser("import-mem0", help="Read one scoped JSON page from stdin")
    imp.add_argument("--agent-id")
    imp.add_argument("--run-id")
    imp.add_argument("--preserve-expiry", action="store_true")
    imp.add_argument("--on-conflict", choices=("error", "replace"), default="error")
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
    search.add_argument("--where", type=json.loads)
    search.add_argument("--retrieval", choices=("ranked", "recent"), default="ranked")
    listing = subs.add_parser("list")
    listing.add_argument("--limit", type=int, default=100)
    listing.add_argument("--where", type=json.loads)
    compare = subs.add_parser("compare")
    compare.add_argument("query")
    compare.add_argument("--candidate", required=True)
    compare.add_argument("--key")
    compare.add_argument("--where", type=json.loads)
    compare.add_argument("--as-of", type=int)
    compare.add_argument("--budget", type=int, default=448)
    compare.add_argument("--limit", type=int, default=5)
    compare.add_argument("--version", default="auto")
    compare.add_argument("--retrieval", choices=("ranked", "recent"), default="ranked")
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
            if args.action in ("add", "update", "upsert"):
                body = sys.stdin.read().rstrip("\n") if args.text == "-" else args.text
                if args.action == "add":
                    out = memory.add(body, key=args.key, ttl=args.ttl, **scope)
                elif args.action == "upsert":
                    out = memory.upsert(
                        body,
                        key=args.key,
                        metadata=args.metadata,
                        ttl=args.ttl,
                        expected_revision=args.expected_revision,
                        **scope,
                    )
                else:
                    out = memory.update(
                        args.id, body, expected_revision=args.expected_revision, **scope
                    )
            elif args.action == "import-mem0":
                out = memory.import_mem0(
                    json.load(sys.stdin),
                    agent_id=args.agent_id,
                    run_id=args.run_id,
                    on_conflict=args.on_conflict,
                    preserve_expiry=args.preserve_expiry,
                    **scope,
                )
            elif args.action in ("search", "compare"):
                compare_mode = args.action == "compare"
                run = memory.compare if compare_mode else memory.search
                out = run(
                    args.query,
                    limit=args.limit,
                    budget=args.budget,
                    version=args.version,
                    as_of=args.as_of,
                    key=args.key,
                    where=args.where,
                    retrieval=args.retrieval,
                    **({"candidate": args.candidate} if compare_mode else {}),
                    **scope,
                )
                if not compare_mode and args.explain:
                    out["explain"] = memory.explain()
            elif args.action == "list":
                out = memory.get_all(limit=args.limit, where=args.where, **scope)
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
