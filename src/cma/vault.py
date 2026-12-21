"""Scope-local archival commits, shared immutable records and isolated search indexes."""

from __future__ import annotations

from contextlib import contextmanager, closing
from datetime import datetime, timezone
import json
import sqlite3
from uuid import uuid4

from . import branches, trials, projection
from .archive import _encode, _read, restore_workspace, export_workspace
from .client import Memory
from .pmm import _digest, export_pmm


@contextmanager
def db(s):
    path = s._file.with_suffix(".vault.sqlite3")
    if path.is_symlink() or (path.exists() and path.stat().st_nlink != 1):
        raise ValueError("Linked archive")
    with closing(sqlite3.connect(path, timeout=5)) as con, con:
        path.chmod(0o600)
        con.execute(
            "CREATE TABLE IF NOT EXISTS blocks(hash TEXT PRIMARY KEY,value TEXT NOT NULL)"
        )
        con.execute(
            "CREATE TABLE IF NOT EXISTS commits(id TEXT PRIMARY KEY,stamp TEXT,source TEXT,label TEXT,manifest TEXT,checksum TEXT)"
        )
        con.execute(
            "CREATE TABLE IF NOT EXISTS journal(id TEXT PRIMARY KEY,stamp TEXT,provider TEXT,body TEXT,receipt TEXT)"
        )
        yield con


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def begin(s, name, text):
    item = uuid4().hex
    with db(s) as con:
        con.execute(
            "INSERT INTO journal VALUES (?,?,?,?,NULL)", (item, stamp(), name, text)
        )
    return item


def confirm(s, item, result):
    receipt = [
        dict(id=r["id"], status=r.get("status", r.get("event")))
        for r in result["results"]
    ]
    if not receipt:
        raise ValueError("Missing receipt")
    with db(s) as con:
        updated = con.execute(
            "UPDATE journal SET receipt=? WHERE id=? AND receipt IS NULL",
            (_encode(receipt), item),
        )
        if updated.rowcount != 1:
            raise ValueError("Receipt changed")


def _snapshot(s, source, native=False):
    if source != s._default:
        raise ValueError("Refresh current route")
    if native and source.endswith("/local"):
        raise ValueError("No managed source")
    if source.endswith("/local"):
        return branches.snapshot(s, source)
    name = source.split("/")[0]
    if name not in s._owned:
        raise ValueError("History unavailable")
    if native:
        rows = [
            (key, when, text, _encode([dict(id=key, status="native")]))
            for key, when, text in projection.inventory(s, name)
        ]
    else:
        with db(s) as con:
            rows = con.execute(
                "SELECT id,stamp,body,receipt FROM journal WHERE provider=? ORDER BY rowid",
                (name,),
            ).fetchall()
        if not rows or any(r[3] is None for r in rows):
            raise ValueError("No confirmed history or unresolved receipts")
    with Memory(":memory:", auto_update=False) as client:
        for item, at, text, receipt in rows:
            client.add(
                text,
                user_id=s._scope[0],
                thread_id=s._scope[1],
                metadata=dict(
                    source=name, event=item, at=at, receipt=json.loads(receipt)
                ),
            )
        return export_workspace(client, grants=branches._grant(s))


def save(s, source, label, native=False):
    if not label.strip() or len(label) > 72:
        raise ValueError("Invalid name")
    raw = _snapshot(s, source, native)
    if native:
        label = "Native · " + label
    data = json.loads(raw)
    sect = data["payload"]["sections"][0]
    parts = [(sect["history"], "records"), (sect, "events"), (sect, "vectors")]
    key = uuid4().hex
    with db(s) as con:
        for obj, field in parts:
            blocks = [(_digest(r), _encode(r)) for r in obj[field]]
            con.executemany("INSERT OR IGNORE INTO blocks VALUES (?,?)", blocks)
            obj[field] = [k for k, _ in blocks]
        when = stamp()
        digest = _digest([key, when, source, label, data])
        con.execute(
            "INSERT INTO commits VALUES (?,?,?,?,?,?)",
            (key, when, source, label, _encode(data), digest),
        )
    return dict(item=key, **catalog(s))


def load(s, item):
    with db(s) as con:
        record = con.execute(
            "SELECT stamp,source,label,manifest,checksum FROM commits WHERE id=?",
            (item,),
        ).fetchone()
        if not record:
            raise ValueError("Unknown checkpoint")
        when, source, label, raw, checksum = record
        data = json.loads(raw)
        if checksum != _digest([item, when, source, label, data]):
            raise ValueError("Changed manifest")
        sec = data["payload"]["sections"][0]
        for obj, field in [
            (sec["history"], "records"),
            (sec, "events"),
            (sec, "vectors"),
        ]:
            obj[field] = [
                json.loads(
                    con.execute(
                        "SELECT value FROM blocks WHERE hash=?", (ref,)
                    ).fetchone()[0]
                )
                for ref in obj[field]
            ]
    raw = _encode(data)
    h = branches.history(raw)
    if (h["user_id"], h["thread_id"]) != s._scope:
        raise PermissionError("Cross-scope")
    return raw


def catalog(s):
    with db(s) as con:
        return dict(
            commits=[
                dict(item=i, at=t, source=r, label=n)
                for i, t, r, n in con.execute(
                    "SELECT id,stamp,source,label FROM commits ORDER BY rowid DESC"
                )
            ],
            blocks=con.execute("SELECT count(*) FROM blocks").fetchone()[0],
            pending=con.execute(
                "SELECT count(*) FROM journal WHERE receipt IS NULL"
            ).fetchone()[0],
            targets=["cma"]
            + [n for n in ("otter", "mem0") if n + "/native" in s._routes]
            + [
                n
                for n in projection.TARGETS
                if n in s._owned and s._owned[n][0].poll() is None
            ],
        )


def plan(s, item, target):
    if target not in catalog(s)["targets"]:
        raise ValueError("Unavailable index")
    raw = load(s, item)
    section = _read(raw)["sections"][0]
    with Memory(":memory:") as tmp:
        stats = restore_workspace(tmp, raw, grants=branches._grant(s))
        view = (
            export_pmm(tmp, user_id=s._scope[0], thread_id=s._scope[1], bank="copy")
            if target != "cma"
            else None
        )
    texts = (
        [r["content"] for r in json.loads(view["archive"])["records"]] if view else []
    )
    with db(s) as con:
        original = con.execute(
            "SELECT source FROM commits WHERE id=?", (item,)
        ).fetchone()[0]
    journal = original.split("/")[0] in projection.TARGETS
    if journal and view:
        records = section["history"]["records"]
        if view["excluded"]["metadata"] != len(records):
            raise ValueError("Mixed scope")
        texts = [r["memory"] for r in records]
        view["excluded"]["metadata"] = 0
    report = dict(
        journal=journal,
        revisions=len(section["history"]["records"]),
        events=len(section["events"]),
        vectors=len(section["vectors"]),
        expired=stats["expired_on_import"],
        indexed=len(texts),
        excluded=view["excluded"] if view else {},
        target=target,
    )
    report["review_id"] = _digest([s._default, s._revision, item, raw, texts, report])
    return report, texts, raw


def apply(s, item, target, review_id):
    report, texts, raw = plan(s, item, target)
    if review_id != report["review_id"] or not s._default:
        raise ValueError("Stale review")
    if target == "mem0" and len(texts) > 128:
        raise ValueError("Mem0 readback limit")
    if target != "cma" and not texts:
        raise ValueError("No safe indexable records")
    source = s._default
    name = "trial-" + uuid4().hex
    entry = dict(
        source=source,
        origin=trials.identity(s, source),
        created=stamp(),
        target=target,
        pin=s._pin(target),
        checkpoint=item,
        copied=report["revisions"] if target == "cma" else len(texts),
    )

    def populate(client, path):
        if target == "cma":
            restore_workspace(client, raw, grants=branches._grant(s))
        elif target in projection.TARGETS:
            client.build(texts)
        else:
            scope = dict(user_id=s._scope[0], thread_id=s._scope[1])
            ids = []
            for text in texts:
                records = client.add(text, **scope)["results"]
                if len(records) != 1:
                    raise ValueError("Missing receipt")
                ids.append(records[0]["id"])
            if len(set(ids)) != len(texts):
                raise ValueError("Identity collapse")
            if target == "otter":
                with closing(
                    sqlite3.connect(
                        (path / "memory.sqlite3").as_uri() + "?mode=ro", uri=True
                    )
                ) as conn:
                    found = conn.execute(
                        "SELECT id,body FROM facts WHERE owner=? AND thread=?", s._scope
                    ).fetchall()
                if sorted(found) != sorted(zip(ids, texts)):
                    raise ValueError("Readback mismatch")
            else:
                found = client.get_all(**scope, limit=128)["results"]
                if sorted((r["id"], r["memory"]) for r in found) != sorted(
                    zip(ids, texts)
                ):
                    raise ValueError("Readback mismatch")
        if plan(s, item, target)[0]["review_id"] != review_id:
            raise ValueError("Review changed")

    return trials.publish(s, name, entry, populate)


def run(s, action, **args):
    with s._guard:
        if s._closed:
            raise ValueError("Closed")
        if action == "preview":
            return plan(s, **args)[0]
        if action == "download":
            return dict(archive=load(s, **args))
        return {"list": catalog, "save": save, "apply": apply}[action](s, **args)
