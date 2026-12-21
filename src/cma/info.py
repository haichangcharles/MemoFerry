"""Inspect the SDK in this interpreter without opening a memory database."""

import argparse
import hashlib
import inspect
import json
from importlib import metadata
from pathlib import Path

from ._store import SCHEMA
from .client import _BUILTINS, Memory
from .engines import ENGINE_API
from .memory import project_memory
from .provider_api import PROVIDER_API
from .readers import READER_API
from .router import ROUTER_API
from .writers import WRITER_API


def _version(root):
    # A source checkout may shadow an unrelated installation on sys.path.
    for dist in metadata.distributions(name="context-map-agent"):
        if Path(dist.locate_file("cma")).resolve() == root:
            return dist.version
        direct = dist.read_text("direct_url.json")
        if direct:
            try:
                origin = json.loads(direct)
                if (
                    origin["dir_info"]["editable"] is True
                    and origin["url"].rstrip("/") == root.parent.parent.as_uri()
                    and root.parent.name == "src"
                ):
                    return dist.version
            except (KeyError, ValueError, TypeError, AttributeError):
                continue
    return None


def _fingerprint(root):
    # Hash package files only. Do not include install locations or user state.
    digest = hashlib.sha256()
    for path in sorted([*root.glob("*.py"), root / "ranker.json"]):
        data = path.read_bytes()
        digest.update(path.name.encode("utf-8") + b"\0")
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return digest.hexdigest()


def runtime_info(memory: Memory | None = None) -> dict:
    """Return SDK facts. A supplied handle contributes only its policy kind/name."""
    root = Path(__file__).resolve().parent
    policy = memory.policy if memory is not None else None
    return {
        "distribution_version": _version(root),
        "sdk_files_sha256": _fingerprint(root),
        "sqlite_target_schema": SCHEMA,
        "managed_schema": 4,
        "context_plan_api": 1,
        "engine_api": ENGINE_API,
        "provider_api": PROVIDER_API,
        "router_api": ROUTER_API,
        "reader_api": READER_API,
        "writer_api": WRITER_API,
        "builtin_policies": list(_BUILTINS),
        "memory_default": inspect.signature(Memory).parameters["policy"].default,
        "project_memory_default": inspect.signature(project_memory)
        .parameters["policy"]
        .default,
        "handle_policy": policy if policy is None or policy in _BUILTINS else "custom",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m cma.info", description=__doc__)
    parser.add_argument(
        "--require-builtin",
        metavar="NAME",
        help="Exit with status 1 if the requested built-in policy is missing.",
    )
    args = parser.parse_args(argv)
    info = runtime_info()
    print(json.dumps(info, sort_keys=True))
    required = args.require_builtin
    if required is not None and required.casefold() not in info["builtin_policies"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
