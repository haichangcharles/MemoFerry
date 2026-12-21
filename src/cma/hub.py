"""Trusted application configuration for scoped routes."""

from __future__ import annotations

import json
from contextlib import ExitStack
from pathlib import Path

from .native import _scope, open_engine
from .provider_api import HybridEngine, provider_name
from .router import BoundRouter, Route, _name


def _route(value):
    name, sep, mode = _name(value).partition("/")
    provider_name(name)
    if name == "cma":
        if sep and mode != "local":
            raise ValueError("Expected cma/local")
        return "cma/local"
    if sep and mode not in ("cma", "native"):
        raise ValueError("Expected provider/native or provider/cma")
    return value if sep else name + "/native"


class OpenCMAMemory(BoundRouter):
    """Configure only trusted engines here. Requests select from that fixed set."""

    def __init__(
        self,
        *,
        engine="cma",
        user_id,
        thread_id="default",
        providers=None,
        registry=None,
        write=True,
        hybrid=None,
        auto=None,
    ):
        scope = _scope(user_id, thread_id)
        default = "auto" if engine == "auto" else _route(engine)
        if default == "auto" and (providers is None or auto is None):
            raise ValueError("Auto requires providers and a policy")
        if providers is None:
            providers = {default.split("/")[0]: {}}
        if (
            not isinstance(providers, dict)
            or type(write) is not bool
            or (default != "auto" and default.split("/")[0] not in providers)
        ):
            raise ValueError("Declare the selected engine in providers")
        if hybrid is not None and not isinstance(hybrid, dict):
            raise ValueError("Expected hybrid settings")
        with ExitStack() as stack:
            routes = {}
            for key, settings in providers.items():
                name = provider_name(key)
                if not isinstance(settings, dict):
                    raise ValueError("Provider options must be a mapping")
                native = open_engine(name, registry=registry, **settings)
                if callable(getattr(native, "close", None)):
                    stack.callback(native.close)
                if hasattr(native, "validate_scope"):
                    native.validate_scope(*scope)
                if name == "cma":
                    routes["cma/local"] = Route(native)
                else:
                    can_write = "add" in getattr(
                        native, "supported_operations", ("add",)
                    )
                    routes[name + "/native"] = Route(native, writable=can_write)
                    mixed = HybridEngine(native, **(hybrid or {}))
                    routes[name + "/cma"] = Route(mixed, writable=can_write)
            super().__init__(routes, scope, write, default, auto=auto)
            self._stack = stack.pop_all()
            self._closed = False

    @classmethod
    def from_config(cls, config, *, user_id, thread_id="default", **options):
        if isinstance(config, (str, Path)):
            config = json.loads(Path(config).read_text(encoding="utf-8"))
        if not isinstance(config, dict) or set(config) - {
            "engine",
            "providers",
            "hybrid",
            "auto",
        }:
            raise ValueError("Expected a trusted engine configuration")
        return cls(**config, user_id=user_id, thread_id=thread_id, **options)

    def _resolve(self, engine, operation):
        if self._closed:
            raise RuntimeError("Closed hub")
        return super()._resolve(None if engine is None else _route(engine), operation)

    def close(self):
        self._closed = True
        self._stack.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
