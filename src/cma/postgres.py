"""Optional PostgreSQL provider. All record and index writes share a database transaction."""

from __future__ import annotations

import re
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field

from . import lifecycle as life
from ._store import Store, indexed


@dataclass(frozen=True)
class PostgresStorage:
    dsn: str = field(repr=False)
    schema: str = "opencma"

    def open(self):
        return PostgresStore(self)


class Row(tuple):
    """The same positional and named column interface as sqlite3.Row."""

    def __getitem__(self, key):
        return super().__getitem__(self.columns[key] if isinstance(key, str) else key)


def _rows(cursor):
    columns = {c.name: i for i, c in enumerate(cursor.description or ())}

    def build(values):
        row = Row(values)
        row.columns = columns
        return row

    return build


class _Session:
    postgres = True

    def __init__(self, conn):
        self.conn = conn

    def close(self):
        self.conn.close()

    def execute(self, sql, params=None):
        # SQL here is internal. Values always travel separately as bound parameters.
        if params is None:
            return self.conn.execute(sql)
        if isinstance(params, dict):
            sql = re.sub(r":([A-Za-z]+)", r"%(\1)s", sql)
            sql = sql.replace("%(stop)s IS NULL", "CAST(%(stop)s AS bigint) IS NULL")
        else:
            sql = sql.replace("? IS NULL", "CAST(? AS bigint) IS NULL").replace(
                "?", "%s"
            )
        return self.conn.execute(sql, params)


class PostgresStore(Store):
    postgres = True
    fts = False

    def __init__(self, config):
        import psycopg
        from psycopg import sql

        if (
            not isinstance(config.schema, str)
            or not re.fullmatch("[a-z][a-z0-9_]{0,47}", config.schema)
            or config.schema in ("public", "information_schema")
            or config.schema.startswith("pg_")
        ):
            raise ValueError("Choose a dedicated application schema")
        self.lock = threading.RLock()
        self.db = _Session(
            psycopg.connect(
                config.dsn, autocommit=True, row_factory=_rows, connect_timeout=10
            )
        )
        schema = sql.Identifier(config.schema)
        try:
            self.db.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(schema))
            self.db.execute(sql.SQL("SET search_path TO {}").format(schema))
            with self.transaction(True) as db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS cma_config(id INTEGER PRIMARY KEY, schema_version INTEGER NOT NULL, last_seq BIGINT NOT NULL)"
                )
                db.execute(
                    "INSERT INTO cma_config VALUES(1,4,0) ON CONFLICT DO NOTHING"
                )
                if (
                    db.execute(
                        "SELECT schema_version FROM cma_config WHERE id=1"
                    ).fetchone()[0]
                    != 4
                ):
                    raise ValueError("Unsupported PostgreSQL schema")
                db.execute("""CREATE TABLE IF NOT EXISTS versions(
                 seq BIGINT PRIMARY KEY, mid TEXT NOT NULL, rev INTEGER NOT NULL CHECK(rev>0),
                 owner TEXT NOT NULL, thread TEXT NOT NULL, speaker TEXT NOT NULL,
                 slot TEXT, body TEXT NOT NULL, attrs TEXT NOT NULL, stamp TEXT NOT NULL,
                 source_seq BIGINT, UNIQUE(mid,rev))""")
                db.execute(
                    "CREATE INDEX IF NOT EXISTS scope ON versions(owner,thread,seq)"
                )
                db.execute(
                    "CREATE INDEX IF NOT EXISTS slots ON versions(owner,thread,slot,rev)"
                )
                db.execute("CREATE INDEX IF NOT EXISTS replies ON versions(source_seq)")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS lex(rowid BIGINT PRIMARY KEY, content TEXT NOT NULL)"
                )
                for stmt in life.TABLES:
                    db.execute(
                        stmt.replace(" BLOB", " TEXT")
                        .replace(" REAL", " DOUBLE PRECISION")
                        .replace(" INTEGER", " BIGINT")
                    )
                db.execute("""CREATE OR REPLACE FUNCTION cma_matches(doc text, expected text) RETURNS boolean
                LANGUAGE SQL IMMUTABLE AS $$
                SELECT NOT EXISTS(SELECT 1 FROM json_each(expected::json) e WHERE
                    CASE WHEN json_typeof(e.value)='string' THEN
                    (doc::jsonb->e.key) IS DISTINCT FROM e.value::jsonb
                    ELSE (doc::json->e.key)::text IS DISTINCT FROM e.value::text END)
                $$""")
        except BaseException:
            self.db.close()
            raise

    @contextmanager
    def transaction(self, write=False):
        # One serialized transaction stream per schema, including expiry on reads.
        with self.lock, self.db.conn.transaction():
            self.db.execute("SELECT pg_advisory_xact_lock(hashtext(current_schema()))")
            yield self.db

    def append(self, db, values, seq=None, source_seq=None):
        if seq is None:
            seq = db.execute(
                "UPDATE cma_config SET last_seq=last_seq+1 WHERE id=1 RETURNING last_seq"
            ).fetchone()[0]
        else:
            db.execute(
                "UPDATE cma_config SET last_seq=greatest(last_seq,?) WHERE id=1", (seq,)
            )
        row = db.execute(
            "INSERT INTO versions VALUES(?,?,?,?,?,?,?,?,?,?,?) RETURNING *",
            (seq, *values, source_seq),
        ).fetchone()
        db.execute("INSERT INTO lex VALUES(?,?)", (seq, indexed(row)))
        return row

    def rebuild(self, db):
        db.execute("DELETE FROM lex")
        for row in db.execute("SELECT * FROM versions"):
            db.execute("INSERT INTO lex VALUES(?,?)", (row["seq"], indexed(row)))

    def used(self, db):
        return (
            db.execute("SELECT last_seq FROM cma_config WHERE id=1").fetchone()[0] > 0
        )
