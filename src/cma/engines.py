"""Stage contracts for managed memory. Trusted callbacks never receive a database handle."""

from __future__ import annotations

import inspect
import math
import re
from dataclasses import dataclass, field
from time import perf_counter
from typing import Callable

from .readers import ReaderSpec, ReadRecord, _load_spec, _read_records
from .writers import WriterSpec

ENGINE_API = 1
_COMPONENTS = (
    "retriever",
    "reranker",
    "extractor",
    "thread_manager",
    "graph_manager",
    "reflector",
)


def _label(s):
    if not isinstance(s, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}", s
    ):
        raise ValueError("Invalid engine or component identity")
    return s.casefold()


@dataclass(frozen=True)
class RankRequest:
    query: str
    records: tuple[ReadRecord, ...]
    limit: int
    version: str
    as_of: int | None
    user_id: str = field(repr=False)
    thread_id: str = field(repr=False)
    ranking: tuple[tuple[str, float], ...] = ()


@dataclass(frozen=True)
class Component:
    kind: str
    name: str
    revision: str
    run: Callable
    api_version: int = ENGINE_API

    def validate(self):
        _label(self.name)
        _label(self.revision)
        if (
            type(self.api_version) is not int
            or self.api_version != ENGINE_API
            or self.kind not in _COMPONENTS
        ):
            raise ValueError("Unknown component kind or API")
        if inspect.iscoroutinefunction(self.run) or inspect.iscoroutinefunction(
            getattr(self.run, "__call__", None)
        ):
            raise TypeError("Component must be synchronous")
        try:
            inspect.signature(self.run).bind(object())
        except (ValueError, TypeError) as exc:
            raise TypeError("Component must accept one request") from exc


@dataclass(frozen=True)
class EngineSpec:
    name: str
    revision: str
    api_version: int = ENGINE_API
    retriever: Component | None = None
    reranker: Component | None = None
    compiler: ReaderSpec | str | None = None
    extractor: Component | None = None
    writer: WriterSpec | None = None
    thread_manager: Component | None = None
    graph_manager: Component | None = None
    reflector: Component | None = None
    pool_size: int = 128

    def validate(self):
        _label(self.name)
        _label(self.revision)
        if type(self.api_version) is not int or self.api_version != ENGINE_API:
            raise ValueError("Unknown engine API")
        if type(self.pool_size) is not int or not 1 <= self.pool_size <= 2048:
            raise ValueError("pool_size must be in [1,2048]")
        for kind in _COMPONENTS:
            item = getattr(self, kind)
            if item is not None:
                if not isinstance(item, Component) or item.kind != kind:
                    raise ValueError(f"Expected {kind} component")
                item.validate()
        if self.writer is not None:
            if not isinstance(self.writer, WriterSpec):
                raise TypeError("Expected WriterSpec")
            self.writer.validate()
        if self.compiler is not None:
            if isinstance(self.compiler, str):
                _label(self.compiler)
            elif isinstance(self.compiler, ReaderSpec):
                self.compiler.validate()
            else:
                raise TypeError("Expected ReaderSpec or an installed policy name")

    def manifest(self):
        self.validate()
        stages = {}
        for key in (*_COMPONENTS, "writer", "compiler"):
            item = getattr(self, key)
            if item is not None:
                stages[key] = (
                    dict(name=item)
                    if isinstance(item, str)
                    else dict(
                        name=item.name,
                        revision=item.revision,
                        api_version=item.api_version,
                    )
                )
        return dict(
            name=self.name,
            revision=self.revision,
            api_version=self.api_version,
            pool_size=self.pool_size,
            stages=stages,
        )


def load_engine(name, *, distribution, version, revision):
    return _load_spec(
        name, distribution, version, revision, "opencma.engines", EngineSpec
    )


def load_component(name, *, distribution, version, revision, kind):
    if kind not in _COMPONENTS:
        raise ValueError("Unknown component kind")
    spec = _load_spec(
        name, distribution, version, revision, "opencma." + kind, Component
    )
    if spec.kind != kind:
        raise ValueError("Unexpected component kind")
    return spec


def _ranking(value, records):
    if not isinstance(value, tuple) or len(value) > len(records):
        raise ValueError("Return a tuple of (id,score) pairs")
    ids = set()
    for item in value:
        if not isinstance(item, tuple) or len(item) != 2:
            raise ValueError("Invalid ranking item")
        mid, score = item
        if not isinstance(mid, str) or mid not in records or mid in ids:
            raise ValueError("Ranker returned duplicate or ineligible IDs")
        if type(score) not in (float, int) or not math.isfinite(score):
            raise ValueError("Ranker returned invalid score")
        ids.add(mid)
    return value


def select_stage(engine, pools, limit):
    """Each stage can narrow and reorder its input, never expand it."""
    stock, pool, scope = pools
    query, as_of, diag, records = pool if engine.retriever else stock
    if engine.retriever:
        records = dict(list(records.items())[: engine.pool_size])
    diag = dict(diag)
    receipts = []
    ranked = ()
    for stage in (engine.retriever, engine.reranker):
        if not stage or not records:
            continue
        request = RankRequest(
            query, _read_records(records), limit, diag["version"], as_of, *scope, ranked
        )
        start = perf_counter()
        ranked = _ranking(stage.run(request), records)
        receipts.append(
            dict(
                kind=stage.kind,
                name=stage.name,
                revision=stage.revision,
                input_count=len(records),
                output_count=len(ranked),
                elapsed_ms=round((perf_counter() - start) * 1000, 3),
            )
        )
        records = {mid: records[mid] for mid, _ in ranked}
    if engine.retriever or engine.reranker:
        records = dict(list(records.items())[:limit])
        for key in ("revisions", "hidden_revisions"):
            diag[key] = {k: diag[key][k] for k in records}
        diag["seed_ids"] = list(records)
    if engine.name != "cma":
        diag.update(
            engine=engine.name, engine_revision=engine.revision, stages=receipts
        )
    return query, as_of, diag, records


class EngineRuntime:
    def _init_engines(self, engine, engines, **components):
        self._engines = {"cma": EngineSpec("cma", "builtin")}
        for item in engines:
            self.register_engine(item)
        if any(v is not None for v in components.values()):
            if engine != "cma":
                raise ValueError("Choose an engine or pass inline components")
            engine = EngineSpec("inline", "local", **components)
        if isinstance(engine, EngineSpec):
            self.register_engine(engine)
            engine = engine.name
        self.set_engine(engine)

    @property
    def engine(self):
        return self._engine

    def register_engine(self, spec):
        if not isinstance(spec, EngineSpec):
            raise TypeError("Expected an EngineSpec")
        spec.validate()
        key = _label(spec.name)
        if key in self._engines:
            raise ValueError("Engine name already registered")
        if isinstance(spec.compiler, str):
            self._resolve(spec.compiler)
        elif spec.compiler is not None:
            from .client import _BUILTINS

            if spec.compiler.name.casefold() in _BUILTINS:
                raise ValueError("Compiler cannot impersonate a built-in")
        self._engines[key] = spec

    def _get_engine(self, name=None):
        key = self._engine if name is None else _label(name)
        if key not in self._engines:
            raise ValueError("Unregistered engine")
        return self._engines[key]

    def set_engine(self, name):
        key = _label(name)
        self._get_engine(key)
        self._engine = key
        self._trace.set(None)

    def describe_engine(self, name=None):
        spec = self._get_engine(name)
        data = spec.manifest()
        if "compiler" not in data["stages"]:
            data["stages"]["compiler"] = dict(name=self.policy)
        return data

    def _pools(self, query, engines, **options):
        pool = max((e.pool_size for e in engines if e.retriever), default=0)
        return self._prepare(
            query,
            _pool_size=pool,
            _stock=any(not e.retriever for e in engines),
            **options,
        )

    def _compiler(self, engine, policy):
        if policy is not None:
            return self._resolve(policy), None
        if isinstance(engine.compiler, ReaderSpec):
            return engine.compiler.name.casefold(), engine.compiler
        return self._resolve(engine.compiler or self.policy), None

    def compare_engines(self, query, *, engines, **options):
        """Evaluate managed read engines on the same frozen scope. Fail on any stage error."""
        self._trace.set(None)
        if not isinstance(engines, (tuple, list)) or not 2 <= len(engines) <= 16:
            raise ValueError("Supply 2 to 16 different registered engines")
        selected = {_label(name): self._get_engine(name) for name in engines}
        if len(selected) != len(engines):
            raise ValueError("Duplicate engine")
        compilers = {k: self._compiler(v, None) for k, v in selected.items()}
        pools = self._pools(query, selected.values(), **options)
        results = {}
        for key, spec in selected.items():
            policy, override = compilers[key]
            snap = select_stage(spec, pools, options.get("limit", 5))
            view, diag = self._project(policy, snap, override)
            results[key] = dict(
                result=view, diagnostics=diag, manifest=self.describe_engine(key)
            )
        return results
