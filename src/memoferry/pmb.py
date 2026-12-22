"""Personal Memory Benchmark retriever and portable stdin/stdout adapter."""

import json
import sys

from . import Memory


def rank(request):
    """Rank visible PMB messages. PMB alone packs, reads and grades the evidence."""
    scope, history, question = (request[k] for k in ("scope", "history", "question"))
    if not all(isinstance(x, str) and x.strip() for x in (scope, question)):
        raise ValueError("Missing scope or question")
    if not isinstance(history, list):
        raise ValueError("Expected a history list")
    seen = set()
    messages = []
    previous = 0
    for row in history:
        if (
            row["scope"] != scope
            or type(row["seq"]) is not int
            or row["seq"] <= previous
            or not isinstance(row["id"], str)
            or not row["id"].strip()
            or row["id"] in seen
            or row["role"] not in ("user", "assistant")
        ):
            raise ValueError("Invalid scoped message sequence")
        previous = row["seq"]
        seen.add(row["id"])
        messages.append({"role": row["role"], "content": row["text"]})
    if not messages:
        return []

    # A fresh database per query prevents later cutoffs contaminating earlier ones.
    with Memory(":memory:") as memory:
        writes = memory.add(messages, user_id=scope)["results"]
        # Revisions share a memory ID. Do not credit an older message for a new fact.
        source = {
            (record["id"], record["revision"]): row["id"]
            for record, row in zip(writes, history, strict=True)
        }
        results = memory.search(question, user_id=scope, limit=128)["results"]
        return [source[(r["id"], r["revision"])] for r in results]


def main():
    """PMB 0.2 adapter protocol. Never log the input transcript."""
    try:
        ids = rank(json.load(sys.stdin.buffer))
    except (KeyError, TypeError, ValueError):
        print("Invalid PMB request", file=sys.stderr)
        return 1
    # ASCII escapes also work with a non-UTF-8 terminal.
    print(json.dumps({"ids": ids}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
