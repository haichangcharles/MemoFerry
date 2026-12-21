"""Execute explicitly authorized, version-pinned Context Plans. No inference here."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from . import lifecycle as life
from .lifecycle import identifier as ident
from .readers import _read_records

PLAN_API = 1
_ALLOWED = {
    "CREATE_THREAD": {"topic"},
    "RESUME_THREAD": set(),
    "DEACTIVATE_THREAD": set(),
    "PUT": {"key", "value", "expected_revision", "metadata"},
    "SUPERSEDE": {"key", "value", "expected_revision", "metadata"},
    "INVALIDATE_DEPENDENTS": {"source"},
    "DEACTIVATE": {"source"},
    "REACTIVATE": {"source"},
    "EXPIRE_AT": {"source", "expires_at"},
    "LINK": {"source", "target", "kind"},
    "UNLINK": {"source", "target", "kind"},
}


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True)
class ContextPlan:
    """Canonical wire form. Caller-owned metadata is never treated as authority."""

    wire: str

    @classmethod
    def parse(cls, value):
        if isinstance(value, cls):
            value = json.loads(value.wire)
        if (
            not isinstance(value, dict)
            or set(value) - {"operations", "api_version"}
            or type(value.get("api_version", 1)) is not int
            or value.get("api_version", 1) != PLAN_API
        ):
            raise ValueError("Unsupported Context Plan")
        ops = value.get("operations")
        if not isinstance(ops, list) or not 1 <= len(ops) <= 64:
            raise ValueError("Expected 1 to 64 operations")
        for op in ops:
            if (
                not isinstance(op, dict)
                or not isinstance(op.get("action"), str)
                or op["action"] not in _ALLOWED
                or set(op) - {"action", "thread", "reason"} - _ALLOWED[op["action"]]
            ):
                raise ValueError("Invalid operation or unexpected field")
            if "reason" in op and not re.fullmatch(
                "[A-Za-z][A-Za-z0-9_.-]{0,63}", ident(op["reason"])
            ):
                raise ValueError("Expected a reason code")
        return cls(_json(dict(api_version=PLAN_API, operations=ops)))

    def to_dict(self):
        return json.loads(self.wire)


def _threads(user_id, allowed_threads):
    ident(user_id)
    if (
        not isinstance(allowed_threads, (list, tuple, set, frozenset))
        or not 1 <= len(allowed_threads) <= 64
    ):
        raise ValueError("Declare an explicit allowed_threads collection")
    return sorted({ident(t) for t in allowed_threads})


def _thread(db, scope):
    row = db.execute(
        "SELECT active,generation FROM cma_threads WHERE owner=? AND thread=?", scope
    ).fetchone()
    if row:
        return bool(row[0]), row[1]
    exists = db.execute(
        "SELECT 1 FROM versions WHERE owner=? AND thread=? LIMIT 1", scope
    ).fetchone()
    return (True, 0) if exists else (None, 0)


def _node(db, scope, ref):
    if (
        isinstance(ref, dict)
        and set(ref) == {"id", "revision"}
        and type(ref["revision"]) is int
    ):
        col, value, rev = "mid", ident(ref["id"]), ref["revision"]
    else:
        key, sep, r = ident(ref).rpartition(".v")
        if not sep or not r.isdigit():
            raise ValueError("Expected key.vN or {id,revision}")
        col, value, rev = "slot", ident(key), int(r)
    row = db.execute(
        f"SELECT * FROM versions WHERE owner=? AND thread=? AND {col}=? AND rev=?",
        (*scope, value, rev),
    ).fetchone()
    if not row:
        raise ValueError("Unknown scoped revision")
    return row


def _state(db, user, threads):
    digest = hashlib.sha256()
    for thread in threads:
        scope = user, thread
        life.sweep(db, scope)
        digest.update(_json([scope, life.extras(db, scope)]).encode())
        for event in db.execute(
            "SELECT event_id FROM cma_events WHERE owner=? AND thread=? AND details LIKE ? ORDER BY event_id",
            (*scope, '%"action":"feedback"%'),
        ):
            digest.update(event[0].encode())
        for row in db.execute(
            "SELECT mid,seq,rev FROM versions WHERE owner=? AND thread=? ORDER BY seq",
            scope,
        ):
            digest.update(_json(list(row)).encode())
    return digest.hexdigest()


def _event(db, scope, data):
    life.activate(db)
    event = uuid4().hex
    db.execute(
        "INSERT INTO cma_events VALUES(?,?,?,?,?)",
        (*scope, event, datetime.now(timezone.utc).isoformat(), _json(data)),
    )
    return event


class PlanRuntime:
    def _run_operation(self, db, scope, op):
        action = op["action"]
        active, generation = _thread(db, scope)
        result = {"thread": scope[1], "action": action}
        if "reason" in op:
            result["reason"] = op["reason"]
        if action in ("CREATE_THREAD", "RESUME_THREAD", "DEACTIVATE_THREAD"):
            if (active is None) != (action == "CREATE_THREAD"):
                raise ValueError("Thread already exists or cannot be resumed")
            db.execute(
                """INSERT INTO cma_threads VALUES (?,?,?,?) ON CONFLICT(owner,thread)
            DO UPDATE SET active=excluded.active,generation=excluded.generation""",
                (*scope, int(action != "DEACTIVATE_THREAD"), generation + 1),
            )
            return result
        if active is not True:
            raise ValueError("Create or resume the thread first")
        if action in ("PUT", "SUPERSEDE"):
            key = ident(op.get("key"))
            value = op.get("value")
            if key.startswith(("auto.", "mem0:", "external.v1:")) or not isinstance(
                value, str
            ):
                raise ValueError("Expected an explicit user key and text")
            row = db.execute(
                "SELECT mid,rev FROM versions WHERE owner=? AND thread=? AND slot=? ORDER BY rev DESC LIMIT 1",
                (*scope, key),
            ).fetchone()
            rev = row[1] if row else 0
            expected = op.get("expected_revision", rev)
            if (
                type(expected) is not int
                or expected != rev
                or bool(row) != (action == "SUPERSEDE")
            ):
                raise ValueError("Plan revision conflict")
            from .client import _attrs

            attrs = _attrs(op["metadata"]) if "metadata" in op else None
            change = self._write(
                scope,
                [({"role": "user", "content": value}, key, attrs)],
                expected=rev,
                dedup=True,
                _db=db,
            )["results"][0]
            return dict(result, revision=change["revision"], event=change["event"])
        node = _node(db, scope, op.get("source"))
        seq = node["seq"]
        if action in ("LINK", "UNLINK"):
            target = _node(db, scope, op.get("target"))
            kind = op.get("kind", "depends")
            if target["mid"] == node["mid"] or kind not in ("depends", "reference"):
                raise ValueError("Invalid edge")
            args = seq, target["seq"], kind
            if action == "LINK":
                if kind == "depends" and seq in life.walk(db, scope, [args[1]]):
                    raise ValueError("Cyclic dependency")
                db.execute(
                    "INSERT INTO cma_edges VALUES(?,?,?) ON CONFLICT DO NOTHING", args
                )
            else:
                db.execute(
                    "DELETE FROM cma_edges WHERE src=? AND dst=? AND kind=?", args
                )
            return result
        if action == "INVALIDATE_DEPENDENTS":
            affected = []
            for q in sorted(life.walk(db, scope, [seq]) - {seq}):
                current = db.execute(
                    "SELECT mid,seq FROM versions WHERE mid=(SELECT mid FROM versions WHERE seq=?) ORDER BY rev DESC LIMIT 1",
                    (q,),
                ).fetchone()
                if current and current[1] == q:
                    life.set_state(db, current[0], inactive=True)
                    affected.append(q)
            return dict(result, affected=affected)
        if self._existing(db, scope, node["mid"])["seq"] != seq:
            raise ValueError("Select the current revision")
        if action == "EXPIRE_AT":
            life.set_state(
                db, node["mid"], expires=life.timestamp(op.get("expires_at"))
            )
        else:
            life.set_state(db, node["mid"], inactive=action == "DEACTIVATE")
        return dict(result, seq=seq)

    def preview_plan(self, plan, *, user_id, allowed_threads, actor="agent"):
        return self._execute_context(plan, user_id, allowed_threads, actor, None)

    def apply_plan(self, plan, *, token, user_id, allowed_threads, actor="agent"):
        return self._execute_context(
            plan, user_id, allowed_threads, actor, ident(token)
        )

    def _execute_context(
        self, plan, user_id, allowed_threads, actor, token, initial=None
    ):
        parsed = ContextPlan.parse(plan)
        threads = _threads(user_id, allowed_threads)
        if actor not in ("agent", "human"):
            raise ValueError("Invalid actor")
        with self._store.transaction(True) as db:
            state = _state(db, user_id, threads)
            if initial is not None and initial != state:
                raise ValueError("State changed during planning")
            fingerprint = hashlib.sha256(
                _json([parsed.wire, actor, state]).encode()
            ).hexdigest()
            if token is not None and token != fingerprint:
                raise ValueError("Plan or state changed, preview again")
            db.execute("SAVEPOINT cma_plan")
            life.activate(db)
            target = None
            receipts = []
            for op in parsed.to_dict()["operations"]:
                if op["action"] == "CREATE_THREAD":
                    if "topic" in op and "thread" in op and op["thread"] != op["topic"]:
                        raise ValueError("Conflicting thread identifiers")
                    target = ident(op.get("topic", op.get("thread")))
                else:
                    target = ident(op.get("thread", target))
                if target not in threads:
                    raise PermissionError("Thread outside authorized scope")
                result = self._run_operation(db, (user_id, target), op)
                receipts.append(result)
            if token is None:
                db.execute("ROLLBACK TO cma_plan")
            else:
                for receipt in receipts:
                    scope = user_id, receipt["thread"]
                    receipt["event_id"] = _event(
                        db, scope, dict(receipt, actor=actor, plan_id=fingerprint)
                    )
            db.execute("RELEASE cma_plan")
        self._trace.set(None)
        return dict(
            plan=parsed.to_dict(),
            token=fingerprint,
            applied=token is not None,
            results=receipts,
        )

    def propose_plan(self, text, *, planner, user_id, allowed_threads, limit=32):
        """Pass trusted CMA code a detached, authorized set of active records."""
        threads = _threads(user_id, allowed_threads)
        if (
            not callable(planner)
            or not isinstance(text, str)
            or not text.strip()
            or type(limit) is not int
            or not 1 <= limit <= 128
        ):
            raise ValueError("Invalid planner input")
        with self._store.transaction() as db:
            initial = _state(db, user_id, threads)
            inputs = {}
            from ._store import public

            for t in threads:
                rows = self._store.candidates(
                    db, user_id, t, None, "current", None, None, limit
                )
                inputs[t] = dict(
                    active=_thread(db, (user_id, t))[0],
                    records=_read_records({r["mid"]: public(r) for r in rows}),
                )
        plan = planner(text, inputs)
        return self._execute_context(plan, user_id, threads, "agent", None, initial)

    def graph(self, *, user_id, thread_id="default"):
        scope = ident(user_id), ident(thread_id)
        with self._store.transaction() as db:
            life.sweep(db, scope)
            extra = life.extras(db, scope)
            active = {
                r["seq"]
                for r in self._store.candidates(
                    db, *scope, None, "current", None, None, 2147483647
                )
            }
            rows = db.execute(
                "SELECT seq,mid,rev,slot,speaker,source_seq FROM versions WHERE owner=? AND thread=? ORDER BY seq",
                scope,
            ).fetchall()
            nodes = [
                dict(
                    seq=r[0],
                    id=r[1],
                    revision=r[2],
                    key=r[3],
                    role=r[4],
                    active=r[0] in active,
                )
                for r in rows
            ]
            edges = extra.get("edges", []) + [
                dict(src=r[5], dst=r[0], kind="reply") for r in rows if r[5] is not None
            ]
            return dict(
                active=_thread(db, scope)[0],
                nodes=nodes,
                edges=edges,
                states=extra.get("states", []),
            )

    def events(self, *, user_id, thread_id="default", limit=100):
        self._limit(limit)
        with self._store.transaction() as db:
            return [
                dict(id=r[0], timestamp=r[1], details=json.loads(r[2]))
                for r in db.execute(
                    "SELECT event_id,stamp,details FROM cma_events WHERE owner=? AND thread=? ORDER BY stamp DESC LIMIT ?",
                    (ident(user_id), ident(thread_id), limit),
                )
            ]

    def feedback(self, event_id, rating, *, user_id, thread_id="default"):
        scope = ident(user_id), ident(thread_id)
        if type(rating) is not int or rating not in (-1, 0, 1):
            raise ValueError("Expected a rating of -1, 0 or 1")
        with self._store.transaction(True) as db:
            if not db.execute(
                "SELECT 1 FROM cma_events WHERE owner=? AND thread=? AND event_id=?",
                (*scope, ident(event_id)),
            ).fetchone():
                raise ValueError("Unknown event")
            return _event(
                db, scope, dict(action="feedback", target=event_id, rating=rating)
            )
