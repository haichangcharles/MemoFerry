"""Install official Mem0 OSS wheels on demand. Own only a local stdio worker."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import RLock

from .native import Mem0Engine

PIN = "mem0ai-2.2.1-qdrant-1.20.1-char-v1"


def _dir(root):
    path = (
        root
        / "services"
        / (PIN + f"-py{sys.version_info.major}{sys.version_info.minor}")
    )
    if path.resolve() != path:
        raise ValueError("Linked service directory")
    return path


def fingerprint(folder):
    entries = {}
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            raise ValueError("Unexpected symlink")
        key = path.relative_to(folder).as_posix()
        if path.is_dir():
            entries[key] = None
        elif path.is_file() and key != "ready":
            entries[key] = hashlib.sha256(path.read_bytes()).hexdigest()
        elif key != "ready":
            raise ValueError("Unexpected service file")
    return hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()


def _lease(folder, exclusive=False):
    import fcntl

    marker = folder / "ready"
    if marker.is_symlink():
        raise ValueError("Unexpected service marker")
    lock = marker.open("r", encoding="ascii")
    try:
        fcntl.flock(
            lock, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB
        )
        return lock
    except BaseException:
        lock.close()
        raise


def uninstall(root):
    folder = _dir(root)
    with _lease(folder, True) as marker:
        if marker.read() != PIN + " " + fingerprint(folder):
            raise ValueError("Preserve modified service directory")
        with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
            folder.rename(Path(tmp) / "verified")


def installed(root):
    folder = _dir(root)
    return (folder / "ready").is_file() and (folder / "lib").is_dir()


def setup(root):
    destination = _dir(root)
    if installed(root):
        return
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if destination.exists():
        raise ValueError("Unexpected service folder")
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp) / "staging"
        lib = stage / "lib"
        uv = shutil.which("uv")
        installer = (
            [uv, "pip", "install", "--python", sys.executable, "--no-config"]
            if uv
            else [
                sys.executable,
                "-I",
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
            ]
        )
        subprocess.run(
            [
                *installer,
                "--only-binary",
                ":all:",
                "--target",
                str(lib),
                "mem0ai==2.2.1",
                "qdrant-client==1.20.1",
                "httpx<1",
            ],
            check=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=360,
            cwd=tmp,
        )
        with Worker(lib, Path(tmp) / "probe") as sdk:
            engine = Mem0Engine(sdk)
            scope = dict(user_id="probe", thread_id="isolated")
            engine.add("Local setup check", **scope)
            rows = engine.search("Local setup check", **scope)["results"]
            if len(rows) != 1 or rows[0]["memory"] != "Local setup check":
                raise ValueError("Local verification failed")
        (stage / "ready").write_text(PIN + " " + fingerprint(stage), encoding="ascii")
        stage.rename(destination)


class Worker:
    def __init__(self, lib, data):
        if data.resolve() != data or lib.resolve() != lib:
            raise ValueError("Unexpected worker path")
        data.mkdir(mode=0o700, parents=True, exist_ok=True)
        if any((data / key).is_symlink() for key in ("index", "history.db")):
            raise ValueError("Linked store")
        self.guard = RLock()
        self.process = subprocess.Popen(
            [
                sys.executable,
                "-I",
                "-S",
                "-B",
                "-u",
                str(Path(__file__).with_name("_mem0_worker.py").resolve()),
                str(lib),
                str(data),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=data,
            env=dict(
                HOME=str(data),
                MEM0_DIR=str(data),
                MEM0_TELEMETRY="False",
                OPENBLAS_NUM_THREADS="1",
                NO_PROXY="127.0.0.1",
                HF_HUB_OFFLINE="1",
                LANG="C.UTF-8",
                PATH=os.defpath,
            ),
        )
        self.pool = ThreadPoolExecutor(max_workers=1)

    def _exchange(self, request):
        self.process.stdin.write(request)
        self.process.stdin.flush()
        return json.loads(self.process.stdout.readline(16 * 1024 * 1024))

    def _call(self, op, args, options):
        with self.guard:
            req = json.dumps(dict(op=op, args=args, options=options)).encode() + b"\n"
            try:
                reply = self.pool.submit(self._exchange, req).result(timeout=60)
            except Exception:
                self.process.kill()
                self.close()
                raise RuntimeError("Check the Mem0 worker before retrying") from None
            if not reply.get("ok"):
                raise RuntimeError("Mem0 could not confirm the operation")
            return reply["data"]

    def add(self, *args, **kw):
        return self._call("add", args, kw)

    def search(self, *args, **kw):
        return self._call("search", args, kw)

    def get_all(self, *args, **kw):
        return self._call("get_all", args, kw)

    def close(self):
        with self.guard:
            try:
                self.process.stdin.close()
            except BrokenPipeError:
                pass
            try:
                self.process.wait(5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.process.stdout.close()
            self.pool.shutdown(wait=True)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def open_local(root, *, data=None):
    if not installed(root):
        raise ValueError("Install the reviewed Mem0 package first")
    folder = _dir(root)
    marker = _lease(folder)
    try:
        if marker.read() != PIN + " " + fingerprint(folder):
            raise ValueError("Local Mem0 install changed")
        worker = Worker(folder / "lib", data or root / "mem0-local")
    except BaseException:
        marker.close()
        raise

    def close():
        try:
            worker.close()
        finally:
            marker.close()

    engine = Mem0Engine(worker)
    engine.close = close
    return engine
