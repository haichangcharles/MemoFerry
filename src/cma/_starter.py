"""Small provider example. The scaffolder copies this file into an independent project."""

import sqlite3
import threading
from uuid import uuid4

from cma import ProviderSpec


class Store:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS facts (id TEXT PRIMARY KEY, owner TEXT, thread TEXT, body TEXT)"
        )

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
                "SELECT id,body FROM facts WHERE owner=? AND thread=? "
                "AND instr(lower(body),lower(?))>0 ORDER BY rowid DESC LIMIT ?",
                (user_id, thread_id, query, limit),
            ).fetchall()
        return {
            "results": [
                dict(id=key, memory=text, user_id=user_id, thread_id=thread_id)
                for key, text in rows
            ]
        }

    def search(self, query, *, user_id, thread_id, limit):
        return self._read(query, user_id, thread_id, limit)

    def get_all(self, *, user_id, thread_id, limit):
        return self._read("", user_id, thread_id, limit)

    def close(self):
        self.db.close()


PROVIDER = ProviderSpec("example", Store, "1", ("search", "add", "get_all"))
