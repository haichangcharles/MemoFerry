"""Otter. Rank literal and token matches in one SQLite namespace."""

import re
import sqlite3
import threading
import unicodedata
from uuid import uuid4

from cma import ProviderSpec


def normalize(text):
    return unicodedata.normalize("NFKC", text).casefold()


def overlap(query, body):
    q = normalize(query)
    doc = normalize(body)
    if q in doc:
        return 2.0
    terms = set(re.findall(r"\w+", q))
    return len(terms.intersection(re.findall(r"\w+", doc))) / max(len(terms), 1)


class Store:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        self.db.create_function("overlap", 2, overlap, deterministic=True)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS facts (id TEXT PRIMARY KEY, owner TEXT, thread TEXT, body TEXT)"
        )

        self.db.execute(
            "CREATE TABLE IF NOT EXISTS replacements (older TEXT PRIMARY KEY, newer TEXT NOT NULL)"
        )

    def supersede(self, older, newer, *, user_id, thread_id):
        """The caller explicitly confirms a correction within one thread."""
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            rows = self.db.execute(
                "SELECT id FROM facts WHERE owner=? AND thread=? AND id IN (?,?) ORDER BY rowid",
                (user_id, thread_id, older, newer),
            ).fetchall()
            if rows != [(older,), (newer,)]:
                raise ValueError("Expected two scoped records in causal order")
            self.db.execute("INSERT INTO replacements VALUES (?,?)", (older, newer))

    def add(self, text, *, user_id, thread_id):
        key = uuid4().hex
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO facts VALUES (?,?,?,?)", (key, user_id, thread_id, text)
            )
        return {"results": [{"id": key, "event": "ADD"}]}

    def _read(self, query, user_id, thread_id, limit):
        with self.lock:
            rows = self.db.execute(
                "SELECT id,body,overlap(?,body) AS weight, "
                "EXISTS(SELECT 1 FROM replacements WHERE older=id),"
                "(SELECT group_concat(older) FROM replacements WHERE newer=id) "
                "FROM facts WHERE owner=? AND thread=? "
                "AND weight>0 ORDER BY weight DESC,rowid DESC LIMIT ?",
                (query, user_id, thread_id, limit),
            ).fetchall()
        return {
            "results": [
                dict(
                    id=key,
                    memory=text,
                    score=score,
                    inactive=bool(inactive),
                    supersedes=sources.split(",") if sources else [],
                    user_id=user_id,
                    thread_id=thread_id,
                )
                for key, text, score, inactive, sources in rows
            ]
        }

    def search(self, query, *, user_id, thread_id, limit):
        return self._read(query, user_id, thread_id, limit)

    def get_all(self, *, user_id, thread_id, limit):
        return self._read("", user_id, thread_id, limit)

    def close(self):
        self.db.close()


PROVIDER = ProviderSpec("otter", Store, "2", ("search", "add", "get_all"))
