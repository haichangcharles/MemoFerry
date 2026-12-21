"""A host-owned registry with explicit per-client grants. No implicit data replication."""

from __future__ import annotations

import re
from dataclasses import dataclass
from threading import Lock
from time import perf_counter
from types import MappingProxyType
from uuid import uuid4

from .backends import namespace
from .client import Memory, _valid
from .native import _check_client, _check_limit, _scope
from .selection import AutoPolicy

ROUTER_API = 1


def _name(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[a-z0-9][a-z0-9._-]{0,62}(/[a-z0-9][a-z0-9._-]{0,62})?", value
    ):
        raise ValueError("Expected a route name or provider/route")
    return value


class ProviderUnavailable(RuntimeError):
    """An application adapter may explicitly opt into read failover."""


@dataclass(frozen=True)
class Route:
    """Wrap a trusted SDK client. A pinned managed engine never follows set_engine."""

    client: object
    engine: str | None = None
    provider: str | None = None
    writable: bool = True
    search_only: bool = False

    def __post_init__(self):
        if type(self.writable) is not bool or type(self.search_only) is not bool:
            raise ValueError("Use boolean permissions")
        if self.search_only:
            object.__setattr__(self, "writable", False)
        managed = isinstance(self.client, Memory)
        if managed:
            spec = self.client._get_engine(self.engine)
            object.__setattr__(self, "engine", spec.name)
        elif self.engine is not None:
            raise ValueError("Only managed clients support an engine selector")
        provider = self.provider or (
            "cma" if managed else getattr(self.client, "name", None)
        )
        object.__setattr__(self, "provider", _name(provider))
        _check_client(self.client, ("search", "add") if self.writable else ("search",))

    def describe(self):
        result = dict(
            provider=self.provider,
            mode="managed" if self.engine else "native",
            metadata_filters=bool(self.engine),
            operations=["search"] + (["add"] if self.writable else []),
        )
        from .provider_api import PROVIDER_API, HybridEngine, NativeProvider

        origin = (
            self.client.native if isinstance(self.client, HybridEngine) else self.client
        )
        if isinstance(origin, NativeProvider):
            result["provider_api"] = PROVIDER_API
            result["revision"] = origin.revision
        if getattr(self.client, "hybrid", False):
            result["mode"] = "hybrid"
        if self.engine:
            result["engine"] = self.client.describe_engine(self.engine)
        # get_all enumerates the store and would bypass a custom retriever's
        # live validation. Expose inventory through a separate authorized route.
        if callable(getattr(self.client, "get_all", None)) and not (
            self.engine and self.client._get_engine(self.engine).retriever
        ):
            result["operations"].append("get_all")
        if callable(getattr(self.client, "answer", None)):
            result["operations"].append("answer")
        supported = getattr(self.client, "supported_operations", None)
        if supported is not None:
            result["operations"] = [
                op for op in result["operations"] if op in supported
            ]
        if self.search_only:
            result["operations"] = [op for op in result["operations"] if op == "search"]
        return result


def _counts(usage):
    entries = usage if isinstance(usage, list) else [usage]
    if not entries or any(not isinstance(e, dict) for e in entries):
        return None
    result = {}
    for key, alt in (
        ("input_tokens", "prompt_tokens"),
        ("output_tokens", "completion_tokens"),
        ("total_tokens", "total_tokens"),
    ):
        values = [e.get(key, e.get(alt)) for e in entries]
        if all(type(v) is int and v >= 0 for v in values):
            result[key] = sum(values)
    return result or None


def _transient(error):
    if isinstance(error, (PermissionError, ValueError)):
        return False
    if isinstance(error, (TimeoutError, ConnectionError, ProviderUnavailable)):
        return True
    # No optional client import on a default SDK path.
    return any(
        (t.__module__, t.__name__)
        in {
            ("httpx", "TimeoutException"),
            ("httpx", "NetworkError"),
            ("openai", "APIConnectionError"),
            ("subprocess", "TimeoutExpired"),
            ("aiohttp.client_exceptions", "ClientConnectionError"),
        }
        for t in type(error).__mro__
    )


class MemoryRouter:
    """Routes are configured by the application. Raw clients remain application-owned."""

    def __init__(self, routes, *, default=None):
        if not isinstance(routes, dict) or not routes:
            raise ValueError("Provide a nonempty route registry")
        self._routes = MappingProxyType(
            {
                _name(k): v if isinstance(v, Route) else Route(v)
                for k, v in routes.items()
            }
        )
        if default is not None and _name(default) not in self._routes:
            raise ValueError("Unknown default route")
        self._default = default

    def bind(
        self,
        *,
        user_id,
        thread_id="default",
        allow=None,
        write=False,
        default=None,
        auto=None,
    ):
        scope = _scope(user_id, thread_id)
        if allow is None:
            allow = tuple(self._routes)
        if type(write) is not bool or not isinstance(allow, (list, tuple)) or not allow:
            raise ValueError("Expected a nonempty allow list and boolean write grant")
        names = tuple(_name(k) for k in allow)
        if len(set(names)) != len(names) or any(k not in self._routes for k in names):
            raise ValueError("Unknown or duplicate route")
        selected = self._default if default is None else _name(default)
        if (
            default is not None
            and selected not in names
            and not (selected == "auto" and auto is not None)
        ):
            raise PermissionError("Default route outside grant")
        if selected not in names and not (selected == "auto" and auto is not None):
            selected = names[0] if len(names) == 1 else None
        return BoundRouter(
            {k: self._routes[k] for k in names}, scope, write, selected, auto=auto
        )


class BoundRouter:
    def __init__(self, routes, scope, write, default, *, auto=None):
        self._auto = AutoPolicy(**auto) if isinstance(auto, dict) else auto
        if self._auto is not None and (
            not isinstance(self._auto, AutoPolicy)
            or "auto" in routes
            or set(self._auto.offers) - set(routes)
        ):
            raise ValueError("Auto policy requires explicit permitted routes")
        self._history = {}
        self._pending = {}
        self._ratings = {}
        self._routes = MappingProxyType(routes)
        self._scope = scope
        self._write = write
        self._default = default
        self._lock = Lock()
        self._totals = {}

    def catalog(self):
        engines = {}
        for k, route in self._routes.items():
            data = route.describe()
            if not self._write:
                data["operations"] = [op for op in data["operations"] if op != "add"]
            if self._auto and k in self._auto.offers:
                quality, cost, ms = self._auto.offers[k]
                data["offer"] = dict(quality=quality, cost_usd=cost, latency_ms=ms)
            engines[k] = data
        return dict(
            api_version=ROUTER_API,
            default=self._default,
            engines=engines,
            binding=namespace(*self._scope),
            auto_search=self._auto is not None,
        )

    def usage(self):
        """Per-bound-handle counts. Missing provider token usage stays unknown."""
        with self._lock:
            return {k: dict(v) for k, v in self._totals.items()}

    def rank_routes(self, *, filtered=False):
        if not self._auto:
            raise ValueError("No auto policy configured")
        with self._lock:
            history = dict(self._history)
            ratings = dict(self._ratings)
        return self._auto.rank(
            self.catalog()["engines"], history, filtered=filtered, ratings=ratings
        )

    def feedback(self, receipt, helpful):
        """One binary outcome per recent successful search on this handle."""
        if not isinstance(receipt, str) or type(helpful) is not bool:
            raise ValueError("Expected a search receipt and a boolean")
        with self._lock:
            pending = self._pending.pop(receipt, None)
            if not pending or perf_counter() - pending[1] > 3600:
                raise ValueError("No eligible receipt")
            key = pending[0]
            good, total = self._ratings.get(key, (0, 0))
            good += int(helpful)
            total += 1
            self._ratings[key] = (good, total)
            return {
                "api_version": ROUTER_API,
                "engine": key,
                "helpful": good,
                "rated": total,
            }

    def _receipt(self, key, operation):
        identifier = uuid4().hex
        if (
            operation == "search"
            and self._auto
            and self._auto.learn
            and key in self._auto.offers
        ):
            with self._lock:
                if len(self._pending) >= 1024:
                    self._pending.pop(next(iter(self._pending)))
                self._pending[identifier] = (key, perf_counter())
        return identifier

    def _record(self, key, elapsed, failed, tokens, *, search=False):
        with self._lock:
            if search:
                prev = self._history.get(key, {})
                self._history[key] = dict(
                    latency_ms=round(
                        0.8 * prev.get("latency_ms", elapsed) + 0.2 * elapsed, 3
                    ),
                    failure_rate=round(
                        0.8 * prev.get("failure_rate", 0) + 0.2 * int(failed), 6
                    ),
                )
            v = self._totals.setdefault(
                key,
                dict(
                    requests=0,
                    failures=0,
                    elapsed_ms=0.0,
                    metered=0,
                    reported_tokens=None,
                ),
            )
            v["requests"] += 1
            v["failures"] += int(failed)
            v["elapsed_ms"] = round(v["elapsed_ms"] + elapsed, 3)
            if tokens and "total_tokens" in tokens:
                v["metered"] += 1
                v["reported_tokens"] = (v["reported_tokens"] or 0) + tokens[
                    "total_tokens"
                ]

    def _resolve(self, engine, operation):
        name = self._default if engine is None else _name(engine)
        if name is None:
            raise ValueError("Select an explicit route")
        if name not in self._routes:
            raise PermissionError("Route denied")
        if operation not in self.catalog()["engines"][name]["operations"]:
            raise PermissionError("Operation unavailable for this grant")
        return name

    def _run(self, operation, payload, engine, limit=None, fallback=(), where=None):
        auto = (
            self._auto is not None
            and (self._default if engine is None else engine) == "auto"
        )
        if auto:
            if operation != "search" or fallback:
                raise ValueError(
                    "Auto selects a single search route. Use an explicit target for other operations"
                )
            ranking = self.rank_routes(filtered=where is not None)
            engine = ranking[0]["engine"]
        primary = self._resolve(engine, operation)
        if not isinstance(fallback, (list, tuple)) or len(fallback) > 3:
            raise ValueError("At most three explicit fallback routes")
        keys = [primary] + [self._resolve(_name(k), operation) for k in fallback]
        if len(set(keys)) != len(keys):
            raise ValueError("Duplicate route")
        if where is not None:
            if (
                not isinstance(where, dict)
                or not where
                or any(not self._routes[key].engine for key in keys)
            ):
                raise ValueError("Metadata filters require managed routes throughout")
        if limit is not None:
            _check_limit(limit)
        args = () if operation == "get_all" else (_valid(payload, operation),)
        receipts = []
        for key in keys:
            route = self._routes[key]
            options = dict(user_id=self._scope[0], thread_id=self._scope[1])
            if limit is not None:
                options["limit"] = limit
            if where is not None:
                options["where"] = where
            if route.engine and operation == "search":
                options["engine"] = route.engine
            started = perf_counter()
            try:
                data = getattr(route.client, operation)(*args, **options)
                if not isinstance(data, dict):
                    raise ValueError("Malformed provider response")
                if operation in {"search", "get_all"}:
                    rows = data.get("results")
                    if not isinstance(rows, list) or len(rows) > limit:
                        raise ValueError("Malformed results envelope")
                    for row in rows:
                        if (
                            not isinstance(row, dict)
                            or row.get("user_id", self._scope[0]) != self._scope[0]
                            or row.get("thread_id", self._scope[1]) != self._scope[1]
                        ):
                            raise PermissionError("Unexpected result scope")
                        _valid(row.get("id"), "result ID")
                        _valid(row.get("memory"), "result memory")
                tokens = _counts(data.get("usage"))
            except Exception as exc:
                elapsed = round((perf_counter() - started) * 1000, 3)
                self._record(key, elapsed, True, None, search=operation == "search")
                if operation != "search" or key == keys[-1] or not _transient(exc):
                    raise
                receipts.append(
                    dict(engine=key, status="unavailable", elapsed_ms=elapsed)
                )
                continue
            elapsed = round((perf_counter() - started) * 1000, 3)
            self._record(key, elapsed, False, tokens, search=operation == "search")
            receipts.append(dict(engine=key, status="ok", elapsed_ms=elapsed))
            return dict(
                data,
                routing=dict(
                    id=self._receipt(key, operation),
                    api_version=ROUTER_API,
                    requested="auto" if auto else primary,
                    **({"candidates": ranking} if auto else {}),
                    engine=key,
                    provider=route.provider,
                    operation=operation,
                    attempts=receipts,
                    reported_usage=tokens,
                ),
            )
        raise AssertionError("No route attempted")

    def add(self, text, *, engine=None):
        """One explicit target. Managed writes are raw Memory.add calls."""
        return self._run("add", text, engine)

    def search(
        self,
        query,
        *,
        engine=None,
        limit=5,
        fallback=(),
        where=None,
        expected_default=None,
    ):
        if expected_default is not None and expected_default != self._default:
            raise PermissionError("Default engine changed")
        return self._run("search", query, engine, limit, fallback, where)

    def get_all(self, *, engine=None, limit=64, where=None):
        return self._run("get_all", None, engine, limit, where=where)

    def answer(self, query, *, engine=None):
        return self._run("answer", query, engine)
