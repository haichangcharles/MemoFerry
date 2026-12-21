"""Opt-in project MCP subscriptions. Project files contain no memory or access token."""

from __future__ import annotations

from dataclasses import dataclass
from importlib.util import find_spec
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from uuid import uuid4

from . import branches
from .doctor import _unique
from .pmm import _digest

FILES = {
    "claude": (".mcp.json", "mcpServers"),
    "cursor": (".cursor/mcp.json", "mcpServers"),
    "vscode": (".vscode/mcp.json", "servers"),
    "codex": (".codex/config.toml", "mcp_servers"),
}


def git_ref(project):
    git = project / ".git"
    if git.is_symlink():
        raise ValueError("Unsupported Git directory")
    if not git.exists():
        return None
    path = git / "HEAD"
    if (
        not git.is_dir()
        or path.is_symlink()
        or not path.is_file()
        or path.stat().st_size > 1024
    ):
        raise ValueError("Use a regular Git checkout")
    line = path.read_text("utf8").rstrip("\n")
    prefix = "ref: refs/heads/"
    if (
        not line.startswith(prefix)
        or len(line) == len(prefix)
        or not line.isprintable()
    ):
        raise ValueError("Detached or invalid HEAD")
    return line[len(prefix) :]


@dataclass
class Config:
    formats = FILES
    project: Path
    client: str

    def __post_init__(self):
        rel, self.section = self.formats[self.client]
        if not self.project.is_dir() or self.project.resolve() != self.project:
            raise ValueError("Choose a regular project directory")
        self.path = self.project / rel
        if self.path.parent.is_symlink() or self.path.is_symlink():
            raise ValueError("Linked configuration")
        self.raw = None
        self.data = {}
        if self.path.exists():
            st = self.path.stat()
            if not self.path.is_file() or st.st_nlink != 1 or st.st_size > 1024 * 1024:
                raise ValueError("Not a regular small config")
            self.raw = self.path.read_bytes()
            if self.path.suffix == ".toml":
                import tomllib

                self.data = tomllib.loads(self.raw.decode("utf8"))
            else:
                self.data = json.loads(
                    self.raw.decode("utf8"), object_pairs_hook=_unique
                )
        if not isinstance(self.data, dict) or not isinstance(
            self.data.get(self.section, {}), dict
        ):
            raise ValueError("Unsupported config")
        self.servers = self.data.get(self.section, {}).copy()

    @property
    def stamp(self):
        return _digest(None if self.raw is None else self.raw.hex())

    def render(self, key, command, *, remove=False, created_section=False):
        if self.path.suffix == ".toml":
            import tomllib

            original = self.raw or b""
            lines = ["", f"[mcp_servers.{key}]"] + [
                f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in command.items()
            ]
            block = ("\n".join(lines) + "\n").encode()
            if remove and original.count(block) != 1:
                raise ValueError("Manual changes")
            raw = original.replace(block, b"", 1) if remove else original + block
            parsed = tomllib.loads(raw.decode("utf8"))
            if (key in parsed.get(self.section, {})) == remove:
                raise ValueError("Invalid TOML")
            return raw
        data = self.data.copy()
        servers = self.servers.copy()
        if remove:
            del servers[key]
        else:
            servers[key] = command
        if not servers and created_section:
            del data[self.section]
        else:
            data[self.section] = servers
        return (
            json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
        ).encode()

    def replace(self, raw):
        if raw is not None and len(raw) > 1024 * 1024:
            raise ValueError("Oversized settings")
        self.path.parent.mkdir(mode=0o700, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.path.parent) as d:
            tmp = Path(d) / "settings"
            if raw is not None:
                tmp.write_bytes(raw)
                tmp.chmod(
                    0o600 if self.raw is None else self.path.stat().st_mode & 0o777
                )
            if type(self)(self.project, self.client).raw != self.raw:
                raise ValueError("Settings changed")
            if raw is None:
                self.path.unlink()
            else:
                os.replace(tmp, self.path)


def _key(s, client):
    return "opencma_" + _digest([str(s._file), str(s._doctor.project), client])[:12]


def _command(s, client, key):
    row = dict(
        command=sys.executable,
        args=["-I", "-m", "cma.follow", "--state", str(s._file), "--link", key],
    )
    if client == "vscode":
        row["type"] = "stdio"
    return row


def _prepare(s, client, source, keys, hours):
    project = s._doctor.project
    if not project or s.root.is_relative_to(project) or not find_spec("mcp"):
        raise ValueError("Choose an independent project and install the MCP extra")
    if (
        type(hours) is not int
        or not 1 <= hours <= 168
        or not 1 <= len(keys) <= 64
        or len(set(keys)) != len(keys)
    ):
        raise ValueError("Invalid grant")
    cfg = Config(project, client)
    ref = git_ref(project)
    key = _key(s, client)
    cmd = _command(s, client, key)
    old = next((v for v in s._bindings.values() if v["link"] == key), None)
    if any(
        v["link"] == key and v["ref"] == ref and not v.get("revoked")
        for v in s._bindings.values()
    ):
        raise ValueError("Revoke the previous mapping first")
    if old:
        if old["command"] != cmd or cfg.servers.get(key) != cmd:
            raise ValueError("Configuration drift")
        raw = cfg.raw
    else:
        if key in cfg.servers:
            raise ValueError("Reserved entry already exists")
        raw = cfg.render(key, cmd)
    data = branches.inspect(s, source)
    facts = {r["key"]: r for r in data["facts"]}
    chosen = {k: facts[k]["id"] for k in keys}
    row = dict(
        link=key,
        project=str(project),
        client=client,
        ref=ref,
        command=cmd,
        file=FILES[client][0],
        source=source,
        ids=chosen,
        scope=list(s._scope),
        created_file=old["created_file"] if old else cfg.raw is None,
        created_dir=old["created_dir"] if old else not cfg.path.parent.exists(),
        created_section=old["created_section"] if old else cfg.section not in cfg.data,
        installed=old["installed"] if old else _digest(raw.hex()),
    )
    report = dict(
        review_id=_digest([row, hours, data["review_id"], cfg.stamp]),
        ref=ref,
        file=row["file"],
        link=key,
        add=not old,
        client=client,
        source=source,
        hours=hours,
        command=cmd,
        selected=[dict(key=k, value=facts[k]["value"]) for k in keys],
    )
    return report, row, cfg, raw


def preview(s, **options):
    return _prepare(s, **options)[0]


def _commit(s, items):
    s._save(s._profiles, s._default, bindings=items)
    s._bindings = items


def install(s, review_id, **options):
    report, row, cfg, raw = _prepare(s, **options)
    if report["review_id"] != review_id:
        raise ValueError("Stale preview")
    item = uuid4().hex
    row["expires"] = int(time.time()) + 3600 * report["hours"]
    # Save ownership before writing the connector. A missing connector never grants access.
    prior = s._bindings
    _commit(s, {**prior, item: row})
    try:
        if report["add"]:
            cfg.replace(raw)
        if (
            git_ref(cfg.project) != row["ref"]
            or Config(cfg.project, cfg.client).servers.get(row["link"])
            != row["command"]
        ):
            raise ValueError("Project changed")
    except Exception:
        # Keep ownership for retry if the connector may already be on disk.
        _commit(s, {**prior, item: dict(row, revoked=True)})
        raise
    s._project_check = s._doctor.scan()
    return s.state()


def revoke(s, item):
    row = s._bindings[item]
    # Deny access even when config cleanup is blocked by subsequent edits.
    if not row.get("revoked"):
        row = dict(row, revoked=True)
        _commit(s, {**s._bindings, item: row})
    remaining = {k: v for k, v in s._bindings.items() if k != item}
    if row.get("auto"):
        from .continuity import cleanup

        try:
            cleanup(s, item, row, remaining)
        except (OSError, ValueError, TypeError):
            return s.state()
    if not any(v["link"] == row["link"] for v in remaining.values()):
        if str(s._doctor.project) != row["project"]:
            return s.state()
        try:
            cfg = Config(s._doctor.project, row["client"])
            key = row["link"]
            if key in cfg.servers:
                if cfg.servers[key] != row["command"]:
                    return s.state()
                if row["created_file"] and cfg.stamp == row["installed"]:
                    cfg.replace(None)
                else:
                    cfg.replace(
                        cfg.render(
                            key,
                            row["command"],
                            remove=True,
                            created_section=row["created_section"],
                        )
                    )
                if row["created_dir"] and not cfg.path.exists():
                    try:
                        cfg.path.parent.rmdir()
                    except OSError:
                        pass
        except (OSError, ValueError, ImportError, RecursionError):
            return s.state()
    _commit(s, remaining)
    s._project_check = s._doctor.scan()
    return s.state()


def status(s):
    rows = []
    for item, v in s._bindings.items():
        current = False
        state = "other"
        if str(s._doctor.project) == v["project"]:
            try:
                cfg = Config(s._doctor.project, v["client"])
                current = git_ref(cfg.project) == v["ref"]
                state = "ready" if current else "paused"
                if v.get("auto"):
                    from .continuity import Settings, EVENTS

                    hooks = Settings(s._doctor.project, v["client"])
                    if any(
                        not isinstance(hooks.servers.get(e), list)
                        or hooks.servers[e].count(v["auto"]["cmd"]) != 1
                        for e in EVENTS
                    ):
                        state = "modified"
                if cfg.servers.get(v["link"]) != v["command"]:
                    state = "modified"
            except (ValueError, OSError, ImportError, RecursionError):
                state = "unverified"
        if v["expires"] <= time.time():
            state = "expired"
        if v.get("revoked"):
            state = "cleanup"
        rows.append(
            dict(
                item=item,
                client=v["client"],
                file=v["file"],
                ref=v["ref"],
                link=v["link"],
                project=Path(v["project"]).name,
                source=v["source"],
                keys=list(v["ids"]),
                expires=v["expires"],
                state=state,
                automatic=bool(v.get("auto")),
            )
        )
    return dict(
        rows=rows,
        available=bool(find_spec("mcp")),
        clients=[c for c in FILES if c != "codex" or find_spec("tomllib")],
    )


def run(s, action, **body):
    with s._guard:
        if s._closed:
            raise ValueError("Closed studio")
        from .continuity import enable

        return {
            "preview": preview,
            "install": install,
            "revoke": revoke,
            "automatic": enable,
        }[action](s, **body)
