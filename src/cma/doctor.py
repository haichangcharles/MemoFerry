"""Local diagnostics and explicitly approved, reversible duplicate hook cleanup."""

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
    ".codex/hooks.json",
    ".codex/config.toml",
)
_NAMES = re.compile(
    r"cma\.continuity|memory|mem0|openmem|opencma|everos|evermem|hindsight|memcog|agmem|memfork|cognee",
    re.IGNORECASE,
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
        from ._toml import tomllib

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
                            (
                                event,
                                _signature(group.get("matcher")),
                                _signature(action),
                            )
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
    for item in files:
        repair = _actions(project, item["file"])
        if repair:
            item["repair"] = repair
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


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Ambiguous JSON")
    return dict(pairs)


def _repaired(raw):
    data = json.loads(raw, object_pairs_hook=_unique)
    _inspect(data)
    if data.get("disableAllHooks") is True:
        return None, 0
    count = 0
    for groups in data.get("hooks", {}).values():
        for group in groups:
            if "hooks" not in group:
                continue
            seen = set()
            keep = []
            for action in group["hooks"]:
                command = action.get("command")
                if (
                    action.get("type", "command") == "command"
                    and isinstance(command, str)
                    and _NAMES.search(command)
                ):
                    sig = _signature(action)
                    if sig in seen:
                        count += 1
                        continue
                    seen.add(sig)
                keep.append(action)
            group["hooks"] = keep
    if not count:
        return None, 0
    return (
        json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode(), count


def _config(project, rel):
    if not project or rel not in (
        ".claude/settings.json",
        ".claude/settings.local.json",
        ".codex/hooks.json",
    ):
        raise ValueError("Not a supported project file")
    root = Path(project).expanduser()
    path = root / rel
    if (
        root.is_symlink()
        or path.parent.is_symlink()
        or path.is_symlink()
        or not path.is_file()
    ):
        raise ValueError("Unsafe path")
    stat = path.stat()
    if stat.st_nlink != 1 or stat.st_size > 1024 * 1024:
        raise ValueError("Expected a single small file")
    return path, path.read_bytes()


def _digest(data):
    import hashlib

    return hashlib.sha256(data).hexdigest()


def _actions(project, rel):
    try:
        _, raw = _config(project, rel)
        after, count = _repaired(raw)
        if count and len(after) <= 1024 * 1024:
            return dict(remove=count, review_id=_digest(raw))
    except (ValueError, OSError, RecursionError):
        pass
    return None


def choose_folder():
    """Ask the local desktop directly. Never accept an arbitrary web path."""
    import subprocess
    import sys

    cmd = (
        [
            "/usr/bin/osascript",
            "-e",
            'POSIX path of (choose folder with prompt "MemoFerry · 选择待检查的项目")',
        ]
        if sys.platform == "darwin"
        else [
            sys.executable,
            "-I",
            "-c",
            "import tkinter as tk; from tkinter.filedialog import askdirectory; root=tk.Tk(); root.withdraw(); print(askdirectory(title='MemoFerry',mustexist=True)); root.destroy()",
        ]
    )
    try:
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=120,
            check=True,
        )
        raw = res.stdout.decode().rstrip("\r\n")
    except (subprocess.SubprocessError, OSError) as exc:
        raise ValueError("Desktop picker unavailable") from exc
    if not raw or not Path(raw).is_absolute():
        raise ValueError("No directory selected")
    return Path(raw)


class Doctor:
    """Project fixes are opt-in. Keep the previous bytes only in this process."""

    def __init__(self, project):
        self.project = (
            Path(project).expanduser().absolute() if project is not None else None
        )
        self.undo = {}
        self.recent = {}
        self.repeats = Counter()
        self.unconfirmed = Counter()

    def scan(self):
        if self.project is None:
            return None
        report = inspect_project(self.project)
        for item in report["files"]:
            rel = item["file"]
            if rel in self.undo:
                item["undo_id"] = self.undo[rel][0]
        return report

    def change(self, action, rel, review_id):
        import os
        import tempfile

        path, raw = _config(self.project, rel)
        if _digest(raw) != review_id:
            raise ValueError("Rescan changed settings")
        if action == "fix" and rel not in self.undo:
            new, count = _repaired(raw)
            if not count or len(new) > 1024 * 1024:
                raise ValueError("No supported repair")
        elif action == "undo" and self.undo.get(rel, (None,))[0] == review_id:
            new = self.undo[rel][1]
        else:
            raise ValueError("Unsupported repair")
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            temp = Path(tmp) / "settings"
            temp.write_bytes(new)
            temp.chmod(path.stat().st_mode & 0o777)
            if _config(self.project, rel)[1] != raw:
                raise ValueError("Settings changed")
            os.replace(temp, path)
        if action == "fix":
            self.undo[rel] = (_digest(new), raw)
        else:
            self.undo.pop(rel)

    def repeat_review(self, route, text):
        from time import monotonic

        key = (route.partition("/")[0], _digest(text.encode()))
        ts = self.recent.get(key)
        if ts is not None and monotonic() - ts <= 60:
            return _digest(_signature([key, ts]).encode())
        return None

    def record(self, route, text):
        from time import monotonic

        now = monotonic()
        name = route.partition("/")[0]
        key = (name, _digest(text.encode()))
        self.recent = {k: v for k, v in self.recent.items() if now - v <= 60}
        repeated = key in self.recent
        if repeated:
            self.repeats[name] += 1
        self.recent[key] = now
        if len(self.recent) > 1024:
            self.recent.pop(next(iter(self.recent)))
        return repeated

    def report(self, studio):
        bridges = doctor(studio.root)["bridges"]
        service = studio._routes.get("mem0/native")
        managed = None
        if service:
            worker = service.client.client.process
            managed = dict(pid=worker.pid, running=worker.poll() is None)
        return dict(
            mem0_worker=managed,
            project=self.project.name if self.project else None,
            repeats=dict(self.repeats),
            uncertain=dict(self.unconfirmed),
            retained=[
                item["name"]
                for item in bridges
                if item.get("retained_scopes") and not item.get("active")
            ],
            detached=[
                name
                for name, card in studio.packages.items.items()
                if card.get("database")
                and name not in studio._profiles
                and (studio.root / (name + ".sqlite3")).is_file()
            ],
            failures={
                name: stats["failures"]
                for name, stats in studio.usage().items()
                if stats["failures"]
            },
        )
