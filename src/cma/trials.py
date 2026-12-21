"""Build an independent local store from reviewed facts, then publish one route."""

from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timezone
import json
import re
import shutil
from types import MappingProxyType
from uuid import uuid4

from . import projection
from .backends import namespace
from .client import Memory
from .native import open_engine
from .pmm import _check_metadata, _digest, export_pmm
from .provider_api import HybridEngine, checked_page, current_rows
from .provision import AGMEM_PIN
from .router import Route

LIMIT = 64


def _key(text):
    m = re.fullmatch(r"([\w.-]{1,96})\s*=\s*(.+)", text.strip())
    return m[1].casefold() if m else None


def _facts(client, scope, query):
    user, thread = scope
    kw = dict(user_id=user, thread_id=thread)
    if isinstance(client, Memory):
        doc = export_pmm(client, **kw, bank="review")
        rows = json.loads(doc["archive"])["records"]
        skipped = sum(doc["excluded"].values())
        if query:
            ids = {
                row["id"]
                for row in client.search(query, version="current", limit=LIMIT, **kw)[
                    "results"
                ]
            }
            rows = [r for r in rows if r["id"] in ids]
        if len(rows) > LIMIT:
            raise ValueError("Use a narrower query")
        return [(r["id"], r["content"]) for r in rows], skipped
    # One verified native page only. Never call a hybrid ranker to enumerate.
    page = (
        client.search(query, **kw, limit=LIMIT)
        if query
        else client.get_all(**kw, limit=LIMIT + 1)
    )
    rows = checked_page(page, client.name, scope, LIMIT if query else LIMIT + 1)[
        "results"
    ]
    if len(rows) > LIMIT:
        raise ValueError("Use a narrower query")
    valid = []
    for row in current_rows(rows):
        if any(
            row.get(k) is not None
            for k in (
                "expires",
                "expires_at",
                "expiration_date",
                "ttl",
                "deleted_at",
                "acl",
                "permissions",
                "visibility",
                "private",
                "audience",
            )
        ) or row.get("deleted"):
            continue
        try:
            _check_metadata(row.get("metadata"))
        except ValueError:
            continue
        valid.append((row["id"], row["memory"]))
    return valid, len(rows) - len(valid)


def local_targets(studio):
    names = ["cma/local"]
    if "otter/native" in studio._routes:
        names.append("otter/native")
    if "agmem/native" in studio._routes and studio._pin("agmem") == {
        "bridge": AGMEM_PIN
    }:
        names.append("agmem/native")
    return names


def identity(s, route):
    if route not in s._routes:
        raise ValueError("Disconnected")
    name = route.split("/")[0]
    if name in s._trials:
        return _digest([s._scope, name, s._trials[name]["pin"]])
    profile = s._profiles[name]
    instance = (
        None if name in ("cma", "otter") or name in s._bridges else profile["instance"]
    )
    return _digest([s._scope, name, profile["pin"], instance])


def snapshot(s, route, query=""):
    stamp = identity(s, route)
    client = s._routes[route].client
    if isinstance(client, HybridEngine):
        client = client.native
        route = route.split("/")[0] + "/native"
    if not query and "get_all" not in s._routes[route].describe()["operations"]:
        raise ValueError("Search-only engine requires a query")
    rows, excluded = _facts(client, s._scope, query)
    if (
        any(len(text) > 64000 for _, text in rows)
        or sum(len(text.encode()) for _, text in rows) > 2**20
    ):
        raise ValueError("Narrow the query")
    return dict(
        route=route,
        stamp=stamp,
        excluded=excluded,
        rows=[
            dict(ref=_digest([stamp, key, text]), text=text)
            for key, text in sorted(rows)
        ],
    )


def _return_target(s, entry):
    source = entry["source"]
    if (
        not entry.get("initial")
        or source not in s._routes
        or identity(s, source) != entry["origin"]
    ):
        return None
    if source == "cma/local":
        return source
    if source in {"otter/native", "otter/cma"}:
        return "otter/native"
    return None


def plan(s, source, target, query="", delta=False):
    if (
        source != s._default
        or target not in local_targets(s)
        or source.partition("/")[0] == target.partition("/")[0]
    ):
        raise ValueError("Choose a connected target and the current source")
    query = query.strip()
    if delta:
        entry = s._trials.get(source.partition("/")[0])
        if query or not entry or _return_target(s, entry) != target:
            raise ValueError("Review the original connection without a filter")
    pages = [snapshot(s, route, query) for route in (source, target)]
    if delta:
        initial = set(entry["initial"])
        pages[0]["rows"] = [r for r in pages[0]["rows"] if r["ref"] not in initial]
    items = {}
    for side, page in zip(("source", "target"), pages):
        for row in page["rows"]:
            item = items.setdefault(
                row["text"],
                dict(text=row["text"], key=_key(row["text"]), refs=[], sides=[]),
            )
            item["refs"].append(row["ref"])
            if side not in item["sides"]:
                item["sides"].append(side)
    counts = Counter(r["key"] for r in items.values() if r["key"])
    rows = [
        dict(r, ref=_digest(r["refs"]), conflict=counts[r["key"]] > 1)
        for r in items.values()
    ]
    return dict(
        review_id=_digest([source, delta, query, pages, len(s._trials)]),
        rows=rows,
        counts=[len(p["rows"]) for p in pages],
        excluded=sum(p["excluded"] for p in pages),
        duplicates=sum(len(r["refs"]) - 1 for r in rows),
        conflicts=sum(n > 1 for n in counts.values()),
    )


def _location(s, name):
    if not re.fullmatch("trial-[a-f0-9]{32}", name):
        raise ValueError("Invalid trial")
    path = s.root
    for part in ("trials", namespace(*s._scope), name):
        path = path / part
        if path.is_symlink():
            raise ValueError("Linked trial")
    return path


def _open(s, name, record, stack, create=False):
    if name in s.cards or name in s._stacks:
        raise ValueError("Name collision")
    target = record["target"]
    path = _location(s, name)
    if not path.is_dir() or record["pin"] != s._pin(target):
        raise ValueError("Missing trial or changed provider")
    db = path / "memory.sqlite3"
    if db.is_symlink() or (
        not create
        and target not in ("mem0", "agmem", *projection.TARGETS)
        and not db.is_file()
    ):
        raise ValueError("Missing trial database")
    if target == "cma":
        client = open_engine("cma", storage=db)
    elif target in projection.TARGETS and record.get("checkpoint"):
        client = projection.Projection(s, name, target)
    elif target == "mem0" and record.get("checkpoint"):
        from .managed_mem0 import open_local

        if not create and not (path / "index").is_dir():
            raise ValueError("Missing Mem0 store")
        client = open_local(s.root, data=path)
    elif target == "otter":
        client = open_engine(
            "otter", registry=s.packages.registry("otter"), path=str(db)
        )
    elif target == "agmem" and record["pin"] == {"bridge": AGMEM_PIN}:
        client = s._bridges["agmem"][0].open(AGMEM_PIN)
        if not create and not (path / namespace(*s._scope) / ".mem").is_dir():
            raise ValueError("Missing agmem repository")
        client.data = path
    else:
        raise ValueError("Unsupported destination")
    if callable(getattr(client, "close", None)):
        stack.callback(client.close)
    if target == "cma":
        return client, {name + "/local": Route(client)}
    return client, {
        name + "/native": Route(client, writable=not record.get("checkpoint")),
        name + "/cma": Route(
            HybridEngine(client), writable=not record.get("checkpoint")
        ),
    }


def restore(s, target=None):
    for name, entry in s._trials.items():
        if target is not None and (entry["target"] != target or name in s._stacks):
            continue
        try:
            with ExitStack() as stack:
                _, routes = _open(s, name, entry, stack)
                s._routes = MappingProxyType({**s._routes, **routes})
                s._stacks[name] = stack.pop_all()
                s._warnings = [w for w in s._warnings if w != name]
        except Exception:
            if name not in s._warnings:
                s._warnings.append(name)


def _populate(client, scope, selected):
    kw = dict(user_id=scope[0], thread_id=scope[1])
    texts = [r["text"] for r in selected]
    if isinstance(client, Memory):
        client.add([{"role": "tool", "content": t} for t in texts], **kw)
    else:
        for text in texts:
            receipt = client.add(text, **kw)
            if not receipt.get("results"):
                raise ValueError("Missing receipt")
    if getattr(client, "name", None) == "agmem":
        # Read back each indexed file using the official scoped worker.
        for text in texts:
            match = re.search(r"\w+", text)
            if not match or text not in {
                t for _, t in _facts(client, scope, match[0])[0]
            }:
                raise ValueError("No matching search result")
    else:
        rows, _ = _facts(client, scope, "")
        if sorted(texts) != sorted(t for _, t in rows):
            raise ValueError("Readback mismatch")


def apply(s, source, target, review_id, selected, query="", approve=False, delta=False):
    if (
        approve is not True
        or not selected
        or len(selected) > LIMIT
        or len(set(selected)) != len(selected)
    ):
        raise ValueError("Confirm 1–64 unique facts")
    preview = plan(s, source, target, query, delta)
    if review_id != preview["review_id"]:
        raise ValueError("Changed snapshot")
    choices = [r for r in preview["rows"] if r["ref"] in selected]
    keys = [r["key"] for r in choices if r["key"]]
    if (
        len(keys) != len(set(keys))
        or len(choices) != len(selected)
        or not any("source" in r["sides"] for r in choices)
    ):
        raise ValueError("Resolve every conflicting key and select a source fact")
    name = "trial-" + uuid4().hex
    provider = target.split("/")[0]
    entry = dict(
        target=provider,
        pin=s._pin(provider),
        source=source,
        origin=identity(s, source),
        created=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        review=review_id,
        origins=[r["refs"] for r in choices],
        copied=len(choices),
        delta=delta,
    )

    def populate(client, path):
        _populate(client, s._scope, choices)
        if provider in {"otter", "cma"}:
            stamp = _digest([s._scope, name, entry["pin"]])
            entry["initial"] = [
                _digest([stamp, key, text])
                for key, text in _facts(client, s._scope, "")[0]
            ]
        if plan(s, source, target, query, delta)["review_id"] != review_id:
            raise ValueError("Changed during staging")

    return publish(s, name, entry, populate)


def publish(s, name, entry, populate):
    """Publish only after the private staged database has passed verification."""
    path = _location(s, name)
    path.mkdir(mode=0o700, parents=True)
    try:
        with ExitStack() as stack:
            client, routes = _open(s, name, entry, stack, create=True)
            populate(client, path)
            trials = {**s._trials, name: entry}
            default = next(iter(routes))
            s._save(s._profiles, default, trials=trials)
            s._trials = trials
            s._routes = MappingProxyType({**s._routes, **routes})
            s._stacks[name] = stack.pop_all()
            s._default = default
            s._policy()
    except BaseException:
        if name not in s._trials:
            shutil.rmtree(path, ignore_errors=True)
        raise
    return s.state()


def history(s):
    out = []
    for name, t in reversed(list(s._trials.items())):
        source = t["source"]
        connected = name in s._stacks
        out.append(
            dict(
                name=name,
                label=t.get("label"),
                checkpoint=t.get("checkpoint"),
                target=t["target"],
                source=source,
                created=t["created"],
                copied=t["copied"],
                route=name + ("/local" if t["target"] == "cma" else "/native"),
                writes=s._trial_writes.get(name, 0),
                available=connected,
                return_target=_return_target(s, t),
                can_return=source in s._routes and t["origin"] == identity(s, source),
            )
        )
    return out


def rollback(s, source):
    name = source.partition("/")[0]
    if source != s._default or name not in s._trials:
        raise ValueError("Stale rollback")
    trial = s._trials[name]
    if trial["origin"] != identity(s, trial["source"]):
        raise ValueError("Original source changed")
    return s.select(trial["source"])
