"""Async lifecycle for the local client. Uses the standard library worker pool."""

import asyncio
from contextvars import ContextVar
from copy import deepcopy
from functools import wraps

from .client import Memory

_CLEAR = frozenset(
    {
        "add",
        "write",
        "import_external",
        "reflect",
        "plan_turn",
        "compare_engines",
        "describe_engine",
        "set_engine",
        "register_engine",
        "purge_expired",
        "feedback",
        "events",
        "graph",
        "propose_plan",
        "apply_plan",
        "preview_plan",
        "upsert",
        "update",
        "import_mem0",
        "delete",
        "delete_all",
        "restore",
        "set_policy",
        "close",
        "compare",
        "messages",
        "search",
    }
)


class AsyncMemory:
    """One event loop per handle. Use separate handles for concurrent I/O."""

    def __init__(self, *args, **kwargs):
        self._args = args
        self._kwargs = kwargs
        self._lock = asyncio.Lock()
        self._trace = ContextVar("async_cma_trace", default=None)
        self._memory = None
        self._closed = False

    async def __aenter__(self):
        await self._call("open")
        return self

    async def __aexit__(self, *exc):
        await self.close()

    def _work(self, name, args, kwargs):
        if name == "close":
            if not self._closed and self._memory is not None:
                self._memory.close()
            self._closed = True
            return None, None
        if self._closed:
            raise RuntimeError("AsyncMemory is closed")
        if self._memory is None:
            self._memory = Memory(*self._args, **self._kwargs)
        if name == "open":
            return None, None
        result = getattr(self._memory, name)(*args, **kwargs)
        trace = self._memory.explain() if name in ("search", "messages") else None
        return result, trace

    def _finished(self, task):
        self._lock.release()
        if not task.cancelled():
            task.exception()  # observe exceptions when the caller has gone away

    async def _call(self, name, /, *args, **kwargs):
        if name in _CLEAR:
            self._trace.set(None)
        await self._lock.acquire()
        # A cancelled await cannot interrupt a SQLite worker. Keep it serialized
        # with later operations, including close(), until it actually completes.
        task = asyncio.create_task(asyncio.to_thread(self._work, name, args, kwargs))
        task.add_done_callback(self._finished)
        result, trace = await asyncio.shield(task)
        if trace is not None:
            self._trace.set(trace)
        return result

    def explain(self):
        """Last read trace in this task. No I/O."""
        return deepcopy(self._trace.get())

    async def close(self):
        await self._call("close")

    @wraps(Memory.register_writer)
    async def register_writer(self, *args, **kwargs):
        return await self._call("register_writer", *args, **kwargs)

    @wraps(Memory.write)
    async def write(self, *args, **kwargs):
        return await self._call("write", *args, **kwargs)

    @wraps(Memory.add)
    async def add(self, *args, **kwargs):
        return await self._call("add", *args, **kwargs)

    @wraps(Memory.upsert)
    async def upsert(self, *args, **kwargs):
        return await self._call("upsert", *args, **kwargs)

    @wraps(Memory.import_mem0)
    async def import_mem0(self, *args, **kwargs):
        return await self._call("import_mem0", *args, **kwargs)

    @wraps(Memory.search)
    async def search(self, *args, **kwargs):
        return await self._call("search", *args, **kwargs)

    @wraps(Memory.compare)
    async def compare(self, *args, **kwargs):
        return await self._call("compare", *args, **kwargs)

    @wraps(Memory.get)
    async def get(self, *args, **kwargs):
        return await self._call("get", *args, **kwargs)

    @wraps(Memory.get_all)
    async def get_all(self, *args, **kwargs):
        return await self._call("get_all", *args, **kwargs)

    @wraps(Memory.update)
    async def update(self, *args, **kwargs):
        return await self._call("update", *args, **kwargs)

    @wraps(Memory.history)
    async def history(self, *args, **kwargs):
        return await self._call("history", *args, **kwargs)

    @wraps(Memory.messages)
    async def messages(self, *args, **kwargs):
        return await self._call("messages", *args, **kwargs)

    @wraps(Memory.delete)
    async def delete(self, *args, **kwargs):
        return await self._call("delete", *args, **kwargs)

    @wraps(Memory.delete_all)
    async def delete_all(self, *args, **kwargs):
        return await self._call("delete_all", *args, **kwargs)

    @wraps(Memory.export)
    async def export(self, *args, **kwargs):
        return await self._call("export", *args, **kwargs)

    @wraps(Memory.restore)
    async def restore(self, *args, **kwargs):
        return await self._call("restore", *args, **kwargs)

    @wraps(Memory.backup)
    async def backup(self, *args, **kwargs):
        return await self._call("backup", *args, **kwargs)

    @wraps(Memory.rebuild_index)
    async def rebuild_index(self, *args, **kwargs):
        return await self._call("rebuild_index", *args, **kwargs)

    @wraps(Memory.register_policy)
    async def register_policy(self, *args, **kwargs):
        return await self._call("register_policy", *args, **kwargs)

    @wraps(Memory.register_reader)
    async def register_reader(self, *args, **kwargs):
        return await self._call("register_reader", *args, **kwargs)

    @wraps(Memory.set_policy)
    async def set_policy(self, *args, **kwargs):
        return await self._call("set_policy", *args, **kwargs)

    @wraps(Memory.preview_plan)
    async def preview_plan(self, *args, **kwargs):
        return await self._call("preview_plan", *args, **kwargs)

    @wraps(Memory.apply_plan)
    async def apply_plan(self, *args, **kwargs):
        return await self._call("apply_plan", *args, **kwargs)

    @wraps(Memory.propose_plan)
    async def propose_plan(self, *args, **kwargs):
        return await self._call("propose_plan", *args, **kwargs)

    @wraps(Memory.graph)
    async def graph(self, *args, **kwargs):
        return await self._call("graph", *args, **kwargs)

    @wraps(Memory.events)
    async def events(self, *args, **kwargs):
        return await self._call("events", *args, **kwargs)

    @wraps(Memory.feedback)
    async def feedback(self, *args, **kwargs):
        return await self._call("feedback", *args, **kwargs)

    @wraps(Memory.purge_expired)
    async def purge_expired(self, *args, **kwargs):
        return await self._call("purge_expired", *args, **kwargs)

    @wraps(Memory.register_engine)
    async def register_engine(self, *args, **kwargs):
        return await self._call("register_engine", *args, **kwargs)

    @wraps(Memory.set_engine)
    async def set_engine(self, *args, **kwargs):
        return await self._call("set_engine", *args, **kwargs)

    @wraps(Memory.describe_engine)
    async def describe_engine(self, *args, **kwargs):
        return await self._call("describe_engine", *args, **kwargs)

    @wraps(Memory.compare_engines)
    async def compare_engines(self, *args, **kwargs):
        return await self._call("compare_engines", *args, **kwargs)

    @wraps(Memory.plan_turn)
    async def plan_turn(self, *args, **kwargs):
        return await self._call("plan_turn", *args, **kwargs)

    @wraps(Memory.reflect)
    async def reflect(self, *args, **kwargs):
        return await self._call("reflect", *args, **kwargs)

    @wraps(Memory.import_external)
    async def import_external(self, *args, **kwargs):
        return await self._call("import_external", *args, **kwargs)
