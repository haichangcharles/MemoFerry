"""Read-only hints from operator-selected project files. Never execute client tools."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from .bridge import Bridge

_FILES = (
    ".mcp.json",
    ".cursor/mcp.json",
    ".vscode/mcp.json",
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".codex/config.toml",
)
_NAMES = re.compile(
    r"memory|mem0|openmem|opencma|everos|evermem|hindsight|memcog|agmem|memfork|cognee",
    re.I,
)


def _read(project, rel):
    path = project
    for part in Path(rel).parts:
        path = path / part
        if path.is_symlink():
            raise ValueError("Link")
    if not path.exists():
        return None
    if not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise ValueError("Expected a small file")
    raw = path.read_text(encoding="utf8")
    if rel.endswith(".toml"):
        import tomllib

        return tomllib.loads(raw)
    return json.loads(raw)


def _signature(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _inspect(config):
    if not isinstance(config, dict):
        raise ValueError("Unsupported config")
    endpoints = []
    hooks = []
    for field in ("mcpServers", "mcp_servers", "servers"):
        servers = config.get(field, {})
        if not isinstance(servers, dict):
            raise ValueError("Invalid server list")
        for name, item in servers.items():
            if not isinstance(item, dict):
                raise ValueError("Invalid server")
            if item.get("disabled") is True or item.get("enabled") is False:
                continue
            # Never include headers, env, or the full configuration in diagnostics.
            address = [
                item.get(k) for k in ("command", "args", "url", "serverUrl", "cwd")
            ]
            if any(address) and _NAMES.search(name + _signature(address)):
                endpoints.append(_signature(address))
    events = config.get("hooks", {})
    if not isinstance(events, dict):
        raise ValueError("Invalid event list")
    if config.get("disableAllHooks") is not True:
        for event, groups in events.items():
            if not isinstance(groups, list):
                raise ValueError("Invalid hooks")
            for group in groups:
                if not isinstance(group, dict):
                    raise ValueError("Invalid group")
                actions = group.get("hooks", [group])
                if not isinstance(actions, list):
                    raise ValueError("Invalid hook actions")
                for action in actions:
                    if not isinstance(action, dict):
                        raise ValueError("Invalid hook")
                    command = action.get("command") or action.get("url")
                    if isinstance(command, str) and _NAMES.search(command):
                        hooks.append(
                            (event, _signature(group.get("matcher")), command.strip())
                        )
    return endpoints, hooks


def inspect_project(project):
    """Only literal known paths, no scans of home, no endpoint I/O, no config values."""
    project = Path(project).expanduser()
    if project.is_symlink() or not project.is_dir():
        raise ValueError("Choose a project directory")
    files = []
    servers = Counter()
    hooks = Counter()
    for rel in _FILES:
        try:
            config = _read(project, rel)
            if config is None:
                continue
            endpoints, events = _inspect(config)
        except (OSError, ValueError, ImportError, RecursionError):
            files.append(dict(file=rel, status="unverified"))
            continue
        servers.update(endpoints)
        hooks.update(events)
        files.append(
            dict(file=rel, status="observed", servers=len(endpoints), hooks=len(events))
        )
    return dict(
        files=files,
        repeated_servers=sum(n - 1 for n in servers.values()),
        repeated_hooks=sum(n - 1 for n in hooks.values()),
        overlapping_events=sum(
            n > 1 for n in Counter(item[0] for item in hooks.elements()).values()
        ),
        unverified=sum(f["status"] == "unverified" for f in files),
    )


def doctor(root, project=None):
    base = Path(root).expanduser() / "bridges"
    if base.is_symlink():
        raise ValueError("Linked bridge directory")
    entries = []
    for folder in sorted(base.glob("*")):
        try:
            if not folder.is_dir() or folder.is_symlink():
                raise ValueError("Invalid bridge directory")
            item = Bridge(root, folder.name).status()
            item.pop("workspace")
            entries.append(item)
        except (ValueError, OSError):
            entries.append({"status": "unverified"})
    return {
        "read_only": True,
        "bridges": entries,
        "project": None if project is None else inspect_project(project),
    }
