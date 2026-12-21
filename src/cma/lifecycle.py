"""Transactional lifecycle, dependency and scope primitives for the runtime."""

from __future__ import annotations

import math
import time
from datetime import datetime

MANAGED_SCHEMA = 4
TABLES = (
    "CREATE TABLE IF NOT EXISTS cma_states(mid TEXT PRIMARY KEY, inactive INTEGER NOT NULL DEFAULT 0, expires REAL)",
    "CREATE TABLE IF NOT EXISTS cma_threads(owner TEXT, thread TEXT, active INTEGER NOT NULL, generation INTEGER NOT NULL, PRIMARY KEY(owner,thread))",
    "CREATE TABLE IF NOT EXISTS cma_edges(src INTEGER, dst INTEGER, kind TEXT, PRIMARY KEY(src,dst,kind))",
    "CREATE INDEX IF NOT EXISTS cma_reverse ON cma_edges(dst)",
    "CREATE TABLE IF NOT EXISTS cma_events(owner TEXT,thread TEXT,event_id TEXT,stamp TEXT,details TEXT,PRIMARY KEY(owner,thread,event_id))",
    "CREATE TABLE IF NOT EXISTS cma_vectors(seq INTEGER,model TEXT,vector BLOB,PRIMARY KEY(seq,model))",
)


def activate(db):
    if not getattr(db, "postgres", False):
        db.execute("PRAGMA user_version=4")


def identifier(s):
    if not isinstance(s, str) or not s.strip() or "\x00" in s or len(s) > 512:
        raise ValueError("Invalid identifier")
    return s


def timestamp(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise ValueError("Expiry must include its timezone")
        value = value.timestamp()
    if (
        type(value) not in (int, float)
        or not math.isfinite(value)
        or not 0 < value < 253402300800
    ):
        raise ValueError("Expected a finite UNIX timestamp or an aware ISO date")
    return float(value)


def expired(db, mid):
    return (
        db.execute(
            "SELECT 1 FROM cma_states WHERE mid=? AND expires<=?", (mid, time.time())
        ).fetchone()
        is not None
    )


def set_state(db, mid, *, inactive=None, expires=None):
    activate(db)
    db.execute(
        "INSERT INTO cma_states(mid) VALUES(?) ON CONFLICT(mid) DO NOTHING", (mid,)
    )
    if inactive is not None:
        db.execute("UPDATE cma_states SET inactive=? WHERE mid=?", (int(inactive), mid))
    if expires is not None:
        db.execute(
            "UPDATE cma_states SET expires=? WHERE mid=?", (timestamp(expires), mid)
        )


def walk(db, scope, sources, *, all_revisions=False):
    """Directed dependency closure. Reference edges never propagate deletion."""
    seen = set(sources)
    todo = list(seen)
    while todo:
        node = todo.pop()
        sql = """SELECT seq,mid FROM versions WHERE owner=? AND thread=? AND
          (source_seq=? OR seq IN (SELECT dst FROM cma_edges WHERE src=? AND kind='depends'))"""
        for row in db.execute(sql, (*scope, node, node)):
            seqs = [row["seq"]]
            if all_revisions:
                seqs = [
                    q[0]
                    for q in db.execute(
                        "SELECT seq FROM versions WHERE mid=?", (row["mid"],)
                    )
                ]
            for seq in seqs:
                if seq not in seen:
                    seen.add(seq)
                    todo.append(seq)
    return seen


def erase(db, scope, mid=None):
    rows = db.execute(
        "SELECT seq,mid FROM versions WHERE owner=? AND thread=?"
        + (" AND mid=?" if mid is not None else ""),
        (*scope, mid) if mid is not None else scope,
    ).fetchall()
    if not rows:
        return 0
    seqs = {r["seq"] for r in rows}
    if mid is not None:
        seqs = walk(db, scope, seqs, all_revisions=True)
    for seq in seqs:
        db.execute(
            "DELETE FROM cma_states WHERE mid IN (SELECT mid FROM versions WHERE seq=?)",
            (seq,),
        )
        db.execute("DELETE FROM cma_edges WHERE src=? OR dst=?", (seq, seq))
        db.execute("DELETE FROM cma_vectors WHERE seq=?", (seq,))
        db.execute("DELETE FROM lex WHERE rowid=?", (seq,))
        db.execute("DELETE FROM versions WHERE seq=?", (seq,))
    return len(seqs)


def sweep(db, scope):
    rows = db.execute(
        """SELECT DISTINCT v.mid FROM versions v JOIN cma_states s ON v.mid=s.mid
    WHERE owner=? AND thread=? AND s.expires<=?""",
        (*scope, time.time()),
    ).fetchall()
    return sum(erase(db, scope, r[0]) for r in rows)


def live_condition():
    return """NOT EXISTS (SELECT 1 FROM cma_threads t WHERE t.owner=v.owner AND t.thread=v.thread AND t.active=0)
    AND NOT EXISTS (SELECT 1 FROM cma_states st WHERE st.mid=v.mid AND (st.inactive=1 OR st.expires<=:now))"""


def extras(db, scope):
    states = [
        dict(mid=r[0], inactive=r[1], expires=r[2])
        for r in db.execute(
            "SELECT DISTINCT s.mid,s.inactive,s.expires FROM cma_states s JOIN versions v ON s.mid=v.mid WHERE owner=? AND thread=? ORDER BY s.mid",
            scope,
        )
    ]
    edges = [
        dict(src=r[0], dst=r[1], kind=r[2])
        for r in db.execute(
            "SELECT src,dst,kind FROM cma_edges JOIN versions ON seq=src WHERE owner=? AND thread=? ORDER BY src,dst,kind",
            scope,
        )
    ]
    th = db.execute(
        "SELECT active,generation FROM cma_threads WHERE owner=? AND thread=?", scope
    ).fetchone()
    if not th and not edges and not states:
        return {}
    return {
        "states": states,
        "edges": edges,
        "thread": None if th is None else dict(active=th[0], generation=th[1]),
    }


def restore_extras(db, scope, data, records):
    if not isinstance(data, dict) or set(data) != {"states", "edges", "thread"}:
        raise ValueError("Invalid lifecycle snapshot")
    mids = {r["id"] for r in records}
    seqs = {r["seq"] for r in records}
    activate(db)
    th = data["thread"]
    if th is not None:
        if (
            type(th["active"]) is not int
            or th["active"] not in (0, 1)
            or type(th["generation"]) is not int
            or th["generation"] < 1
        ):
            raise ValueError("Invalid thread")
        db.execute(
            "INSERT INTO cma_threads VALUES(?,?,?,?)",
            (*scope, th["active"], th["generation"]),
        )
    seen = set()
    for r in data["states"]:
        if (
            r["mid"] not in mids
            or r["mid"] in seen
            or type(r["inactive"]) is not int
            or r["inactive"] not in (0, 1)
        ):
            raise ValueError("Invalid state")
        seen.add(r["mid"])
        set_state(db, r["mid"], inactive=r["inactive"], expires=r["expires"])
    for r in data["edges"]:
        a, b = r["src"], r["dst"]
        if (
            type(a) is not int
            or type(b) is not int
            or a not in seqs
            or b not in seqs
            or a == b
            or r["kind"] not in ("depends", "reference")
        ):
            raise ValueError("Invalid edge")
        db.execute("INSERT INTO cma_edges VALUES(?,?,?)", (a, b, r["kind"]))
    sweep(db, scope)
