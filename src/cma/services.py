"""Manage reviewed local deployments. No user-supplied commands or Git URLs."""

import base64

import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time

from ._mem0_worker import vector
from .backends import PINS
from .provision import _checkout

ORIGINS = {"everos": "EverMind-AI/EverOS", "hindsight": "hindsightai/hindsight"}
ENCODING = "fb374d419588a4632f3f557e76b4b70aebbca790"


def _home(root, name):
    if name not in ORIGINS or os.name != "posix" or sys.version_info < (3, 12):
        raise ValueError("Use Python 3.12+ on a POSIX host")
    home = root / "managed" / name
    if home.resolve() != home:
        raise ValueError("Linked service root")
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    return home


def _run(cmd, **kw):
    return subprocess.run(
        cmd,
        check=True,
        timeout=kw.pop("timeout", 480),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        **kw,
    )


def _signature(path):
    """Refuse changed runtimes during startup and removal, never follow venv links."""
    digest = hashlib.sha256()
    for node in sorted(path.rglob("*")):
        if node == path / "ready":
            continue
        info = node.lstat()
        key = node.relative_to(path).as_posix()
        if node.is_symlink():
            value = ["link", os.readlink(node)]
        elif node.is_dir():
            value = ["dir"]
        elif node.is_file():
            with node.open("rb") as f:
                value = ["file", hashlib.file_digest(f, "sha256").hexdigest()]
        else:
            raise ValueError("Unexpected install entry")
        digest.update(json.dumps([key, info.st_mode, value]).encode())
    return digest.hexdigest()


def installed(root):
    found = []
    for name in ORIGINS:
        path = (
            root / "managed" / name / (PINS[name] + "-" + sys.implementation.cache_tag)
        )
        if path.resolve() == path and (path / "ready").is_file():
            found.append(name)
    return found


def _check(path, name):
    marker = path / "ready"
    if (
        path.resolve() != path
        or marker.is_symlink()
        or marker.read_text() != PINS[name] + " " + _signature(path)
    ):
        raise ValueError("Runtime changed")


def _lock(stack, home):
    import fcntl

    path = home / "running.lock"
    if path.is_symlink():
        raise ValueError("Linked lock")
    lock = stack.enter_context(path.open("a+"))
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)


def uninstall(root, name):
    from contextlib import ExitStack

    home = _home(root, name)
    path = home / (PINS[name] + "-" + sys.implementation.cache_tag)
    with ExitStack() as stack:
        _lock(stack, home)
        _check(path, name)
        with tempfile.TemporaryDirectory(dir=home) as tmp:
            path.rename(Path(tmp) / "removed")


def install(home, name):
    target = home / (PINS[name] + "-" + sys.implementation.cache_tag)
    if target.is_symlink():
        raise ValueError("Linked install")
    if (target / "ready").is_file():
        _check(target, name)
        return target
    if target.exists():
        raise ValueError("Partial installation")
    with tempfile.TemporaryDirectory(dir=home) as d:
        path = Path(d) / "runtime"
        src = path / "official"
        src.mkdir(parents=True)
        packages = (
            ["hindsight-api-slim", "hindsight-clients/python"]
            if name == "hindsight"
            else ["src"]
        )
        _checkout(
            src, "https://github.com/" + ORIGINS[name] + ".git", PINS[name], packages
        )
        uv = shutil.which("uv")
        if uv:
            _run([uv, "venv", "--no-config", "--python", sys.executable, path / "venv"])
        else:
            _run([sys.executable, "-I", "-m", "venv", path / "venv"])
        py = path / "venv/bin/python"
        pip = (
            [uv, "pip", "install", "--no-config", "--python", py]
            if uv
            else [py, "-I", "-m", "pip", "install"]
        )
        if name == "everos":
            cache = (
                Path(
                    os.environ.get(
                        "TIKTOKEN_CACHE_DIR", tempfile.gettempdir() + "/data-gym-cache"
                    )
                )
                / ENCODING
            )
            if (
                cache.is_file()
                and hashlib.sha256(cache.read_bytes()).hexdigest()
                == "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"
            ):
                (src / "build").mkdir(exist_ok=True)
                shutil.copyfile(cache, src / "build/o200k_base.tiktoken")
            args = [src]
        else:
            args = [src / p for p in packages] + ["pg0-embedded==0.18.1"]
        _run([*pip, *args], cwd=d)
        (path / "ready").write_text(PINS[name] + " " + _signature(path))
        path.rename(target)
    return target


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _healthy(port):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        conn.request("GET", "/health")
        return conn.getresponse().status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


class Embed(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        if (
            self.path != "/v1/embeddings"
            or not 0 < length < 4194304
            or self.headers.get("Authorization") != "Bearer " + self.server.token
        ):
            self.send_error(403)
            return
        payload = json.loads(self.rfile.read(length))
        texts = payload["input"]
        if isinstance(texts, str):
            texts = [texts]

        def encode(x):
            v = vector(x)[:384]
            return (
                base64.b64encode(struct.pack("<384f", *v)).decode()
                if payload.get("encoding_format") == "base64"
                else v
            )

        data = [
            dict(index=i, embedding=encode(x), object="embedding")
            for i, x in enumerate(texts)
        ]
        body = json.dumps(
            dict(
                data=data,
                object="list",
                model="local",
                usage=dict(prompt_tokens=0, total_tokens=0),
            )
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(20)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def _postgres(stack, home, venv, env):
    pg = next(venv.glob("lib/python*/site-packages/pg0/bin/pg0"))
    secret = home / "db.secret"
    if not secret.exists():
        with secret.open("x") as f:
            secret.chmod(0o600)
            f.write(secrets.token_hex(32))
    password = secret.read_text()
    if not re.fullmatch("[a-f0-9]{64}", password):
        raise ValueError("Invalid database credentials")
    db_port = port()
    options = dict(env=dict(env, PG0_PASSWORD=password), cwd=home, timeout=90)
    _run(
        [
            pg,
            "start",
            "--name",
            "cma",
            "-p",
            str(db_port),
            "-c",
            "listen_addresses=127.0.0.1",
            "-c",
            "unix_socket_directories=",
        ],
        **options,
    )
    stack.callback(_run, [pg, "stop", "--name", "cma"], **options)
    return f"postgresql://postgres:{password}@127.0.0.1:{db_port}/postgres"


def validate(url, model):
    if (
        not re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/v1", url)
        or int(url.split(":")[-1].split("/")[0]) > 65535
        or not re.fullmatch(r"[\w./:-]{1,144}", model)
    ):
        raise ValueError("Use a local OpenAI-compatible model")
    conn = http.client.HTTPConnection(
        "127.0.0.1", int(url.split(":")[-1].split("/")[0]), timeout=5
    )
    try:
        conn.request("GET", "/v1/models")
        resp = conn.getresponse()
        if resp.status != 200 or model not in {
            r["id"] for r in json.loads(resp.read(2**20))["data"]
        }:
            raise ValueError("Check local model ID")
    finally:
        conn.close()


def launch(stack, root, name, url, model):
    validate(url, model)
    home = _home(root, name)
    _lock(stack, home)
    for file in ("db.secret", "last.log", "store", ".pg0"):
        target = home / file
        if target.is_symlink() or (target.is_file() and target.stat().st_nlink != 1):
            raise ValueError("Linked service path")
    runtime = install(home, name)
    venv = runtime / "venv"
    py = venv / "bin/python"
    env = dict(
        HOME=str(home),
        PATH=str(venv / "bin") + os.pathsep + os.defpath,
        LANG="C.UTF-8",
        NO_PROXY="localhost,127.0.0.1",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        HF_HUB_OFFLINE="1",
        OPENBLAS_NUM_THREADS="1",
        PYTHONDONTWRITEBYTECODE="1",
    )
    p = port()
    args = [py, "-I", "-B"]
    if name == "hindsight":
        db = _postgres(stack, home, venv, env)
        embed = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), Embed))
        embed.token = secrets.token_hex(24)
        threading.Thread(target=embed.serve_forever, daemon=True).start()
        stack.callback(embed.shutdown)
        env.update(
            HINDSIGHT_API_LLM_TIMEOUT="460",
            HINDSIGHT_API_HOST="127.0.0.1",
            HINDSIGHT_API_PORT=str(p),
            HINDSIGHT_API_DATABASE_URL=db,
            HINDSIGHT_API_LLM_PROVIDER="openai",
            HINDSIGHT_API_LLM_BASE_URL=url,
            HINDSIGHT_API_LLM_MODEL=model,
            HINDSIGHT_API_LLM_API_KEY="offline",
            HINDSIGHT_API_EMBEDDINGS_PROVIDER="openai",
            HINDSIGHT_API_EMBEDDINGS_OPENAI_API_KEY=embed.token,
            HINDSIGHT_API_EMBEDDINGS_OPENAI_BASE_URL=f"http://127.0.0.1:{embed.server_port}/v1",
            HINDSIGHT_API_EMBEDDINGS_OPENAI_DIMENSIONS="384",
            HINDSIGHT_API_EMBEDDINGS_OPENAI_MODEL="local",
            HINDSIGHT_API_RERANKER_PROVIDER="rrf",
            HINDSIGHT_API_MCP_ENABLED="false",
            HINDSIGHT_API_WORKER_ENABLED="false",
            HINDSIGHT_API_SKIP_LLM_VERIFICATION="true",
        )
        args += [venv / "bin/hindsight-api"]
    else:
        env.update(
            EVEROS_LLM__API_KEY="offline",
            EVEROS_LLM__TIMEOUT_SECONDS="460",
            EVEROS_LLM__LANGUAGE__TIMEOUT_SECONDS="460",
            EVEROS_LLM__MODEL=model,
            EVEROS_LLM__BASE_URL=url,
        )
        data = home / "store"
        cli = venv / "bin/everos"
        if not data.exists():
            with tempfile.TemporaryDirectory(dir=home) as tmp:
                stage = Path(tmp) / "data"
                _run([*args, cli, "init", "--root", stage], env=env, cwd=home)
                (stage / "ome.toml").write_text(
                    "".join(
                        f"[strategies.{k}]\nenabled = false\n"
                        for k in (
                            "extract_user_profile",
                            "split_episode_by_owner",
                            "summarize_episode",
                        )
                    )
                )
                stage.rename(data)
        args += [
            cli,
            "server",
            "start",
            "--host",
            "127.0.0.1",
            "--port",
            str(p),
            "--root",
            data,
        ]
    with (home / "last.log").open("wb") as log:
        os.chmod(log.name, 0o600)
        proc = subprocess.Popen(
            args,
            cwd=home,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    stack.callback(_stop, proc)
    deadline = time.monotonic() + 180
    while proc.poll() is None and time.monotonic() < deadline:
        if _healthy(p):
            return proc, p
        time.sleep(0.5)
    raise RuntimeError("Local service failed readiness check")
