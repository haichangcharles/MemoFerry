"""Provider API 1. Inspect installed metadata without importing plugin code."""

from __future__ import annotations

import inspect
import re
from dataclasses import dataclass
from importlib import metadata
from typing import Callable

from .client import Memory, _valid
from .lifecycle import identifier
from .native import _check_client, _check_limit, _scope

PROVIDER_API = 1
GROUP = "opencma.providers"
BUILTINS = frozenset(("cma", "mem0", "langgraph", "hindsight", "everos", "memcog"))
OPS = frozenset(("search", "add", "get_all", "answer"))


def provider_name(name):
    if (
        not isinstance(name, str)
        or not re.fullmatch("[a-z0-9][a-z0-9._-]{0,62}", name)
        or name == "auto"
    ):
        raise ValueError("Expected a lowercase provider name")
    return name


def _dist(name):
    return re.sub("[-_.]+", "-", name).lower()


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    factory: Callable
    revision: str
    operations: tuple[str, ...] = ("search", "add")
    api_version: int = PROVIDER_API

    def validate(self):
        if provider_name(self.name) in BUILTINS:
            raise ValueError("Reserved provider name")
        if type(self.api_version) is not int or self.api_version != PROVIDER_API:
            raise ValueError("Unsupported provider API")
        identifier(self.revision)
        if (
            not isinstance(self.operations, tuple)
            or "search" not in self.operations
            or not set(self.operations) <= OPS
            or len(set(self.operations)) != len(self.operations)
        ):
            raise ValueError("Invalid provider operations")
        if not callable(self.factory) or inspect.iscoroutinefunction(self.factory):
            raise TypeError("Expected a synchronous provider factory")


def _entries():
    for dist in metadata.distributions():
        for ep in dist.entry_points:
            if ep.group == GROUP:
                yield (
                    dict(
                        name=ep.name,
                        distribution=dist.metadata["Name"],
                        version=dist.version,
                    ),
                    ep,
                )


def discover_providers():
    """Return installed provider metadata. This never invokes an entry point."""
    return sorted(
        (info for info, _ in _entries()),
        key=lambda d: (d["name"], d["distribution"], d["version"]),
    )


def load_provider(name, *, distribution=None, version=None, revision=None):
    if provider_name(name) in BUILTINS:
        raise ValueError("Reserved provider name")
    if (distribution is None) != (version is None):
        raise ValueError("Pin both distribution and version")
    matches = [
        ep
        for info, ep in _entries()
        if info["name"] == name
        and (
            distribution is None
            or (
                _dist(info["distribution"]) == _dist(distribution)
                and info["version"] == version
            )
        )
    ]
    if len(matches) != 1:
        raise ValueError(
            f"Expected one installed provider named {name}. Check discovery and package pins"
        )
    spec = matches[0].load()
    if not isinstance(spec, ProviderSpec):
        raise TypeError("Expected ProviderSpec")
    spec.validate()
    if spec.name != name or (revision is not None and spec.revision != revision):
        raise ValueError("Provider identity mismatch")
    return spec


def checked_page(page, name, scope, limit):
    rows = page.get("results") if isinstance(page, dict) else None
    if not isinstance(rows, list) or len(rows) > limit:
        raise ValueError("Invalid provider page")
    seen = set()
    clean = []
    for row in rows:
        if (
            not isinstance(row, dict)
            or (row.get("user_id"), row.get("thread_id")) != scope
            or row.get("provider", name) != name
        ):
            raise PermissionError("Unverified provider scope or identity")
        mid = identifier(row.get("id"))
        _valid(row.get("memory"), "memory")
        if mid in seen:
            raise ValueError("Duplicate provider ID")
        seen.add(mid)
        clean.append(dict(row, provider=name))
    return dict(page, results=clean)


def current_rows(rows):
    """Apply provider-declared version relations only inside this checked scope."""
    from graphlib import CycleError, TopologicalSorter

    hidden = set()
    graph = TopologicalSorter()
    for row in rows:
        old = row.get("supersedes", [])
        inactive = row.get("inactive", False)
        if type(inactive) is not bool or not isinstance(old, list) or len(old) > 128:
            raise ValueError("Invalid provider lifecycle flags")
        refs = [identifier(k) for k in old]
        if len(refs) != len(set(refs)):
            raise ValueError("Duplicate version edge")
        graph.add(row["id"], *refs)
        hidden.update(refs)
        if inactive:
            hidden.add(row["id"])
    try:
        graph.prepare()
    except CycleError as exc:
        raise ValueError("Cyclic provider version graph") from exc
    return [row for row in rows if row["id"] not in hidden]


class NativeProvider:
    """A validated instance. Only explicitly declared methods are exposed."""

    def __init__(self, spec, client, *, owned=False):
        spec.validate()
        _check_client(client, spec.operations)
        self.name = spec.name
        self.supported_operations = spec.operations
        self.revision = spec.revision
        self.client = client
        self._owned = owned
        self._closed = False

    def _invoke(self, op, payload, user, thread, limit=None):
        if self._closed:
            raise RuntimeError("Closed provider")
        if op not in self.supported_operations:
            raise PermissionError("Unsupported provider operation")
        scope = _scope(user, thread)
        options = dict(user_id=user, thread_id=thread)
        if limit is not None:
            _check_limit(limit)
            options["limit"] = limit
        args = () if op == "get_all" else (_valid(payload, op),)
        result = getattr(self.client, op)(*args, **options)
        if not isinstance(result, dict):
            raise ValueError("Expected a provider result")
        if limit is not None:
            return checked_page(result, self.name, scope, limit)
        if op == "answer":
            _valid(result.get("answer"), "answer")
        else:
            rows = result.get("results")
            if not isinstance(rows, list) or not rows:
                raise ValueError("Missing write receipt")
            for row in rows:
                if (
                    not isinstance(row, dict)
                    or (row.get("user_id", user), row.get("thread_id", thread)) != scope
                ):
                    raise PermissionError("Unexpected write receipt")
                identifier(row.get("id"))
        return result

    def add(self, text, *, user_id, thread_id="default"):
        return self._invoke("add", text, user_id, thread_id)

    def search(self, query, *, user_id, thread_id="default", limit=5):
        return self._invoke("search", query, user_id, thread_id, limit)

    def get_all(self, *, user_id, thread_id="default", limit=64):
        return self._invoke("get_all", None, user_id, thread_id, limit)

    def answer(self, query, *, user_id, thread_id="default"):
        return self._invoke("answer", query, user_id, thread_id)

    def close(self):
        if not self._closed:
            self._closed = True
            if self._owned and callable(getattr(self.client, "close", None)):
                self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class ProviderRegistry:
    """Application-local registration with optional installed plugin discovery."""

    def __init__(self, *, discover=True):
        self._specs = {}
        self.discover = discover

    def register(self, spec):
        if not isinstance(spec, ProviderSpec):
            raise TypeError("Expected ProviderSpec")
        spec.validate()
        if spec.name in self._specs:
            raise ValueError("Duplicate provider")
        self._specs[spec.name] = spec
        return self

    def open(self, name, *, pin=None, **options):
        provider_name(name)
        if name in self._specs:
            if pin is not None:
                raise ValueError(
                    "Cannot apply distribution pins to in-process registrations"
                )
            spec = self._specs[name]
        else:
            if not self.discover:
                raise ValueError("Provider not registered")
            if pin is not None and (
                not isinstance(pin, dict)
                or not {"distribution", "version"} <= pin.keys()
                or not all(isinstance(v, str) and v for v in pin.values())
            ):
                raise ValueError("Invalid provider pin")
            spec = load_provider(name, **(pin or {}))
        instance = spec.factory(**options)
        try:
            return NativeProvider(spec, instance, owned=True)
        except BaseException:
            if callable(getattr(instance, "close", None)):
                instance.close()
            raise


class HybridEngine:
    """Compile a single scoped live page with CMA, discarding the snapshot afterwards."""

    hybrid = True

    def __init__(
        self, native, *, top_k=10, budget=448, compiler=None, reranker=None, owned=False
    ):
        _check_limit(top_k)
        _check_client(native, ("search",))
        self.name = provider_name(native.name)
        self.native = native
        self._owned = owned
        self._closed = False
        self.top_k = top_k
        self.options = dict(
            budget=Memory._check_budget(budget), compiler=compiler, reranker=reranker
        )
        ops = getattr(native, "supported_operations", ("add", "search"))
        self.supported_operations = (
            ("search", "add")
            if "add" in ops and callable(getattr(native, "add", None))
            else ("search",)
        )

    def add(self, text, *, user_id, thread_id="default"):
        if self._closed or "add" not in self.supported_operations:
            raise PermissionError("Write unavailable")
        user, thread = _scope(user_id, thread_id)
        return self.native.add(_valid(text, "text"), user_id=user, thread_id=thread)

    def search(self, query, *, user_id, thread_id="default", limit=5):
        from .federation import external_retriever

        if self._closed:
            raise RuntimeError("Closed hybrid engine")
        _check_limit(limit)
        scope = _scope(user_id, thread_id)
        query = _valid(query, "query")
        s = dict(user_id=user_id, thread_id=thread_id)
        k = max(limit, self.top_k)
        page = checked_page(
            self.native.search(query, limit=k, **s), self.name, scope, k
        )

        total = len(page["results"])
        page["results"] = current_rows(page["results"])

        class Snapshot:
            name = self.name

            def search(_, q, *, user_id, thread_id, limit):
                if q != query or (user_id, thread_id) != scope or limit != k:
                    raise PermissionError("Snapshot request mismatch")
                return page

        snapshot = Snapshot()
        with Memory(
            ":memory:", retriever=external_retriever(snapshot, top_k=k), **self.options
        ) as m:
            m.import_external(snapshot, query, limit=k, **s)
            out = m.search(query, version="current", limit=limit, **s)
            # Return stable upstream ids instead of temporary SQLite ids.
            rows = [
                dict(row, id=row["metadata"]["external"]["id"], provider=self.name, **s)
                for row in out["results"]
            ]
            return dict(
                out,
                results=rows,
                usage=page.get("usage"),
                source_count=total,
                excluded_count=total - len(page["results"]),
            )

    def close(self):
        if not self._closed:
            self._closed = True
            if self._owned and callable(getattr(self.native, "close", None)):
                self.native.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
