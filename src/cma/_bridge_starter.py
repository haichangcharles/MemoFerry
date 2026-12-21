"""Standalone bridge v1. No OpenCMA import or install required."""

import sqlite3
from contextlib import closing
from uuid import uuid4


def handle(request):
    # Only the current user's current thread is mounted here.
    with closing(sqlite3.connect("/data/notes.sqlite3")) as db:
        db.execute("CREATE TABLE IF NOT EXISTS notes (id TEXT PRIMARY KEY, body TEXT)")
        if request["op"] == "add":
            key = uuid4().hex
            db.execute("INSERT INTO notes VALUES (?,?)", (key, request["text"]))
            db.commit()
            return [{"id": key}]
        return [
            {"id": key, "memory": text}
            for key, text in db.execute(
                "SELECT id, body FROM notes WHERE instr(lower(body), lower(?)) "
                "ORDER BY rowid DESC LIMIT ?",
                (request["query"], request["limit"]),
            )
        ]
