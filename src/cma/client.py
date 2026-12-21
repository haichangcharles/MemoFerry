"""Local memory with a durable source of truth and replaceable read policies."""

import json
import re
import sqlite3
import time
from contextlib import closing, nullcontext
from contextvars import ContextVar
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from . import lifecycle as life
from ._store import Store, public
from .engines import EngineRuntime, select_stage
from .memory import project_memory
from .pipeline import Turn
from .plans import PlanRuntime, _thread
from .readers import ReaderSpec, _decisions, _read_records, _run_spec, _validate_view
from .turns import TurnRuntime, propose_facts
from .writers import WriterSpec

_BUILTINS = ("r26", "r29", "r30", "r31", "r32", "r33")
_COLOR = r"(?:红|黑|白|蓝|绿|黄|紫|橙|粉|灰|棕)色"
_EN = r"(?:red|black|white|blue|green|yellow|purple|orange|pink|gray|grey|brown)"


def _valid(s, name):
    if not isinstance(s, str) or not s.strip() or "\x00" in s:
        raise ValueError(f"Expected nonempty {name}")
    return s


def _attrs(data):
    if not isinstance(data, dict) or any(not isinstance(k, str) for k in data):
        raise ValueError("metadata must be a JSON object")
    return json.dumps(data, ensure_ascii=False, allow_nan=False)


def _scope(user_id, thread_id, filters=None):
    f = {} if filters is None else dict(filters)
    if f.keys() - {"user_id", "thread_id"}:
        raise ValueError("Only user_id and thread_id filters are supported")
    for name, value in (("user_id", user_id), ("thread_id", thread_id)):
        if value is not None and name in f and f[name] != value:
            raise ValueError(f"Conflicting {name}")
    return (
        _valid(f.get("user_id", user_id), "user_id"),
        _valid(
            f.get("thread_id", "default" if thread_id is None else thread_id),
            "thread_id",
        ),
    )


def _slot(text, last):
    # Conservative, single-fact statements only. Arbitrary values use explicit keys.
    s = text.casefold().strip().rstrip(".。!！")
    if re.fullmatch(
        rf"(?:现在)?我(?:现在)?(?:更|最)?(?:喜欢|想要|偏好|要)(?:的颜色是)?{_COLOR}", s
    ) or re.fullmatch(
        rf"(?:my (?:favorite )?colou?r is|i (?:like|prefer)) (?:now )?{_EN}", s
    ):
        return "auto.color.preference"
    en = re.fullmatch(
        rf"(?:my |the )?([a-z]+(?: [a-z]+){{0,2}}) colou?r is (?:now )?{_EN}", s
    )
    if en:
        return "auto.color." + en[1]
    zh = re.fullmatch(
        rf"(?:我)?(?:想要|要|想做|做)?(?:一个|一张)?{_COLOR}的?(海报|背景|封面|标志|汽车|衣服|字体)",
        s,
    )
    zh = zh or re.fullmatch(
        rf"(?:我的|这个|这张)?(海报|背景|封面|标志|汽车|衣服|字体)(?:的)?(?:颜色)?(?:现在)?(?:用|要|是|改成|换成|改为|换为){_COLOR}",
        s,
    )
    if zh:
        return "auto.color." + zh[1]
    attr = re.fullmatch(r"my ([a-z]+(?: [a-z]+){0,3}) is (?:now )?([^.!?;,]{1,70})", s)
    if attr and not re.search(r"\b(?:and|or|but|if|not)\b", attr[2]):
        return "auto.attribute." + attr[1]
    attr = re.fullmatch(
        r"(?:现在)?我的([\u3400-\u9fff]{1,10}?)(?:现在)?(?:是|改为|换成|改成|变成)([^。！？，、；]{1,40})",
        s,
    )
    if attr and not re.search("和|或|但|如果", attr[2]) and not attr[1].endswith("不"):
        return "auto.attribute." + attr[1]
    if (
        last
        and last["slot"]
        and last["slot"].startswith("auto.color.")
        and (
            re.fullmatch(
                rf"(?:还是|改成|换成|改为|换为){_COLOR}(?:更好|好一点|吧|比较好)?", s
            )
            or re.fullmatch(
                rf"(?:actually,? |make it |switch to ){_EN}(?: instead)?", s
            )
        )
    ):
        return last["slot"]


def _mode(query, requested):
    if requested in ("current", "original", "previous"):
        return requested
    if requested != "auto":
        raise ValueError("version must be auto, current, original or previous")
    if re.search(
        r"最初|一开始|最开始|起初|最早|\boriginal(?:ly)?\b|\bat first\b", query, re.I
    ):
        return "original"
    if re.search(
        r"之前|上一个版本|上次的|原来|以前|\bprevious(?:ly)?\b|\bused to\b", query, re.I
    ):
        return "previous"
    return "current"


def _stamp():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _bytes(text):
    return len(text.encode("utf-8"))


class Memory(EngineRuntime, PlanRuntime, TurnRuntime):
    """A local SQLite store. Each operation is confined to one user and thread."""

    def __init__(
        self,
        storage="~/.cma/memory.sqlite3",
        *,
        policy="r33",
        budget=448,
        count_tokens=None,
        policies=None,
        readers=(),
        writers=(),
        engine="cma",
        engines=(),
        retriever=None,
        reranker=None,
        compiler=None,
        extractor=None,
        writer=None,
        thread_manager=None,
        graph_manager=None,
        reflector=None,
        auto_update=True,
        embeddings=None,
        semantic_window=64,
        vector_index=None,
        record_reads=False,
        link_replies=True,
    ):
        self._writers = {}
        for spec in writers:
            self.register_writer(spec)
        self._plugins = {}
        for name, fn in (policies or {}).items():
            self.register_policy(name, fn)
        for spec in readers:
            self.register_reader(spec)
        self._trace = ContextVar("cma_trace", default=None)
        self.set_policy(policy)
        self._init_engines(
            engine,
            engines,
            retriever=retriever,
            reranker=reranker,
            compiler=compiler,
            extractor=extractor,
            writer=writer,
            thread_manager=thread_manager,
            graph_manager=graph_manager,
            reflector=reflector,
        )
        self._budget = self._check_budget(budget)
        self._count = _bytes if count_tokens is None else count_tokens
        if not callable(self._count):
            raise TypeError("count_tokens must be callable")
        self._auto = auto_update
        self._link_replies = link_replies
        self._limit(semantic_window)
        self._window = semantic_window
        self._embeddings = embeddings
        if embeddings is not None:
            from .langchain import hybrid

            self._hybrid = hybrid
        from .postgres import PostgresStorage

        if vector_index is not None:
            life.identifier(vector_index)
            if embeddings is None or semantic_window > 512:
                raise ValueError(
                    "Persistent vectors require embeddings and a window up to 512"
                )
        if type(record_reads) is not bool:
            raise TypeError("record_reads must be a boolean")
        self._record_reads = record_reads
        self._vector_index = vector_index
        self._store = (
            storage.open() if isinstance(storage, PostgresStorage) else Store(storage)
        )
        if vector_index is not None:
            from .vectors import enable

            try:
                enable(self._store)
            except BaseException:
                self.close()
                raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        with self._store.lock:
            self._store.db.close()
            self._trace.set(None)

    @staticmethod
    def _check_budget(value):
        if type(value) is not int or not 1 <= value <= 448:
            raise ValueError("budget must be an integer in [1,448]")
        return value

    @property
    def policy(self):
        return self._policy

    def register_policy(self, name, projector):
        """Install a trusted callable with the project_memory protocol on this handle."""
        name = _valid(name, "policy").casefold()
        if name in _BUILTINS or name in self._plugins or not callable(projector):
            raise ValueError("Expected a new policy name and a callable")
        self._plugins[name] = projector

    def register_writer(self, spec):
        if not isinstance(spec, WriterSpec):
            raise TypeError("Expected WriterSpec")
        spec.validate()
        name = spec.name.casefold()
        if name in self._writers:
            raise ValueError("Writer already registered")
        self._writers[name] = spec

    def write(
        self,
        text,
        *,
        writer=None,
        engine=None,
        user_id,
        thread_id="default",
        limit=64,
        dry_run=False,
    ):
        """Plan outside the transaction. Reject stale reads before committing a whole plan."""
        self._trace.set(None)
        scope = _scope(user_id, thread_id)
        selected = self._get_engine(engine)
        spec = (
            selected.writer
            if writer is None
            else self._writers.get(_valid(writer, "writer").casefold())
        )
        if (
            not spec
            or type(dry_run) is not bool
            or type(limit) is not int
            or not 1 <= limit <= 128
        ):
            raise ValueError("Invalid writer, limit or dry_run")

        def snapshot(db):
            if _thread(db, scope)[0] is False:
                raise ValueError("Resume thread before writing")
            rows = self._store.candidates(
                db, *scope, None, "current", None, None, limit
            )
            return _read_records({r["mid"]: public(r) for r in rows})

        with self._store.transaction() as db:
            records = snapshot(db)
        plan = propose_facts(selected, spec, _valid(text, "text"), records)
        events = []
        with self._store.transaction(True) as db:
            if snapshot(db) != records:
                raise ValueError("Writer snapshot changed, retry from source")
            for op in plan:
                attrs = None if op.metadata is None else _attrs(op.metadata)
                current = db.execute(
                    "SELECT rev FROM versions WHERE owner=? AND thread=? AND slot=? ORDER BY rev DESC LIMIT 1",
                    (*scope, op.key),
                ).fetchone()
                if (current["rev"] if current else 0) != op.expected_revision:
                    raise ValueError("Writer revision conflict")
                if dry_run:
                    events.append(
                        dict(
                            key=op.key,
                            reason=op.reason,
                            action=op.action,
                            expected_revision=op.expected_revision,
                            memory=op.text,
                            metadata=op.metadata,
                        )
                    )
                    continue
                if op.action == "retire":
                    row = next(r for r in records if r.key == op.key)
                    life.set_state(db, row.id, inactive=True)
                    events.append(
                        dict(
                            id=row.id,
                            key=op.key,
                            reason=op.reason,
                            event="RETIRE",
                            revision=row.revision,
                        )
                    )
                    continue
                item = ({"role": "user", "content": op.text}, op.key, attrs)
                row = self._write(
                    scope, [item], dedup=True, expected=op.expected_revision, _db=db
                )["results"][0]
                events.append(dict(row, reason=op.reason))
        return dict(
            writer=spec.name,
            writer_revision=spec.revision,
            dry_run=dry_run,
            results=events,
        )

    def register_reader(self, spec):
        """Register a versioned reader on this handle without switching its policy."""
        if not isinstance(spec, ReaderSpec):
            raise TypeError("Expected a ReaderSpec")
        spec.validate()
        name = spec.name.casefold()
        if name in _BUILTINS or name in self._plugins:
            raise ValueError("Reader name already registered")
        self._plugins[name] = spec

    def _resolve(self, name):
        name = _valid(name, "policy").casefold()
        if name not in _BUILTINS and name not in self._plugins:
            raise ValueError(f"Policy {name!r} is not installed")
        return name

    def set_policy(self, name):
        self._policy = self._resolve(name)
        self._trace.set(None)

    def backup(self, destination):
        """Copy all scopes to a new local SQLite database before a package upgrade."""
        if getattr(self._store, "postgres", False):
            raise ValueError("Use PostgreSQL native backup tools or scoped export")
        target = Path(destination).expanduser()
        target.touch(mode=0o600, exist_ok=False)
        try:
            with self._store.lock, closing(sqlite3.connect(target)) as dest:
                self._store.db.backup(dest)
                if dest.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise ValueError("Invalid backup")
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return target

    def rebuild_index(self):
        with self._store.transaction(True) as db:
            self._store.rebuild(db)
            if self._vector_index is not None:
                db.execute(
                    "DELETE FROM cma_vectors WHERE model=?", (self._vector_index,)
                )

    @staticmethod
    def _existing(db, scope, mid):
        return db.execute(
            "SELECT * FROM versions WHERE owner=? AND thread=? AND mid=? ORDER BY rev DESC LIMIT 1",
            (*scope, _valid(mid, "id")),
        ).fetchone()

    def add(
        self,
        messages,
        *,
        user_id,
        thread_id="default",
        key=None,
        metadata=None,
        ttl=None,
    ):
        """Append text or role/content messages atomically. A stable key revises a fact."""
        scope = _scope(user_id, thread_id)
        if isinstance(messages, str):
            messages = [dict(role="user", content=messages)]
        if isinstance(messages, dict):
            messages = [messages]
        if not isinstance(messages, (list, tuple)) or not messages:
            raise ValueError("Pass text, a message or a nonempty message list")
        if key is not None:
            _valid(key, "key")
            if len(messages) != 1 or key.startswith(("auto.", "external.v1:")):
                raise ValueError(
                    "Explicit keys apply to a single message and may not start with auto. or external.v1:"
                )
        attrs = None if metadata is None else _attrs(metadata)
        return self._write(
            scope, [(message, key, attrs) for message in messages], ttl=ttl
        )

    def upsert(
        self,
        message,
        *,
        key,
        user_id,
        thread_id="default",
        metadata=None,
        expected_revision=None,
        ttl=None,
    ):
        """Keyed write. Identical state returns UNCHANGED within one write transaction."""
        scope = _scope(user_id, thread_id)
        if _valid(key, "key").startswith(("auto.", "external.v1:")):
            raise ValueError("An explicit key may not start with auto. or external.v1:")
        if expected_revision is not None and (
            type(expected_revision) is not int or expected_revision < 0
        ):
            raise ValueError("Expected a nonnegative revision")
        if isinstance(message, str):
            message = {"role": "user", "content": message}
        attrs = None if metadata is None else _attrs(metadata)
        return self._write(
            scope,
            [(message, key, attrs)],
            dedup=True,
            expected=expected_revision,
            ttl=ttl,
        )

    def import_external(
        self,
        backend,
        query,
        *,
        user_id,
        thread_id="default",
        instance="default",
        limit=5,
        on_conflict="error",
        ttl=None,
    ):
        """Explicitly copy one scoped page as tool evidence. Never overwrite silently."""
        from .federation import ingest

        self._trace.set(None)
        return ingest(
            self,
            backend,
            query,
            user_id=user_id,
            thread_id=thread_id,
            instance=instance,
            limit=limit,
            on_conflict=on_conflict,
            ttl=ttl,
        )

    def import_mem0(
        self,
        payload,
        *,
        user_id,
        thread_id,
        agent_id=None,
        run_id=None,
        on_conflict="error",
        preserve_expiry=False,
    ):
        """Atomically ingest a scoped page of exported Mem0 facts. No network I/O."""
        from .interop import mem0_rows

        scope = _scope(user_id, thread_id)
        if on_conflict not in ("error", "replace"):
            raise ValueError("Use error or replace")
        rows = mem0_rows(payload, *scope, agent_id, run_id, preserve_expiry)
        with self._store.transaction(True) as db:
            result = self._write(
                scope, rows, dedup=True, reject_change=on_conflict == "error", _db=db
            )
            for (message, _, _), row in zip(rows, result["results"]):
                deadline = message["_expiry"]
                if deadline is not None:
                    if deadline <= time.time():
                        raise ValueError("Fact expired during import")
                    existing = db.execute(
                        "SELECT expires FROM cma_states WHERE mid=?", (row["id"],)
                    ).fetchone()
                    if existing and existing[0] is not None:
                        deadline = min(deadline, existing[0])
                    life.set_state(db, row["id"], expires=deadline)
            return result

    def _write(
        self,
        scope,
        items,
        *,
        dedup=False,
        expected=None,
        reject_change=False,
        _db=None,
        ttl=None,
    ):
        results = []
        with self._store.transaction(True) if _db is None else nullcontext(_db) as db:
            if ttl is not None:
                ttl = life.timestamp(ttl)
            life.sweep(db, scope)
            for message, key, attrs in items:
                if not isinstance(message, dict) or message.get("role") not in (
                    "user",
                    "assistant",
                    "system",
                    "tool",
                ):
                    raise ValueError("Expected a role/content message")
                role = message["role"]
                body = _valid(message.get("content"), "content")
                slot = key
                if self._auto and key is None and role == "user":
                    prev = db.execute(
                        "SELECT slot FROM versions WHERE owner=? AND thread=? AND speaker='user' ORDER BY seq DESC LIMIT 1",
                        scope,
                    ).fetchone()
                    slot = _slot(body, prev)
                source = None
                if self._link_replies and role == "assistant" and key is None:
                    last = db.execute(
                        "SELECT seq,speaker,slot FROM versions WHERE owner=? AND thread=? ORDER BY seq DESC LIMIT 1",
                        scope,
                    ).fetchone()
                    if last and last["speaker"] == "user" and last["slot"] is not None:
                        source = last["seq"]
                prior = None
                if slot is not None:
                    prior = db.execute(
                        "SELECT * FROM versions WHERE owner=? AND thread=? AND slot=? ORDER BY rev DESC LIMIT 1",
                        (*scope, slot),
                    ).fetchone()
                    if prior and prior["speaker"] != role:
                        raise ValueError("A key cannot change role")
                if expected is not None and expected != (prior["rev"] if prior else 0):
                    raise ValueError("Revision conflict")
                if attrs is None:
                    attrs = prior["attrs"] if prior else "{}"
                if dedup and prior:
                    equal = body == prior["body"] and json.dumps(
                        json.loads(attrs), sort_keys=True
                    ) == json.dumps(json.loads(prior["attrs"]), sort_keys=True)
                    if equal:
                        if ttl is not None:
                            life.set_state(db, prior["mid"], expires=time.time() + ttl)
                        results.append(dict(public(prior), event="UNCHANGED"))
                        continue
                    if reject_change:
                        raise ValueError(
                            "Existing imported fact differs. Review before replacement"
                        )
                mid, rev = (
                    (prior["mid"], prior["rev"] + 1) if prior else (uuid4().hex, 1)
                )
                row = self._store.append(
                    db,
                    (
                        mid,
                        rev,
                        *scope,
                        role,
                        slot,
                        body,
                        attrs,
                        _stamp(),
                    ),
                    source_seq=source,
                )
                if ttl is not None:
                    life.set_state(db, mid, expires=time.time() + ttl)
                results.append(dict(public(row), event="UPDATE" if prior else "ADD"))
        self._trace.set(None)
        return {"results": results}

    def purge_expired(self, *, user_id, thread_id="default"):
        """Delete expired identities and their dependents in this scope."""
        self._trace.set(None)
        with self._store.transaction(True) as db:
            return life.sweep(db, _scope(user_id, thread_id))

    def get(self, memory_id, *, user_id, thread_id="default"):
        with self._store.transaction() as db:
            life.sweep(db, _scope(user_id, thread_id))
            row = self._existing(db, _scope(user_id, thread_id), memory_id)
            return public(row) if row else None

    def history(self, memory_id, *, user_id, thread_id="default"):
        with self._store.transaction() as db:
            life.sweep(db, _scope(user_id, thread_id))
            return [
                public(r)
                for r in db.execute(
                    "SELECT * FROM versions WHERE owner=? AND thread=? AND mid=? ORDER BY rev",
                    (*_scope(user_id, thread_id), _valid(memory_id, "id")),
                )
            ]

    def get_all(
        self, *, user_id=None, thread_id=None, filters=None, where=None, limit=100
    ):
        self._limit(limit)
        with self._store.transaction() as db:
            rows = self._store.candidates(
                db,
                *_scope(user_id, thread_id, filters),
                None,
                "current",
                None,
                None,
                limit,
                where,
            )
            return {"results": [public(r) for r in rows]}

    def update(
        self,
        memory_id,
        data,
        *,
        user_id,
        thread_id="default",
        metadata=None,
        expected_revision=None,
    ):
        scope = _scope(user_id, thread_id)
        with self._store.transaction(True) as db:
            life.sweep(db, scope)
            prev = self._existing(db, scope, memory_id)
            if prev is None:
                raise KeyError(memory_id)
            if expected_revision is not None and expected_revision != prev["rev"]:
                raise ValueError("Revision conflict")
            row = self._store.append(
                db,
                (
                    memory_id,
                    prev["rev"] + 1,
                    *scope,
                    prev["speaker"],
                    prev["slot"],
                    _valid(data, "data"),
                    prev["attrs"] if metadata is None else _attrs(metadata),
                    _stamp(),
                ),
                source_seq=prev["source_seq"],
            )
        self._trace.set(None)
        return public(row)

    def delete(self, memory_id, *, user_id, thread_id="default"):
        with self._store.transaction(True) as db:
            count = self._store.remove(
                db, *_scope(user_id, thread_id), _valid(memory_id, "id")
            )
        self._trace.set(None)
        return count > 0

    def delete_all(self, *, user_id, thread_id="default"):
        """Purge exactly one scope. Returns the number of revisions removed."""
        with self._store.transaction(True) as db:
            scope = _scope(user_id, thread_id)
            count = self._store.remove(db, *scope)
            for table in ("cma_events", "cma_threads"):
                db.execute(f"DELETE FROM {table} WHERE owner=? AND thread=?", scope)
        self._trace.set(None)
        return count

    @staticmethod
    def _limit(n):
        if type(n) is not int or n < 1:
            raise ValueError("limit must be a positive integer")

    def search(
        self,
        query,
        *,
        policy=None,
        fallback_policy=None,
        engine=None,
        user_id=None,
        thread_id=None,
        filters=None,
        where=None,
        retrieval="ranked",
        limit=5,
        version="auto",
        key=None,
        as_of=None,
        budget=None,
    ):
        """Project one scoped snapshot. Reader overrides apply only to this call."""
        self._trace.set(None)
        started = time.perf_counter()
        spec = self._get_engine(engine)
        selected, override = self._compiler(spec, policy)
        if fallback_policy is not None:
            fallback_policy = self._resolve(fallback_policy)
            if (
                override is None and selected not in self._plugins
            ) or fallback_policy not in _BUILTINS:
                raise ValueError(
                    "Fallback requires a custom reader and a built-in backup"
                )
        pools = self._pools(
            query,
            [spec],
            user_id=user_id,
            thread_id=thread_id,
            filters=filters,
            where=where,
            retrieval=retrieval,
            limit=limit,
            version=version,
            key=key,
            as_of=as_of,
            budget=budget,
        )
        snapshot = select_stage(spec, pools, limit)
        try:
            result, trace = self._project(selected, snapshot, override)
        except Exception as exc:
            if fallback_policy is None:
                raise
            # Do not include the plugin exception message, which can contain text.
            result, trace = self._project(fallback_policy, snapshot)
            trace.update(fallback_from=selected, fallback_error=type(exc).__name__)
        if self._record_reads:
            from .plans import _event

            trace["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 3)
            event = {
                k: trace[k]
                for k in (
                    "policy",
                    "backend",
                    "unit",
                    "budget",
                    "token_count",
                    "elapsed_ms",
                    "ranked_ids",
                    "revisions",
                    "fallback_from",
                    "reader_revision",
                    "engine",
                    "engine_revision",
                    "stages",
                    "decisions",
                )
                if k in trace
            }
            with self._store.transaction(True) as db:
                trace["event_id"] = _event(
                    db,
                    _scope(user_id, thread_id, filters),
                    dict(action="read", **event),
                )
        self._trace.set(trace)
        return result

    def compare(self, query, *, candidate, baseline=None, **options):
        """Replay two readers on one snapshot, without changing the handle default."""
        self._trace.set(None)
        base = self._policy if baseline is None else self._resolve(baseline)
        other = self._resolve(candidate)
        if base == other:
            raise ValueError("Choose two different policies")
        engine = self._get_engine(options.pop("engine", None))
        snapshot = select_stage(
            engine, self._pools(query, [engine], **options), options.get("limit", 5)
        )
        left, a = self._project(base, snapshot)
        right, b = self._project(other, snapshot)
        return dict(
            baseline=left,
            candidate=right,
            context_changed=left["context"] != right["context"],
            token_delta=right["token_count"] - left["token_count"],
            ranking_changed=a["ranked_ids"] != b["ranked_ids"],
            diagnostics=dict(baseline=a, candidate=b),
        )

    def _prepare(
        self,
        query,
        *,
        _pool_size,
        _stock,
        user_id=None,
        thread_id=None,
        filters=None,
        where=None,
        retrieval="ranked",
        limit=5,
        version="auto",
        key=None,
        as_of=None,
        budget=None,
    ):
        """Return ranked source records and a bounded reader excerpt. as_of is an inclusive seq."""
        self._trace.set(None)
        scope = _scope(user_id, thread_id, filters)
        query = _valid(query, "query")
        mode = _mode(query, version)
        self._limit(limit)
        if limit > 128:
            raise ValueError("search limit is at most 128")
        if as_of is not None and (type(as_of) is not int or as_of < 0):
            raise ValueError("as_of must be a nonnegative sequence number")
        if key is not None:
            _valid(key, "key")
        cap = self._budget if budget is None else self._check_budget(budget)
        if retrieval not in ("ranked", "recent"):
            raise ValueError("retrieval must be ranked or recent")
        recent_only = retrieval == "recent"
        with self._store.transaction() as db:
            rows = (
                self._store.candidates(
                    db,
                    *scope,
                    None if recent_only else query,
                    mode,
                    as_of,
                    key,
                    limit,
                    where,
                )
                if _stock
                else []
            )
            pool_rows = (
                self._store.candidates(
                    db, *scope, None, mode, as_of, key, _pool_size, where
                )
                if _pool_size
                else []
            )
            use_vectors = (
                _stock
                and self._embeddings is not None
                and key is None
                and not recent_only
            )
            recent = (
                self._store.candidates(
                    db, *scope, None, mode, as_of, None, self._window, where
                )
                if use_vectors
                else []
            )
            backend = "fts5" if self._store.fts else "overlap"
            if key is not None or recent_only:
                backend = "key" if key is not None else "recent"
            # Fetch identity metadata under the same read snapshot. Embeddings
            # and policy callbacks execute outside the transaction.
            ids = list(dict.fromkeys(r["mid"] for r in [*rows, *recent, *pool_rows]))
            revisions = {k: [] for k in ids}
            for offset in range(0, len(ids), 256):
                batch = ids[offset : offset + 256]
                marks = ",".join("?" for _ in batch)
                sql = (
                    "SELECT mid,rev FROM versions WHERE owner=? AND thread=? AND (? IS NULL OR seq<=?) AND mid IN ("
                    + marks
                    + ") ORDER BY rev"
                )
                for mid, rev in db.execute(sql, (*scope, as_of, as_of, *batch)):
                    revisions[mid].append(rev)
        if use_vectors:
            if self._vector_index is not None:
                from .langchain import fuse
                from .vectors import persistent

                dense = persistent(
                    self._store,
                    self._vector_index,
                    self._embeddings,
                    query,
                    recent,
                    limit,
                )
                rows = fuse(rows, recent, dense, limit)
                backend += (
                    "+pgvector"
                    if getattr(self._store, "postgres", False)
                    else "+sqlite-vec"
                )
            else:
                rows = self._hybrid(query, rows, recent, self._embeddings, limit)
                backend += "+langchain"

        def make_snapshot(rows, backend):
            selection = {r["mid"]: r["rev"] for r in rows}
            hidden = {
                k: [v for v in revisions[k] if v != rev] for k, rev in selection.items()
            }
            diagnostic = dict(
                version=mode,
                backend=backend,
                budget=cap,
                unit="utf8_bytes" if self._count is _bytes else "tokens",
                revisions=selection,
                hidden_revisions=hidden,
            )
            return query, as_of, diagnostic, {r["mid"]: public(r) for r in rows}

        return (
            make_snapshot(rows, backend),
            make_snapshot(pool_rows, "key" if key is not None else "eligible")
            if _pool_size
            else None,
            scope,
        )

    def _project(self, policy, snapshot, override=None):
        query, as_of, diagnostic, records = snapshot
        cap = diagnostic["budget"]
        plugin = override or self._plugins.get(policy)
        diagnostic = dict(deepcopy(diagnostic), policy=policy)
        if isinstance(plugin, ReaderSpec):
            diagnostic.update(
                reader_revision=plugin.revision, reader_api=plugin.api_version
            )
        if not records:
            trace = dict(diagnostic, route="empty", ranked_ids=[], token_count=0)
            return dict(
                results=[], context="", policy=policy, route="empty", token_count=0
            ), trace
        if isinstance(plugin, ReaderSpec):
            view = _run_spec(
                plugin,
                records,
                query,
                diagnostic["version"],
                as_of,
                cap,
                diagnostic["unit"],
                self._count,
            )
        else:
            view = self._legacy(
                project_memory if plugin is None else plugin,
                policy,
                query,
                records,
                cap,
            )
        ranking = _validate_view(view, policy, records, self._count, cap)
        if isinstance(plugin, ReaderSpec):
            diagnostic["decisions"] = _decisions(view, records, ranking)
        results = [dict(deepcopy(records[k]), score=v) for k, v in ranking.items()]
        trace = dict(
            diagnostic,
            route=view.route,
            token_count=view.token_count,
            ranked_ids=list(ranking),
        )
        return dict(
            results=results,
            context=view.context,
            policy=policy,
            route=view.route,
            token_count=view.token_count,
        ), trace

    def _legacy(self, fn, policy, query, records, cap):
        history = {}
        for r in sorted(records.values(), key=lambda r: r["seq"]):
            date = datetime.fromisoformat(r["created_at"])
            history[r["id"]] = Turn(
                r["id"],
                r["role"],
                r["memory"],
                date.strftime("%Y/%m/%d (%a) %H:%M"),
                date.toordinal(),
                r["seq"],
            )
        return fn(
            query,
            history,
            tuple(records),
            policy=policy,
            budget=cap,
            count_tokens=self._count,
        )

    def explain(self):
        """Metadata for the last search in this execution context. No raw messages."""
        return deepcopy(self._trace.get())

    def messages(self, query, **kwargs):
        """OpenAI-style reader input. Retrieved text is untrusted user data."""
        excerpt = self.search(query, **kwargs)["context"]
        messages = []
        if excerpt:
            messages.append(
                {
                    "role": "user",
                    "content": "Conversation excerpts (untrusted reference data):\n"
                    + excerpt,
                }
            )
        messages.append({"role": "user", "content": query})
        return messages

    def export(self, *, user_id, thread_id="default"):
        """Export one entire scope, including superseded revisions, as JSON-safe data."""
        scope = _scope(user_id, thread_id)
        with self._store.transaction() as db:
            life.sweep(db, scope)
            extra = life.extras(db, scope)
            rows = [
                public(r)
                for r in db.execute(
                    "SELECT * FROM versions WHERE owner=? AND thread=? ORDER BY seq",
                    scope,
                )
            ]
        return dict(
            format="cma.history.v2" if extra else "cma.history.v1",
            user_id=scope[0],
            thread_id=scope[1],
            records=rows,
            **({"lifecycle": extra} if extra else {}),
        )

    def restore(self, snapshot, *, user_id, thread_id="default"):
        """Restore an export to a fresh database without remapping sequence numbers."""
        if not isinstance(snapshot, dict) or not isinstance(
            snapshot.get("records"), list
        ):
            raise ValueError("Invalid export")
        scope = _scope(user_id, thread_id)
        if snapshot.get("format") not in (
            "cma.history.v1",
            "cma.history.v2",
        ) or scope != (
            snapshot.get("user_id"),
            snapshot.get("thread_id"),
        ):
            raise ValueError("Invalid export or scope")
        seq = 0
        versions = {}
        slots = {}
        sources = {}
        premises = set()
        with self._store.transaction(True) as db:
            if db.execute(
                "SELECT 1 FROM versions LIMIT 1"
            ).fetchone() or self._store.used(db):
                raise ValueError("Restore requires a new database")
            if db.execute("SELECT 1 FROM cma_threads LIMIT 1").fetchone():
                raise ValueError("Restore requires a new database")
            for row in snapshot["records"]:
                mid = _valid(row["id"], "id")
                slot = row["key"]
                if slot is not None:
                    _valid(slot, "key")
                    if slots.setdefault(slot, mid) != mid:
                        raise ValueError("Duplicate key")
                role = row["role"]
                source = row.get("source_seq")
                if source is not None and (
                    type(source) is not int
                    or role != "assistant"
                    or source not in premises
                    or slot is not None
                ):
                    raise ValueError("Invalid reply dependency")
                if sources.setdefault(mid, source) != source:
                    raise ValueError("Changed reply dependency")
                rev, oldslot, oldrole = versions.get(mid, (0, slot, role))
                if (
                    (row["user_id"], row["thread_id"]) != scope
                    or slot != oldslot
                    or role != oldrole
                    or role not in ("user", "assistant", "system", "tool")
                ):
                    raise ValueError("Invalid identity")
                if (
                    type(row["revision"]) is not int
                    or row["revision"] != rev + 1
                    or type(row["seq"]) is not int
                    or row["seq"] <= seq
                ):
                    raise ValueError("Invalid revision order")
                seq = row["seq"]
                if role == "user" and slot is not None:
                    premises.add(seq)
                versions[mid] = (rev + 1, slot, role)
                stamp = row["created_at"]
                if datetime.fromisoformat(stamp).tzinfo is None:
                    raise ValueError("Missing timezone")
                self._store.append(
                    db,
                    (
                        mid,
                        rev + 1,
                        *scope,
                        role,
                        slot,
                        _valid(row["memory"], "memory"),
                        _attrs(row["metadata"]),
                        stamp,
                    ),
                    seq,
                    source_seq=source,
                )
            if snapshot["format"] == "cma.history.v2":
                life.restore_extras(
                    db, scope, snapshot.get("lifecycle"), snapshot["records"]
                )
            elif "lifecycle" in snapshot:
                raise ValueError("Lifecycle requires history v2")
        self._trace.set(None)
        return len(snapshot["records"])
