"""Bounded metadata predicates over the current revision. SQL values are always bound."""

import json
import math

_ORDER = {"$gt": ">", "$gte": ">=", "$lt": "<", "$lte": "<="}


def compile_where(where, params, *, postgres=False):
    """Produce a predicate template shared by a selected row and its reply parent."""
    nodes = 0

    def bind(value):
        # Named placeholders must consist of letters in both storage adapters.
        n = len(params)
        if n >= 240:
            raise ValueError("Too many metadata filter parameters")
        name = "filter" + chr(97 + n // 26) + chr(97 + n % 26)
        params[name] = value
        return ":" + name

    def scalar(value):
        if type(value) not in (str, int, float, bool, type(None)) or (
            isinstance(value, float) and not math.isfinite(value)
        ):
            raise ValueError("Expected a finite JSON scalar")

    def eq(key, value):
        scalar(value)
        expected = bind(json.dumps({key: value}, allow_nan=False))
        return f"cma_matches(__attrs__,{expected})"

    def exists(key, op=None, value=None):
        table = (
            "json_each(CAST(__attrs__ AS json))" if postgres else "json_each(__attrs__)"
        )
        test = "f.key=" + bind(key)
        if op:
            if (
                type(value) not in (float, int)
                or (type(value) is int and not -(2**63) <= value < 2**63)
                or not math.isfinite(value)
            ):
                raise ValueError("Ordering requires a finite number in range")
            if postgres:
                numeric = "CASE WHEN json_typeof(f.value)='number' THEN CAST(CAST(f.value AS text) AS numeric) END"
            else:
                numeric = "CASE WHEN f.type IN ('integer','real') THEN f.value END"
            test += f" AND {numeric} {_ORDER[op]} {bind(value)}"
        return f"EXISTS(SELECT 1 FROM {table} AS f WHERE {test})"

    def field(key, op, arg):
        if op in _ORDER:
            return exists(key, op, arg)
        if op == "$exists" and type(arg) is bool:
            return ("" if arg else "NOT ") + exists(key)
        if op in ("$eq", "$ne"):
            matched = eq(key, arg)
        elif op in ("$in", "$nin") and isinstance(arg, list) and 1 <= len(arg) <= 32:
            matched = "(" + " OR ".join(eq(key, v) for v in arg) + ")"
        else:
            raise ValueError("Unknown or malformed metadata predicate")
        if op in ("$ne", "$nin"):
            return f"({exists(key)} AND NOT {matched})"
        return matched

    def obj(value, depth):
        nonlocal nodes
        if depth > 6 or not isinstance(value, dict) or not value:
            raise ValueError("Expected a nonempty metadata filter of depth at most six")
        nodes += len(value)
        if nodes > 64:
            raise ValueError("Too many metadata filter clauses")
        terms = []
        for key, arg in value.items():
            if not isinstance(key, str) or not key:
                raise ValueError("Invalid metadata key")
            if key in ("$and", "$or") and isinstance(arg, list):
                if not 1 <= len(arg) <= 32:
                    raise ValueError("Expected 1 to 32 subfilters")
                join = " AND " if key == "$and" else " OR "
                terms.append("(" + join.join(obj(sub, depth + 1) for sub in arg) + ")")
            elif key == "$not" and isinstance(arg, dict):
                terms.append("NOT " + obj(arg, depth + 1))
            elif isinstance(arg, dict):
                if not arg or len(arg) > 8:
                    raise ValueError("Invalid metadata comparisons")
                terms.extend(field(key, op, v) for op, v in arg.items())
            else:
                terms.append(eq(key, arg))
        return "(" + " AND ".join(terms) + ")"

    if (
        isinstance(where, dict)
        and where
        and all(
            isinstance(k, str) and k and type(v) in (str, int, float, bool, type(None))
            for k, v in where.items()
        )
    ):
        # Preserve the original flat filter contract and single equality check.
        params["attrs"] = json.dumps(where, allow_nan=False)
        return "cma_matches(__attrs__,:attrs)"
    return obj(where, 0)
