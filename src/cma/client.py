"""Local memory with a durable source of truth and replaceable read policies."""

import json
import re
import sqlite3
from contextlib import closing
from contextvars import ContextVar
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from ._store import Store, public
from .memory import MemoryView, project_memory
from .pipeline import Turn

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


class Memory:
    """A local SQLite store. Each operation is confined to one user and thread."""

    def __init__(
        self,
        storage="~/.cma/memory.sqlite3",
        *,
        policy="r33",
        budget=448,
        count_tokens=None,
        policies=None,
        auto_update=True,
        embeddings=None,
        semantic_window=64,
        link_replies=True,
    ):
        self._plugins = {}
        for name, fn in (policies or {}).items():
            self.register_policy(name, fn)
        self._trace = ContextVar("cma_trace", default=None)
        self.set_policy(policy)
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
        self._store = Store(storage)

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

    def set_policy(self, name):
        name = _valid(name, "policy").casefold()
        if name not in _BUILTINS and name not in self._plugins:
            raise ValueError(f"Policy {name!r} is not installed")
        self._policy = name
        self._trace.set(None)

    def backup(self, destination):
        """Copy all scopes to a new local SQLite database before a package upgrade."""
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

    @staticmethod
    def _existing(db, scope, mid):
        return db.execute(
            "SELECT * FROM versions WHERE owner=? AND thread=? AND mid=? ORDER BY rev DESC LIMIT 1",
            (*scope, _valid(mid, "id")),
        ).fetchone()

    def add(self, messages, *, user_id, thread_id="default", key=None, metadata=None):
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
            if len(messages) != 1 or key.startswith("auto."):
                raise ValueError(
                    "Explicit keys apply to a single message and may not start with auto."
                )
        attrs = _attrs({} if metadata is None else metadata)
        results = []
        with self._store.transaction(True) as db:
            for message in messages:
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
                        attrs if metadata is not None or not prior else prior["attrs"],
                        _stamp(),
                    ),
                    source_seq=source,
                )
                results.append(dict(public(row), event="UPDATE" if prior else "ADD"))
        self._trace.set(None)
        return {"results": results}

    def get(self, memory_id, *, user_id, thread_id="default"):
        with self._store.transaction() as db:
            row = self._existing(db, _scope(user_id, thread_id), memory_id)
            return public(row) if row else None

    def history(self, memory_id, *, user_id, thread_id="default"):
        with self._store.transaction() as db:
            return [
                public(r)
                for r in db.execute(
                    "SELECT * FROM versions WHERE owner=? AND thread=? AND mid=? ORDER BY rev",
                    (*_scope(user_id, thread_id), _valid(memory_id, "id")),
                )
            ]

    def get_all(self, *, user_id=None, thread_id=None, filters=None, limit=100):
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
            count = self._store.remove(db, *_scope(user_id, thread_id))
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
        user_id=None,
        thread_id=None,
        filters=None,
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
        policy = self._policy
        with self._store.transaction() as db:
            rows = self._store.candidates(db, *scope, query, mode, as_of, key, limit)
            use_vectors = self._embeddings is not None and key is None
            recent = (
                self._store.candidates(
                    db, *scope, None, mode, as_of, None, self._window
                )
                if use_vectors
                else []
            )
            backend = "fts5" if self._store.fts else "overlap"
            # Fetch identity metadata under the same read snapshot. Embeddings
            # and policy callbacks execute outside the transaction.
            ids = list(dict.fromkeys(r["mid"] for r in [*rows, *recent]))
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
            rows = self._hybrid(query, rows, recent, self._embeddings, limit)
            backend += "+langchain"
        selection = {r["mid"]: r["rev"] for r in rows}
        hidden = {
            k: [v for v in revisions[k] if v != rev] for k, rev in selection.items()
        }
        diagnostic = dict(
            policy=policy,
            version=mode,
            backend=backend,
            budget=cap,
            unit="utf8_bytes" if self._count is _bytes else "tokens",
            revisions=selection,
            hidden_revisions=hidden,
        )
        if not rows:
            self._trace.set(
                dict(diagnostic, route="empty", ranked_ids=[], token_count=0)
            )
            return dict(
                results=[], context="", policy=policy, route="empty", token_count=0
            )
        records = {r["mid"]: public(r) for r in rows}
        history = {}
        for r in sorted(rows, key=lambda r: r["seq"]):
            date = datetime.fromisoformat(r["stamp"])
            history[r["mid"]] = Turn(
                r["mid"],
                r["speaker"],
                r["body"],
                date.strftime("%Y/%m/%d (%a) %H:%M"),
                date.toordinal(),
                r["seq"],
            )
        fn = self._plugins.get(policy, project_memory)
        view = fn(
            query,
            history,
            tuple(records),
            policy=policy,
            budget=cap,
            count_tokens=self._count,
        )
        if not isinstance(view, MemoryView) or view.policy != policy:
            raise ValueError(
                "Projector must return a MemoryView for the selected policy"
            )
        n = self._count(view.context)
        if type(n) is not int or n != view.token_count or not 0 <= n <= cap:
            raise ValueError("Invalid projector budget")
        ranking = dict(view.ranking)
        if len(ranking) != len(view.ranking) or ranking.keys() - records.keys():
            raise ValueError("Projector returned invalid IDs")
        results = [dict(records[k], score=v) for k, v in view.ranking]
        self._trace.set(
            dict(diagnostic, route=view.route, token_count=n, ranked_ids=list(ranking))
        )
        return dict(
            results=results,
            context=view.context,
            policy=policy,
            route=view.route,
            token_count=n,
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
            rows = [
                public(r)
                for r in db.execute(
                    "SELECT * FROM versions WHERE owner=? AND thread=? ORDER BY seq",
                    scope,
                )
            ]
        return dict(
            format="cma.history.v1", user_id=scope[0], thread_id=scope[1], records=rows
        )

    def restore(self, snapshot, *, user_id, thread_id="default"):
        """Restore an export to a fresh database without remapping sequence numbers."""
        if not isinstance(snapshot, dict) or not isinstance(
            snapshot.get("records"), list
        ):
            raise ValueError("Invalid export")
        scope = _scope(user_id, thread_id)
        if snapshot.get("format") != "cma.history.v1" or scope != (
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
            if (
                db.execute("SELECT 1 FROM versions LIMIT 1").fetchone()
                or db.execute(
                    "SELECT 1 FROM sqlite_sequence WHERE name='versions' AND seq>0"
                ).fetchone()
            ):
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
        self._trace.set(None)
        return len(snapshot["records"])
