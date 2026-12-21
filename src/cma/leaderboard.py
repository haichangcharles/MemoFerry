"""Evaluate explicit read routes on the same labeled retrieval cases. No generation."""

from __future__ import annotations

import hashlib
import json
from math import ceil
from time import perf_counter

from .client import _valid
from .native import _check_limit


def _norm(s):
    return " ".join(s.casefold().split())


def leaderboard(client, cases, *, engines, limit=5):
    """Opt-in evaluation sends every query to all listed engines, never the labels."""
    _check_limit(limit)
    if (
        not isinstance(engines, (tuple, list))
        or not engines
        or len(engines) != len(set(engines))
    ):
        raise ValueError("Supply distinct routes")
    catalog = client.catalog()["engines"]
    if any(
        k not in catalog or "search" not in catalog[k]["operations"] or k == "auto"
        for k in engines
    ):
        raise PermissionError("Use explicit authorized search routes")
    if not isinstance(cases, list) or not cases:
        raise ValueError("Provide a nonempty list of cases")
    ids = set()
    for c in cases:
        if not isinstance(c, dict) or set(c) - {"id", "query", "required", "forbidden"}:
            raise ValueError("Invalid case")
        key = _valid(c.get("id"), "case id")
        if key in ids:
            raise ValueError("Duplicate case")
        ids.add(key)
        _valid(c.get("query"), "query")
        if not c.get("required"):
            raise ValueError("Missing required evidence")
        for field in ("required", "forbidden"):
            items = c.get(field, [])
            if not isinstance(items, list) or len(
                {_norm(_valid(t, "evidence")) for t in items}
            ) != len(items):
                raise ValueError("Expected unique evidence strings")
    fingerprint = hashlib.sha256(
        json.dumps(cases, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    rows = []
    for name in engines:
        log = []
        for c in cases:
            start = perf_counter()
            try:
                page = client.search(c["query"], engine=name, limit=limit)
                if page["routing"]["engine"] != name:
                    raise ValueError("Route mismatch")
                if "context" in page:
                    evidence = [_norm(page["context"])]
                else:
                    evidence = [_norm(r["memory"]) for r in page["results"]]

                def found(text):
                    return any(_norm(text) in s for s in evidence)

                recall = sum(found(t) for t in c["required"]) / len(c["required"])
                bad = any(found(t) for t in c.get("forbidden", []))
                tokens = (page["routing"].get("reported_usage") or {}).get(
                    "total_tokens"
                )
                sample = dict(
                    recall=recall,
                    forbidden=bad,
                    passed=recall == 1 and not bad,
                    error=None,
                    tokens=tokens,
                )
            except Exception as exc:
                sample = dict(
                    recall=0.0,
                    forbidden=None,
                    passed=False,
                    error=type(exc).__name__,
                    tokens=None,
                )
            log.append(
                dict(sample, id=c["id"], ms=round((perf_counter() - start) * 1000, 3))
            )
        n = len(log)
        times = sorted(p["ms"] for p in log)
        successful = [p for p in log if p["error"] is None]
        metered = [p["tokens"] for p in log if p["tokens"] is not None]
        rows.append(
            dict(
                engine=name,
                mode=catalog[name]["mode"],
                cases=n,
                failures=n - len(successful),
                pass_rate=sum(p["passed"] for p in log) / n,
                mean_recall=sum(p["recall"] for p in log) / n,
                forbidden_rate=sum(p["forbidden"] for p in successful) / len(successful)
                if successful
                else None,
                p50_ms=times[ceil(0.5 * n) - 1],
                p95_ms=times[ceil(0.95 * n) - 1],
                metered=len(metered),
                reported_tokens=sum(metered) if metered else None,
                details=log,
            )
        )
    return dict(
        format="opencma.retrieval.v1",
        suite_sha256=fingerprint,
        limit=limit,
        results=sorted(
            rows,
            key=lambda r: (
                -r["pass_rate"],
                -r["mean_recall"],
                r["failures"],
                r["engine"],
            ),
        ),
    )
