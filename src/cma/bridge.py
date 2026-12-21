"""Local bridge v1. The parent never imports a draft, adapter or its dependencies."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .backends import namespace
from .client import _valid
from .lifecycle import identifier
from .native import _check_limit
from .provider_api import BUILTINS, checked_page, discover_providers, provider_name

_GUIDE = """# Offline adapter workspace
Propose a single UTF-8 adapter.py. Implement handle(request) returning a list.
add gets {"op":"add","text":"..."} and returns [{"id":"stable-id"}].
search gets {"op":"search","query":"...","limit":5} and returns at most limit
objects with exactly id and memory (text). Persist under /data only. Each call
is a new offline system Python process. No SDK, secrets or global site packages.
Import your pinned pure Python packages from /app/vendor. Scope is mounted by
the parent. Never patch OpenCMA or upstream. Report unsupported semantics.
The editor reads /app/adapter.py and /app/vendor. Write only /tmp/adapter.py.
Review the proposed file and dependencies before accepting its digest.
"""
_EDITOR = """
import contextlib, pathlib, shutil, sys
p = pathlib.Path('/tmp/adapter.py')
shutil.copyfile('/app/adapter.py',p)
with contextlib.redirect_stdout(sys.stderr):
    exec(compile(sys.stdin.buffer.read(), 'edit.py', 'exec'), {})
proposal = p.read_bytes()
compile(proposal.decode('utf8'), 'adapter.py', 'exec')
sys.stdout.buffer.write(proposal)
"""
_RUN = """
import contextlib,json,sys
sys.path[:0] = ['/app','/app/vendor']
with contextlib.redirect_stdout(sys.stderr):
    import adapter
    result = adapter.handle(json.load(sys.stdin))
print(json.dumps(result,allow_nan=False))
"""
_MAX = 1024 * 1024


def available():
    """Prerequisites only. The disposable check also verifies namespace permissions."""
    return sys.platform == "linux" and all(
        os.access("/usr/bin/" + p, os.X_OK)
        for p in ("bwrap", "unshare", "prlimit", "python3")
    )


def _run(app, payload, *, data=None, timeout=12):
    if not available():
        raise RuntimeError("Bridge isolation unavailable. Use a supported Linux host.")
    # Create the empty network namespace before bubblewrap so even lo stays down.
    command = [
        "/usr/bin/prlimit",
        "--as=536870912",
        "--fsize=16777216",
        "--cpu=8",
        "--nofile=128",
        "--",
        "/usr/bin/unshare",
        "-Urn",
        "/usr/bin/bwrap",
        "--unshare-user",
        "--unshare-pid",
        "--unshare-uts",
        "--unshare-ipc",
        "--die-with-parent",
        "--new-session",
        "--cap-drop",
        "ALL",
        "--ro-bind",
        "/usr/bin",
        "/usr/bin",
        "--ro-bind",
        "/usr/lib",
        "/usr/lib",
        "--symlink",
        "usr/bin",
        "/bin",
        "--symlink",
        "usr/lib",
        "/lib",
    ]
    if Path("/usr/lib64").exists():
        command += [
            "--ro-bind",
            "/usr/lib64",
            "/usr/lib64",
            "--symlink",
            "usr/lib64",
            "/lib64",
        ]
    command += ["--dev", "/dev", "--tmpfs", "/tmp", "--ro-bind", str(app), "/app"]
    if data is not None:
        command += ["--bind", str(data), "/data"]
    command += [
        "--chdir",
        "/tmp",
        "--remount-ro",
        "/",
        "--",
        "/usr/bin/python3",
        "-I",
        "-B",
        "-S",
        "-c",
        _EDITOR if data is None else _RUN,
    ]
    if len(payload) > _MAX:
        raise ValueError("Bridge request too large")
    # Bound output on disk, and never relay arbitrary stderr or traceback text.
    with tempfile.TemporaryFile() as out:
        result = subprocess.run(
            command,
            cwd="/",
            env={"HOME": "/tmp", "PATH": "/usr/bin", "LANG": "C.UTF-8"},
            input=payload,
            stdout=out,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
        )
        out.seek(0)
        raw = out.read(_MAX + 1)
    if result.returncode or not raw or len(raw) > _MAX:
        raise RuntimeError(
            "Bridge subprocess failed. Check namespaces, adapter and dependencies."
        )
    return raw


def _write(path, raw):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(raw)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _tree(folder, dest=None):
    """Hash the exact bytes copied. No links, compiled code or installation hooks."""
    digest = hashlib.sha256(b"opencma.offline.v1")
    size = 0
    for i, path in enumerate(sorted(folder.rglob("*"))):
        if path.is_symlink() or i >= 4096:
            raise ValueError("Unsafe or oversized bridge tree")
        if path.is_dir():
            continue
        if not path.is_file() or path.suffix != ".py" or path.stat().st_nlink != 1:
            raise ValueError("Bridge snapshots accept regular Python sources only")
        size += path.stat().st_size
        if size > 32 * _MAX:
            raise ValueError("Oversized bridge tree")
        rel = path.relative_to(folder)
        raw = path.read_bytes()
        digest.update(str(rel).encode() + b"\0" + hashlib.sha256(raw).digest())
        if dest:
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            (dest / rel).write_bytes(raw)
    return digest.hexdigest()


def _directory(parent, name):
    path = parent / name
    if path.is_symlink():
        raise ValueError("Linked bridge directory")
    return path


class Bridge:
    """Operator-owned workspace. A draft never receives live data before activation."""

    def __init__(self, root, name):
        if provider_name(name) in BUILTINS | {"remote", "http", "otter"}:
            raise ValueError("Reserved bridge name")
        self.name = name
        self.home = _directory(
            _directory(Path(root).expanduser().resolve(), "bridges"), name
        )
        self.draft = _directory(self.home, "draft")
        self.versions = _directory(self.home, "versions")
        self.data = _directory(self.home, "data")
        self.marker = self.home / "active"

    @contextmanager
    def lock(self):
        if not available():
            raise RuntimeError("Offline bridge requires Linux and bubblewrap")
        import fcntl

        with (self.home / ".lock").open("a+b") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield

    def init(self, vendors=(), *, adapter=None):
        if self.home.exists():
            raise FileExistsError("Use a new bridge name")
        self.home.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.home.parent) as temp:
            home = Path(temp) / "new"
            draft = home / "draft"
            (draft / "vendor").mkdir(parents=True)
            (home / "AGENTS.md").write_text(_GUIDE, encoding="utf8")
            (draft / "adapter.py").write_bytes(
                Path(__file__).with_name("_bridge_starter.py").read_bytes()
                if adapter is None
                else adapter
            )
            for package in vendors:
                src = Path(package)
                if not src.name.isidentifier() or src.is_symlink() or not src.is_dir():
                    raise ValueError("Pass the path of a Python package")
                target = draft / "vendor" / src.name
                target.mkdir()
                for file in src.rglob("*.py"):
                    if file.is_symlink() or not file.is_file():
                        raise ValueError("Invalid package source")
                    out = target / file.relative_to(src)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(file, out)
            _tree(draft)
            home.rename(self.home)
        return {"workspace": str(self.home), "entry": "draft/adapter.py"}

    def edit(self, script):
        """Run generated editor code in tmpfs. Only a bounded draft may come back."""
        with self.lock():
            _tree(self.draft)
            proposal = _run(self.draft, script)
            _write(self.draft / "adapter.py", proposal)
            return {
                "draft": str(self.draft / "adapter.py"),
                "sha256": _tree(self.draft),
            }

    def active(self):
        if self.marker.is_symlink():
            raise ValueError("Invalid marker")
        if not self.marker.exists():
            return None
        pin = self.marker.read_text(encoding="ascii")
        if not re.fullmatch("[a-f0-9]{64}", pin):
            raise ValueError("Invalid pin")
        return pin

    def verify(self, expected=None, *, restore=False):
        from .pdk import check_native

        with self.lock(), tempfile.TemporaryDirectory(dir=self.home) as tmp:
            self.versions.mkdir(exist_ok=True)
            app = Path(tmp) / "app"
            app.mkdir()
            source = self.draft
            if restore:
                if not expected or not re.fullmatch("[a-f0-9]{64}", expected):
                    raise ValueError("Expected a snapshot digest")
                source = _directory(self.versions, expected)
            pin = _tree(source, app)
            if expected is not None and expected != pin:
                raise ValueError("Draft changed. Review and check it again.")
            result = check_native(_Worker(self.name, app, Path(tmp) / "probe"))
            if expected is not None:
                if self.name in {p["name"] for p in discover_providers()}:
                    raise ValueError("Already installed as a provider")
                version = _directory(self.versions, pin)
                if version.exists():
                    if _tree(version) != pin:
                        raise ValueError("Corrupt bridge version")
                else:
                    app.rename(version)
                _write(self.marker, pin.encode("ascii"))
            return dict(result, sha256=pin, enabled=expected is not None)

    def disable(self, *, remove_code=False):
        with self.lock():
            self.marker.unlink(missing_ok=True)
            if remove_code and self.versions.is_dir():
                shutil.rmtree(self.versions)
            return self.status()

    def status(self):
        return dict(
            name=self.name,
            active=self.active(),
            workspace=str(self.home),
            versions=sorted(
                p.name
                for p in self.versions.glob("*")
                if re.fullmatch("[a-f0-9]{64}", p.name)
            ),
            draft=self.draft.is_dir(),
            retained_scopes=sum(1 for _ in self.data.glob("ocma-*")),
        )

    def open(self, pin):
        if not pin or self.active() != pin:
            raise ValueError("Bridge disabled or superseded")
        app = _directory(self.versions, pin)
        if not available() or _tree(app) != pin:
            raise ValueError("Bridge runtime unavailable or changed")
        return _Worker(self.name, app, self.data, self, pin)


class _Worker:
    supported_operations = ("search", "add")

    def __init__(self, name, app, data, bridge=None, pin=None):
        self.name, self.app, self.data, self.bridge, self.pin = (
            name,
            app,
            data,
            bridge,
            pin,
        )

    def _invoke(self, user, thread, request):
        from contextlib import nullcontext

        with self.bridge.lock() if self.bridge else nullcontext():
            if self.bridge and (
                self.bridge.active() != self.pin or _tree(self.app) != self.pin
            ):
                raise ValueError("Bridge disabled or changed")
            path = _directory(self.data, namespace(user, thread))
            path.mkdir(parents=True, exist_ok=True, mode=0o700)
            raw = _run(self.app, json.dumps(request).encode(), data=path)
        rows = json.loads(raw)
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("Invalid bridge response")
        return rows

    def add(self, text, *, user_id, thread_id="default"):
        rows = self._invoke(
            user_id, thread_id, dict(op="add", text=_valid(text, "text"))
        )
        if len(rows) != 1 or set(rows[0]) != {"id"}:
            raise ValueError("Expected one write receipt")
        return {
            "results": [
                {
                    "id": identifier(rows[0]["id"]),
                    "user_id": user_id,
                    "thread_id": thread_id,
                }
            ]
        }

    def search(self, query, *, user_id, thread_id="default", limit=5):
        _check_limit(limit)
        rows = self._invoke(
            user_id,
            thread_id,
            dict(op="search", query=_valid(query, "query"), limit=limit),
        )
        if any(set(row) != {"id", "memory"} for row in rows):
            raise ValueError("Invalid bridge fields")
        return checked_page(
            {
                "results": [
                    dict(row, user_id=user_id, thread_id=thread_id) for row in rows
                ]
            },
            self.name,
            (user_id, thread_id),
            limit,
        )
