"""Thin synchronous adapters. Applications own native clients and their storage."""

from __future__ import annotations

import base64
import inspect
import json
import math
from importlib.metadata import version
from uuid import uuid4

from .client import Memory, _valid
from .engines import Component
from .lifecycle import identifier


def _scope(user, thread):
    scope = identifier(user), identifier(thread)
    if any(v.strip() != v or v == "*" for v in scope):
        raise ValueError("Expected canonical user and thread identifiers")
    return scope


def _check_limit(n):
    if type(n) is not int or not 1 <= n <= 128:
        raise ValueError("Native page limit must be in [1,128]")


def _check_client(client, methods):
    for name in methods:
        method = getattr(client, name, None)
        if not callable(method) or inspect.iscoroutinefunction(method):
            raise TypeError(f"Expected a synchronous client implementing {name}")


class Mem0Engine:
    """Use the official local Python client's filters, scores and write semantics."""

    name = "mem0"

    def __init__(self, client):
        _check_client(client, ("add", "get_all", "search"))
        self.client = client

    @staticmethod
    def _filters(user_id, thread_id):
        user, thread = _scope(user_id, thread_id)
        return dict(user_id=user, run_id=thread)

    def add(self, text, *, user_id, thread_id="default", infer=False):
        if type(infer) is not bool:
            raise TypeError("infer must be a boolean")
        return self.client.add(
            _valid(text, "text"), **self._filters(user_id, thread_id), infer=infer
        )

    def _read(self, query, user, thread, limit):
        _check_limit(limit)
        scope = self._filters(user, thread)
        options = dict(filters=scope.copy(), top_k=limit)
        page = (
            self.client.get_all(**options)
            if query is None
            else self.client.search(query, **options)
        )
        rows = page.get("results") if isinstance(page, dict) else None
        if not isinstance(rows, list) or len(rows) > limit:
            raise ValueError("Unexpected Mem0 page")
        seen = set()
        for row in rows:
            if (
                not isinstance(row, dict)
                or any(row.get(k) != v for k, v in scope.items())
                or row.get("agent_id") is not None
                or row.get("thread_id", thread) != thread
            ):
                raise PermissionError("Mem0 returned an unverified scope")
            mid = identifier(row.get("id"))
            _valid(row.get("memory"), "memory")
            if mid in seen:
                raise ValueError("Duplicate Mem0 ID")
            seen.add(mid)
            if query is not None:
                score = row.get("score")
                if type(score) not in (int, float) or not math.isfinite(score):
                    raise ValueError("Expected a finite Mem0 score")
        return dict(results=rows)

    def search(self, query, *, user_id, thread_id="default", limit=5):
        return self._read(_valid(query, "query"), user_id, thread_id, limit)

    def get_all(self, *, user_id, thread_id="default", limit=64):
        return self._read(None, user_id, thread_id, limit)


class LangGraphEngine:
    """Use a separate exact Store namespace per (user,thread)."""

    name = "langgraph"

    def __init__(self, client):
        _check_client(client, ("put", "search"))
        self.client = client

    @staticmethod
    def _namespace(user, thread):
        def encode(s):
            return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")

        return ("opencma-v1", *(encode(s) for s in _scope(user, thread)))

    def add(self, text, *, user_id, thread_id="default"):
        mid = uuid4().hex
        self.client.put(
            self._namespace(user_id, thread_id), mid, {"memory": _valid(text, "text")}
        )
        return dict(results=[dict(id=mid, memory=text, event="ADD")])

    def _read(self, query, user, thread, limit):
        _check_limit(limit)
        ns = self._namespace(user, thread)
        rows = []
        seen = set()
        for hit in self.client.search(ns, query=query, limit=limit):
            if tuple(hit.namespace) != ns:
                raise PermissionError("Store returned a different namespace")
            mid = identifier(hit.key)
            if len(rows) >= limit or mid in seen:
                raise ValueError("Unexpected Store page")
            seen.add(mid)
            item = dict(
                id=mid,
                memory=_valid(hit.value.get("memory"), "memory"),
                user_id=user,
                thread_id=thread,
            )
            if hit.score is not None:
                score = float(hit.score)
                if not math.isfinite(score):
                    raise ValueError("Expected a finite Store score")
                item["score"] = score
            rows.append(item)
        return dict(results=rows)

    def search(self, query, *, user_id, thread_id="default", limit=5):
        return self._read(_valid(query, "query"), user_id, thread_id, limit)

    def get_all(self, *, user_id, thread_id="default", limit=64):
        return self._read(None, user_id, thread_id, limit)


def open_engine(name="cma", *, client=None, **options):
    """Select an isolated native backend or a managed Memory instance."""
    if name == "cma" and client is None:
        return Memory(**options)
    if options:
        raise TypeError("Configure native clients explicitly")
    if name in ("hindsight", "everos", "memcog"):
        from .backends import EverOSEngine, HindsightEngine, MemCogClient

        if name == "hindsight":
            return HindsightEngine(client)
        if name == "everos":
            return EverOSEngine(client)
        if not isinstance(client, MemCogClient):
            raise TypeError("Use a pinned MemCogClient")
        return client
    if name == "mem0":
        return Mem0Engine(client)
    if name == "langgraph":
        return LangGraphEngine(client)
    raise ValueError(
        "Expected cma, mem0, langgraph, hindsight, everos or memcog with appropriate options"
    )


def mem0_retriever(client, *, top_k=64):
    """Rank the intersection of live Mem0 hits and matching authorized imports."""
    _check_limit(top_k)
    native = Mem0Engine(client)

    def retrieve(req):
        if req.version != "current" or req.as_of is not None:
            raise ValueError("Live Mem0 retrieval cannot serve historical snapshots")
        eligible = {}
        for record in req.records:
            attrs = record.metadata
            src = attrs.get("mem0")
            if (
                record.role != "tool"
                or attrs.get("source") != "mem0"
                or not isinstance(src, dict)
            ):
                continue
            mid = src.get("id")
            if (
                src.get("run_id") != req.thread_id
                or src.get("agent_id") is not None
                or not isinstance(mid, str)
            ):
                continue
            key = "mem0:" + json.dumps(
                [None, req.thread_id, mid], separators=(",", ":")
            )
            if record.key == key:
                eligible[mid] = record
        if not eligible:
            return ()
        page = native.search(
            req.query, user_id=req.user_id, thread_id=req.thread_id, limit=top_k
        )
        return tuple(
            (eligible[row["id"]].id, row["score"])
            for row in page["results"]
            if row["id"] in eligible and row["memory"] == eligible[row["id"]].text
        )

    return Component("retriever", f"mem0-live-k{top_k}", version("mem0ai"), retrieve)
