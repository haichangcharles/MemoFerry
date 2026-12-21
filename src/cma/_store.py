"""Versioned source records and a disposable full-text index."""

import json
import re
import sqlite3
import threading
import time
import unicodedata
from contextlib import contextmanager
from pathlib import Path

import Stemmer

from . import lifecycle as life

APP_ID = 0x434D4131
SCHEMA = 3
_CJK = re.compile(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]+")
_WORD = re.compile(r"[^\W_]+")
_STOP = set(
    "a an the i my me is are was were am what how which do did does it you can of in to for now currently original originally previous previously first earlier".split()
)
_LOCAL = threading.local()


def terms(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    out = []
    for group in _CJK.findall(text):
        out.extend(group[i : i + 2] for i in range(len(group) - 1))
        out.extend(c for c in group if c not in "是了我的呢吗有个想要么什在")
    words = [w for w in _WORD.findall(_CJK.sub(" ", text)) if w not in _STOP]
    if not hasattr(_LOCAL, "stemmer"):
        _LOCAL.stemmer = Stemmer.Stemmer("english")
    return out + _LOCAL.stemmer.stemWords(words)


def indexed(row):
    key = row["slot"] or ""
    if key.startswith("auto.color."):
        key += " 颜色 色彩 选择 喜欢 color colour"
    return " ".join(terms(key + " " + row["body"]))


def _matches(encoded, where):
    attrs = json.loads(encoded)
    return all(
        key in attrs and type(attrs[key]) is type(value) and attrs[key] == value
        for key, value in json.loads(where).items()
    )


def public(row):
    return dict(
        id=row["mid"],
        revision=row["rev"],
        seq=row["seq"],
        memory=row["body"],
        user_id=row["owner"],
        thread_id=row["thread"],
        role=row["speaker"],
        key=row["slot"],
        metadata=json.loads(row["attrs"]),
        created_at=row["stamp"],
        source_seq=row["source_seq"],
    )


# Schema 1 stores the transcript, 2 adds search, and 3 links replies to their premise.
CREATE = """CREATE TABLE versions(
 seq INTEGER PRIMARY KEY AUTOINCREMENT,
 mid TEXT NOT NULL, rev INTEGER NOT NULL CHECK(rev>0),
 owner TEXT NOT NULL, thread TEXT NOT NULL, speaker TEXT NOT NULL,
 slot TEXT, body TEXT NOT NULL, attrs TEXT NOT NULL, stamp TEXT NOT NULL,
 UNIQUE(mid,rev))"""


class Store:
    def __init__(self, storage):
        if storage != ":memory:":
            path = Path(storage).expanduser()
            if path.is_dir():
                path = path / "memory.sqlite3"
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            storage = str(path)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(
            storage, isolation_level=None, timeout=10, check_same_thread=False
        )
        self.db.row_factory = sqlite3.Row
        self.db.create_function("cma_matches", 2, _matches, deterministic=True)
        try:
            with self.transaction(True) as db:
                db.execute("PRAGMA secure_delete=ON")
                version = db.execute("PRAGMA user_version").fetchone()[0]
                aid = db.execute("PRAGMA application_id").fetchone()[0]
                tables = {x[0] for x in db.execute("SELECT name FROM sqlite_master")}
                if not version and not tables and not aid:
                    db.execute(CREATE)
                    db.execute(f"PRAGMA application_id={APP_ID}")
                    db.execute("PRAGMA user_version=1")
                elif (
                    aid != APP_ID
                    or version not in (1, 2, SCHEMA, life.MANAGED_SCHEMA)
                    or "versions" not in tables
                ):
                    raise ValueError("Unrecognized or newer memory database")
                db.execute(
                    "CREATE INDEX IF NOT EXISTS scope ON versions(owner,thread,seq)"
                )
                db.execute(
                    "CREATE INDEX IF NOT EXISTS slots ON versions(owner,thread,slot,rev)"
                )
                if version < 3:
                    db.execute("ALTER TABLE versions ADD COLUMN source_seq INTEGER")
                db.execute("CREATE INDEX IF NOT EXISTS replies ON versions(source_seq)")
                if version == life.MANAGED_SCHEMA and not {
                    "cma_states",
                    "cma_threads",
                    "cma_edges",
                    "cma_events",
                    "cma_vectors",
                }.issubset(tables):
                    raise ValueError("Managed database is missing required tables")
                for statement in life.TABLES:
                    db.execute(statement)
                if version < SCHEMA or "lex" not in tables:
                    self.rebuild(db)
                else:
                    self.fts = (
                        db.execute("SELECT sql FROM sqlite_master WHERE name='lex'")
                        .fetchone()[0]
                        .lower()
                        .startswith("create virtual")
                    )
                    if self.fts:
                        db.execute("SELECT rowid FROM lex LIMIT 0")
        except BaseException:
            self.db.close()
            raise

    @contextmanager
    def transaction(self, write=False):
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield self.db
                self.db.commit()
            except BaseException:
                self.db.rollback()
                raise

    @staticmethod
    def used(db):
        return db.execute(
            "SELECT 1 FROM sqlite_sequence WHERE name='versions' AND seq>0"
        ).fetchone()

    def rebuild(self, db):
        db.execute("DROP TABLE IF EXISTS lex")
        try:
            db.execute("CREATE VIRTUAL TABLE lex USING fts5(content)")
            fts = True
        except sqlite3.OperationalError as exc:
            if "no such module: fts5" not in str(exc).lower():
                raise
            db.execute("CREATE TABLE lex(content TEXT NOT NULL)")
            fts = False
        db.executemany(
            "INSERT INTO lex(rowid,content) VALUES(?,?)",
            ((r["seq"], indexed(r)) for r in db.execute("SELECT * FROM versions")),
        )
        if db.execute("PRAGMA user_version").fetchone()[0] < SCHEMA:
            db.execute(f"PRAGMA user_version={SCHEMA}")
        self.fts = fts

    @staticmethod
    def append(db, values, seq=None, source_seq=None):
        cur = db.execute(
            "INSERT INTO versions VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (seq, *values, source_seq),
        )
        row = db.execute(
            "SELECT * FROM versions WHERE seq=?", (cur.lastrowid,)
        ).fetchone()
        db.execute(
            "INSERT INTO lex(rowid,content) VALUES(?,?)", (row["seq"], indexed(row))
        )
        return row

    @staticmethod
    def remove(db, owner, thread, mid=None):
        return life.erase(db, (owner, thread), mid)

    def candidates(self, db, owner, thread, query, mode, as_of, key, limit, where=None):
        # Choose a revision before matching. A query about an obsolete value
        # must never pull that value back into the reader by lexical similarity.
        life.sweep(db, (owner, thread))
        conditions = ["v.owner=:owner", "v.thread=:thread", life.live_condition()]
        params = dict(
            owner=owner, thread=thread, stop=as_of, key=key, cap=limit, now=time.time()
        )
        if where is not None:
            if (
                not isinstance(where, dict)
                or not where
                or any(
                    not isinstance(k, str)
                    or not k
                    or type(v) not in (str, float, int, bool, type(None))
                    for k, v in where.items()
                )
            ):
                raise ValueError(
                    "where requires nonempty metadata keys and JSON scalars"
                )
            params["attrs"] = json.dumps(where, allow_nan=False)
            conditions.append("cma_matches(v.attrs,:attrs)")
        if as_of is not None:
            conditions.append("v.seq<=:stop")
        if key is not None:
            conditions.append("v.slot=:key")
        latest = "(SELECT max(w.rev) FROM versions w WHERE w.mid=v.mid AND (:stop IS NULL OR w.seq<=:stop))"
        rev = {"current": latest, "original": "1", "previous": latest + "-1"}[mode]
        conditions.append("v.rev=" + rev)
        # An assistant acknowledgement may restate a decision verbatim. Its
        # premise must be active in the same snapshot, including for as_of.
        parent_rev = rev.replace("v.mid", "parent.mid")
        conditions.append(
            "(v.source_seq IS NULL OR EXISTS (SELECT 1 FROM versions parent "
            "WHERE parent.seq=v.source_seq AND parent.owner=v.owner AND parent.thread=v.thread AND NOT EXISTS (SELECT 1 FROM cma_states t WHERE t.mid=parent.mid AND (t.inactive=1 OR t.expires<=:now)) AND parent.rev="
            + parent_rev
            + (" AND cma_matches(parent.attrs,:attrs)" if where is not None else "")
            + "))"
        )
        tokens = list(dict.fromkeys(terms(query)))[:64] if query else []
        if not tokens and query and key is None:
            return []
        if key is not None or query is None:
            return db.execute(
                "SELECT v.* FROM versions v WHERE "
                + " AND ".join(conditions)
                + " ORDER BY v.seq DESC LIMIT :cap",
                params,
            ).fetchall()
        sql = (
            "SELECT v.*,lex.content FROM lex JOIN versions v ON v.seq=lex.rowid WHERE "
            + " AND ".join(conditions)
        )
        if self.fts:
            params["q"] = " OR ".join('"' + t.replace('"', '""') + '"' for t in tokens)
            return db.execute(
                sql + " AND lex MATCH :q ORDER BY bm25(lex),v.seq DESC LIMIT :cap",
                params,
            ).fetchall()
        hits = []
        for row in db.execute(sql, params):
            n = len(set(tokens).intersection(row["content"].split()))
            if n:
                hits.append((n, row["seq"], row))
        return [row for _, _, row in sorted(hits, reverse=True)[:limit]]
