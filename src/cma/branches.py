"""Studio copy-on-fork checkpoints and reviewable, non-destructive three-way merges."""

from datetime import datetime, timezone
from uuid import uuid4

from . import trials
from .access import Access
from .archive import _read, export_workspace, restore_workspace
from .client import Memory
from .pmm import _digest


def _grant(s):
    user, thread = s._scope
    return [Access(user, (thread,), True)]


def snapshot(s, source):
    client = s._routes[source].client
    if not source.endswith("/local") or not isinstance(client, Memory):
        raise ValueError("Use a local CMA workspace")
    return export_workspace(client, grants=_grant(s))


def history(raw):
    return _read(raw)["sections"][0]["history"]


def _base(s, source):
    name = source.partition("/")[0]
    entry = s._trials[name]
    if source != name + "/local" or entry["origin"] != trials.identity(
        s, entry["source"]
    ):
        raise ValueError("Source changed")
    path = trials._location(s, name) / "base.json"
    if path.is_symlink():
        raise ValueError("Unsafe checkpoint")
    raw = path.read_text("utf8")
    if _digest(raw) != entry["base"]:
        raise ValueError("Checkpoint changed")
    return entry["source"], raw


def index(raw):
    """Only unconstrained, live user facts can be edited, shared or merged here."""
    h = history(raw)
    life = h.get("lifecycle", {})
    frozen = {
        v["mid"]
        for v in life.get("states", [])
        if v["inactive"] or v["expires"] is not None
    }
    linked = {v[k] for v in life.get("edges", []) for k in ("src", "dst")}
    linked.update(v["source_seq"] for v in h["records"] if v["source_seq"] is not None)
    active = (life.get("thread") or {}).get("active", 1)
    facts = {}
    for v in h["records"]:
        key = v["key"]
        if not key:
            continue
        can = bool(
            active
            and v["role"] == "user"
            and not v["metadata"]
            and not key.startswith(("auto.", "external.v1:"))
            and v["id"] not in frozen
            and v["seq"] not in linked
            and v["source_seq"] is None
        )
        facts[key] = dict(
            value=v["memory"], revision=v["revision"], editable=can, id=v["id"]
        )
    return facts


def _current(s, source):
    if source != s._default:
        raise ValueError("Refresh after switching workspace")
    return snapshot(s, source)


def inspect(s, source):
    raw = _current(s, source)
    facts = index(raw)
    return dict(
        review_id=_digest([source, raw]),
        facts=[dict(key=k, **v) for k, v in sorted(facts.items()) if v["editable"]],
        revisions=len(history(raw)["records"]),
        protected=sum(not v["editable"] for v in facts.values()),
    )


def revisions(s, source, review_id, key):
    raw = _check(s, source, review_id)
    current = index(raw)[key]
    if not current["editable"]:
        raise ValueError("Protected record")
    return dict(
        key=key,
        versions=[
            dict(revision=v["revision"], value=v["memory"], at=v["created_at"])
            for v in history(raw)["records"]
            if v["id"] == current["id"]
            and v["role"] == "user"
            and not v["metadata"]
            and v["source_seq"] is None
        ],
    )


def _check(s, source, review_id):
    raw = _current(s, source)
    if review_id != _digest([source, raw]):
        raise ValueError("Workspace changed")
    return raw


def _put(client, scope, key, value, revision):
    if not key.strip() or key != key.strip() or not value.strip():
        raise ValueError("Blank key or value")
    client.upsert(
        value, key=key, user_id=scope[0], thread_id=scope[1], expected_revision=revision
    )


def edit(s, source, review_id, key, value):
    raw = _check(s, source, review_id)
    old = index(raw).get(key)
    if (old and not old["editable"]) or not (
        (history(raw).get("lifecycle", {}).get("thread") or {}).get("active", 1)
    ):
        raise ValueError("Protected key")
    _put(s._routes[source].client, s._scope, key, value, old["revision"] if old else 0)
    return inspect(s, source)


def _branch(s, parent, raw, label, changes, verify, merged_from=None):
    label = label.strip()
    if not label or len(label) > 72:
        raise ValueError("Invalid branch label")
    name = "trial-" + uuid4().hex
    entry = dict(
        target="cma",
        pin=s._pin("cma"),
        source=parent,
        origin=trials.identity(s, parent),
        created=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        base=_digest(raw),
        label=label,
        copied=len(history(raw)["records"]),
        merged_from=merged_from,
        applied=list(changes),
    )

    def populate(client, path):
        with (path / "base.json").open("x", encoding="utf8") as out:
            (path / "base.json").chmod(0o600)
            out.write(raw)
        restore_workspace(client, raw, grants=_grant(s))
        before = index(raw)
        for key, value in changes.items():
            _put(client, s._scope, key, value, before.get(key, {}).get("revision", 0))
        verify()

    return trials.publish(s, name, entry, populate)


def fork(s, source, review_id, label):
    raw = _check(s, source, review_id)
    return _branch(s, source, raw, label, {}, lambda: _check(s, source, review_id))


def restore(s, source, review_id, label):
    _check(s, source, review_id)
    parent, raw = _base(s, source)
    return _branch(s, parent, raw, label, {}, lambda: _check(s, source, review_id))


def _diff(s, source, against=None):
    child = _current(s, source)
    parent, base = _base(s, source)
    if against is not None and against != parent:
        other, origin = _base(s, against)
        if against == source or other != parent or history(origin) != history(base):
            raise ValueError("Choose branches from the same fork point")
        parent = against
    live = snapshot(s, parent)
    a, b, c = map(index, (base, live, child))
    rows = []
    for key in sorted(a.keys() | b.keys() | c.keys()):
        triple = [f.get(key) for f in (a, b, c)]
        x, y, z = [v["value"] if v else None for v in triple]
        if x == y == z and a.get(key) == b.get(key) == c.get(key):
            continue
        if any(v and not v["editable"] for v in triple) or (
            a.get(key)
            and (
                not b.get(key)
                or not c.get(key)
                or any(v["id"] != a[key]["id"] for v in triple)
            )
        ):
            rows.append(dict(key=key, kind="protected"))
            continue
        kind = (
            "same"
            if y == z
            else "parent"
            if x == z
            else "branch"
            if x == y
            else "conflict"
        )
        rows.append(dict(key=key, base=x, parent=y, branch=z, kind=kind))
    return dict(
        review_id=_digest([source, parent, base, live, child]),
        parent=parent,
        rows=rows,
        unkeyed=sum(not v["key"] for v in history(child)["records"]),
    ), live


def diff(s, source, against=None):
    return _diff(s, source, against)[0]


def merge(s, source, review_id, label, decisions, against=None):
    def verify():
        report, raw = _diff(s, source, against)
        if report["review_id"] != review_id:
            raise ValueError("Review expired")
        return report, raw

    report, raw = verify()
    proposals = {
        r["key"]: r["branch"]
        for r in report["rows"]
        if r["kind"] in ("branch", "conflict")
    }
    if decisions.keys() != proposals.keys() or any(
        v not in ("parent", "branch") for v in decisions.values()
    ):
        raise ValueError("Resolve every proposal")
    changes = {k: proposals[k] for k, v in decisions.items() if v == "branch"}
    if not changes:
        raise ValueError("No changes selected")
    return _branch(s, report["parent"], raw, label, changes, verify, source)


def run(s, action, **body):
    with s._guard:
        if s._closed:
            raise ValueError("Closed studio")
        return {
            "inspect": inspect,
            "revisions": revisions,
            "edit": edit,
            "fork": fork,
            "restore": restore,
            "diff": diff,
            "merge": merge,
        }[action](s, **body)
