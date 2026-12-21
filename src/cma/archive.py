"""Portable, transactional workspace migration. Archives are trusted private data."""

from __future__ import annotations

import hashlib
import json
import struct
from datetime import datetime

from . import lifecycle as life
from ._store import public
from .access import Access
from .client import Memory
from .vectors import _vector

FORMAT = "opencma.workspace.v1"


def _encode(data):
    return json.dumps(
        data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )


def _grants(grants):
    result = {}
    for grant in grants:
        if not isinstance(grant, Access):
            raise TypeError("Use explicit Access entries")
        for thread in grant.threads:
            key = grant.user_id, thread
            if key in result:
                raise ValueError("Overlapping scopes")
            result[key] = grant.write
    if not result:
        raise ValueError("At least one explicit grant required")
    return result


def _section(db, scope, write):
    life.sweep(db, scope)
    records = [
        public(row)
        for row in db.execute(
            "SELECT * FROM versions WHERE owner=? AND thread=? ORDER BY seq", scope
        )
    ]
    extras = life.extras(db, scope)
    snap = dict(
        format="cma.history.v2" if extras else "cma.history.v1",
        user_id=scope[0],
        thread_id=scope[1],
        records=records,
    )
    if extras:
        snap["lifecycle"] = extras
    events = [
        list(r)
        for r in db.execute(
            "SELECT event_id,stamp,details FROM cma_events WHERE owner=? AND thread=? ORDER BY stamp,event_id",
            scope,
        )
    ]
    vectors = []
    for seq, model, vec in db.execute(
        "SELECT e.seq,e.model,e.vector FROM cma_vectors e JOIN versions v ON v.seq=e.seq WHERE v.owner=? AND v.thread=? ORDER BY e.seq,e.model",
        scope,
    ):
        values = (
            json.loads(vec)
            if getattr(db, "postgres", False)
            else list(struct.unpack(f"<{len(vec) // 4}f", vec))
        )
        vectors.append([seq, model, values])
    return dict(history=snap, events=events, vectors=vectors, write=write)


def export_workspace(memory, *, grants):
    """Export exactly the listed scopes, with one consistent database read."""
    if not isinstance(memory, Memory):
        raise TypeError("Requires a CMA-managed store")
    selected = _grants(grants)
    with memory._store.transaction(True) as db:
        sections = [_section(db, k, selected[k]) for k in sorted(selected)]
        sql = (
            "SELECT last_seq FROM cma_config WHERE id=1"
            if getattr(db, "postgres", False)
            else "SELECT seq FROM sqlite_sequence WHERE name='versions'"
        )
        high = (db.execute(sql).fetchone() or [0])[0]
    payload = dict(format=FORMAT, sections=sections, high_water=high)
    return _encode(
        dict(
            payload=payload,
            sha256=hashlib.sha256(_encode(payload).encode()).hexdigest(),
        )
    )


def _read(raw):
    envelope = json.loads(raw)
    data = envelope["payload"]
    if (
        data.get("format") != FORMAT
        or hashlib.sha256(_encode(data).encode()).hexdigest() != envelope["sha256"]
        or type(data["high_water"]) is not int
        or not 0 <= data["high_water"] < 2**63 - 1
        or not isinstance(data["sections"], list)
        or not data["sections"]
    ):
        raise ValueError("Damaged or incompatible archive")
    return data


def _load_extras(db, scope, section, seqs):
    pg = getattr(db, "postgres", False)
    if section["events"] or section["vectors"]:
        life.activate(db)
    for event, stamp, details in section["events"]:
        if datetime.fromisoformat(stamp).tzinfo is None or not isinstance(
            json.loads(details), dict
        ):
            raise ValueError("Invalid event")
        db.execute(
            "INSERT INTO cma_events VALUES (?,?,?,?,?)",
            (*scope, life.identifier(event), stamp, details),
        )
    for seq, model, values in section["vectors"]:
        if type(seq) is not int or seq not in seqs or not isinstance(values, list):
            raise ValueError("Invalid vector binding")
        encoded, _ = _vector(values, pg)
        db.execute(
            "INSERT INTO cma_vectors(seq,model,vector) SELECT seq,?,? FROM versions WHERE seq=? AND owner=? AND thread=?",
            (life.identifier(model), encoded, seq, *scope),
        )


def restore_workspace(memory, raw, *, grants):
    """Use a new destination. Caller supplies target access, never archive-derived credentials."""
    if not isinstance(memory, Memory):
        raise TypeError("Requires a CMA-managed store")
    target = _grants(grants)
    data = _read(raw)
    seen = set()
    ids = set()
    count = 0
    high = data["high_water"]
    with memory._store.transaction(True) as db:
        if memory._store.used(db) or any(
            db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
            for table in (
                "versions",
                "cma_states",
                "cma_events",
                "cma_threads",
                "cma_edges",
                "cma_vectors",
                "lex",
            )
        ):
            raise ValueError("Use an empty, new destination")
        for section in data["sections"]:
            h = section["history"]
            scope = h["user_id"], h["thread_id"]
            if (
                scope in seen
                or scope not in target
                or type(section["write"]) is not bool
                or (target[scope] and not section["write"])
            ):
                raise PermissionError("Duplicate, foreign or elevated access")
            seen.add(scope)
            rows = h["records"]
            new = {r["id"] for r in rows}
            if ids & new or any(r["seq"] > high for r in rows):
                raise ValueError("Inconsistent ID or sequence")
            ids.update(new)
            memory._restore_history(db, h, scope)
            _load_extras(db, scope, section, {r["seq"] for r in rows})
            count += len(rows)
        if set(target) != seen:
            raise PermissionError("Select exactly the archived scopes")
        if getattr(db, "postgres", False):
            db.execute("UPDATE cma_config SET last_seq=? WHERE id=1", (high,))
        elif high:
            db.execute("DELETE FROM sqlite_sequence WHERE name='versions'")
            db.execute("INSERT INTO sqlite_sequence VALUES ('versions',?)", (high,))
        stats = {
            table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in (
                "versions",
                "cma_states",
                "cma_events",
                "cma_edges",
                "cma_vectors",
            )
        }
    memory._trace.set(None)
    return dict(scopes=len(seen), expired_on_import=count - stats["versions"], **stats)
