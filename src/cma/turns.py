"""Compose trusted planners. Runtime owns scopes, revisions, preview and commit."""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass

from . import lifecycle as life
from ._store import public
from .plans import ContextPlan, _state, _thread, _threads
from .readers import ReadRecord, _read_records
from .writers import WriteRequest, validate_plan

_THREAD = {"CREATE_THREAD", "RESUME_THREAD", "DEACTIVATE_THREAD"}
_GRAPH = {"LINK", "UNLINK", "INVALIDATE_DEPENDENTS", "DEACTIVATE", "EXPIRE_AT"}


@dataclass(frozen=True)
class ThreadView:
    thread_id: str
    active: bool | None
    records: tuple[ReadRecord, ...]
    edges: tuple[tuple[int, int, str], ...]


@dataclass(frozen=True)
class ThreadRoute:
    thread_id: str
    operations: tuple[dict, ...] = ()


@dataclass(frozen=True)
class TurnRequest:
    text: str
    threads: tuple[ThreadView, ...]
    thread_id: str | None
    proposal: ContextPlan | None = None
    events: tuple[dict, ...] = ()


def propose_facts(engine, writer, text, records):
    facts = (text,)
    if engine.extractor is not None:
        facts = engine.extractor.run(WriteRequest(text, records))
        if (
            not isinstance(facts, tuple)
            or len(facts) > 64
            or any(
                not isinstance(f, str) or not f.strip() or "\x00" in f for f in facts
            )
        ):
            raise ValueError("Extractor must return a tuple of up to 64 facts")
    plan = ()
    for fact in facts:
        proposed = deepcopy(writer.propose(WriteRequest(fact, records)))
        validate_plan(proposed, records)
        plan += proposed
        validate_plan(plan, records)
    return plan


def _view(store, db, scope, limit):
    rows = store.candidates(db, *scope, None, "current", None, None, limit)
    records = _read_records({r["mid"]: public(r) for r in rows})
    seqs = {r.seq for r in records}
    edges = tuple(
        (e["src"], e["dst"], e["kind"])
        for e in life.extras(db, scope).get("edges", ())
        if e["src"] in seqs and e["dst"] in seqs
    )
    return ThreadView(scope[1], _thread(db, scope)[0], records, edges)


def _checked(operations, actions, allowed):
    if not isinstance(operations, tuple):
        raise ValueError("Expected tuple of operations")
    if not operations:
        return []
    ops = ContextPlan.parse(dict(operations=list(operations))).to_dict()["operations"]
    for op in ops:
        if op["action"] not in actions:
            raise ValueError("Action outside component contract")
        if op.get("thread") not in allowed:
            raise PermissionError("Expected an explicit authorized thread")
        if op.get("topic", op["thread"]) != op["thread"]:
            raise ValueError("Conflicting thread identifiers")
    return ops


def _graph_ops(operations, view, writes=()):
    ops = _checked(operations, _GRAPH, [view.thread_id])
    keys = {f"{r.key}.v{r.revision}" for r in view.records if r.key}
    ids = {(r.id, r.revision) for r in view.records}
    for op in writes:
        if "key" in op:
            keys.add(f"{op['key']}.v{op['expected_revision'] + 1}")
    for op in ops:
        for name in ("source", "target"):
            if name not in op:
                continue
            ref = op[name]
            if isinstance(ref, str) and ref in keys:
                continue
            if isinstance(ref, dict) and (ref.get("id"), ref.get("revision")) in ids:
                continue
            raise ValueError("Graph reference outside visible revisions")
    return ops


def _writes(engine, view, text):
    if not engine.writer:
        if engine.extractor:
            raise ValueError("An extractor needs a writer")
        return []
    operations = []
    for op in propose_facts(engine, engine.writer, text, view.records):
        base = dict(thread=view.thread_id, reason=op.reason)
        if op.action == "retire":
            row = next(r for r in view.records if r.key == op.key)
            operations.append(
                dict(
                    base,
                    action="DEACTIVATE",
                    source=dict(id=row.id, revision=row.revision),
                )
            )
        else:
            action = "SUPERSEDE" if op.expected_revision else "PUT"
            item = dict(
                base,
                action=action,
                key=op.key,
                value=op.text,
                expected_revision=op.expected_revision,
            )
            if op.metadata is not None:
                from .client import _attrs

                _attrs(op.metadata)
                item["metadata"] = op.metadata
            operations.append(item)
    return operations


class TurnRuntime:
    def _preview_stages(self, spec, user, threads, state, ops):
        if not ops:
            return dict(
                plan=None, token=None, applied=False, results=[], engine=spec.manifest()
            )
        result = self._execute_context(
            {"operations": ops}, user, threads, "agent", None, state
        )
        result["engine"] = spec.manifest()
        return result

    def plan_turn(
        self, text, *, user_id, allowed_threads, thread_id=None, engine=None, limit=32
    ):
        """Return a preview only. Explicit apply_plan is required to mutate memory."""
        self._trace.set(None)
        spec = self._get_engine(engine)
        threads = _threads(user_id, allowed_threads)
        if (
            not isinstance(text, str)
            or not text.strip()
            or "\x00" in text
            or type(limit) is not int
            or not 1 <= limit <= 128
        ):
            raise ValueError("Invalid turn or limit")
        if thread_id is not None and thread_id not in threads:
            raise PermissionError("Thread outside authorized scope")
        if not (spec.thread_manager or spec.graph_manager or spec.writer):
            raise ValueError("Engine has no turn planner")
        with self._store.transaction() as db:
            state = _state(db, user_id, threads)
            views = {t: _view(self._store, db, (user_id, t), limit) for t in threads}
        if spec.thread_manager:
            route = spec.thread_manager.run(
                TurnRequest(text, tuple(views.values()), thread_id)
            )
        else:
            if thread_id is None and len(threads) != 1:
                raise ValueError("Specify thread_id or a thread manager")
            route = ThreadRoute(thread_id or threads[0])
        if not isinstance(route, ThreadRoute):
            raise ValueError("Expected ThreadRoute")
        target = route.thread_id
        if target not in threads or (thread_id is not None and thread_id != target):
            raise PermissionError("Invalid thread selected")
        ops = _checked(route.operations, _THREAD, threads)
        view = views[target]
        # Simulate an explicit resume in a rolled-back savepoint. No plugin runs
        # while the database lock is held. The router saw no dormant records.
        if ops:
            with self._store.transaction(True) as db:
                if state != _state(db, user_id, threads):
                    raise ValueError("State changed during planning")
                db.execute("SAVEPOINT cma_route")
                for op in ops:
                    self._run_operation(db, (user_id, op["thread"]), op)
                view = _view(self._store, db, (user_id, target), limit)
                db.execute("ROLLBACK TO cma_route")
                db.execute("RELEASE cma_route")
        if spec.writer or spec.graph_manager:
            if view.active is None and spec.thread_manager:
                raise ValueError("Thread manager must create the new thread")
            if view.active is False:
                raise ValueError("Explicit resume required")
        writes = _writes(spec, view, text)
        if writes and view.active is None:
            ops.append(dict(action="CREATE_THREAD", thread=target))
        ops.extend(writes)
        if spec.graph_manager:
            proposal = ContextPlan.parse(dict(operations=ops)) if ops else None
            graph = spec.graph_manager.run(TurnRequest(text, (view,), target, proposal))
            ops.extend(_graph_ops(graph, view, writes))
        return self._preview_stages(spec, user_id, threads, state, ops)

    def reflect(self, *, user_id, thread_id="default", engine=None, limit=32):
        """Propose lifecycle edits from this thread's events and explicit feedback."""
        self._trace.set(None)
        spec = self._get_engine(engine)
        threads = _threads(user_id, [thread_id])
        scope = user_id, thread_id
        if not spec.reflector or type(limit) is not int or not 1 <= limit <= 128:
            raise ValueError("Expected a reflector and a valid limit")
        with self._store.transaction() as db:
            state = _state(db, user_id, threads)
            view = _view(self._store, db, scope, limit)
            if view.active is not True:
                raise ValueError("Active thread required")
            events = tuple(
                dict(id=r[0], timestamp=r[1], details=json.loads(r[2]))
                for r in db.execute(
                    "SELECT event_id,stamp,details FROM cma_events WHERE owner=? AND thread=? ORDER BY stamp DESC,event_id DESC LIMIT ?",
                    (*scope, limit),
                )
            )
        result = spec.reflector.run(TurnRequest("", (view,), thread_id, events=events))
        return self._preview_stages(
            spec, user_id, threads, state, _graph_ops(result, view)
        )
