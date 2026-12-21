"""Native integrations. Each caller owns its client, credentials and data retention."""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from .client import _valid
from .native import _check_client, _check_limit, _scope

PINS = {
    "hindsight": "924e61eedfd0086c6031fd62fbd7c25cdfb15da4",
    "everos": "d38fcd236bfe5c548220ccfcb9c4d9e0dc42bf27",
    "memcog": "fff97b2d419039f083a0f27802e62e650d3b0fdc",
}


def namespace(user_id, thread_id):
    """Stable and unambiguous even for Unicode and separator-containing IDs."""
    raw = json.dumps(
        _scope(user_id, thread_id), ensure_ascii=False, separators=(",", ":")
    )
    return "ocma-" + hashlib.sha256(raw.encode()).hexdigest()[:32]


def _row(engine, scope, key, text, score=None):
    row = dict(
        id=_valid(key, "source ID"),
        memory=_valid(text, "memory"),
        user_id=scope[0],
        thread_id=scope[1],
        provider=engine,
    )
    if score is not None:
        if type(score) not in (int, float) or not math.isfinite(score):
            raise ValueError("Invalid upstream score")
        row["score"] = score
    return row


def _page(rows, limit):
    if len(set(row["id"] for row in rows)) != len(rows):
        raise ValueError("Duplicate upstream ID")
    return dict(results=rows[:limit])


class WriteUnconfirmed(RuntimeError):
    """An upstream session may have persisted. Inspect it before another write."""

    def __init__(self, provider, session_id):
        if (
            provider not in ("everos", "memcog", "http", "hindsight")
            or len(session_id) != 32
            or any(c not in "0123456789abcdef" for c in session_id)
        ):
            raise ValueError("Unexpected provider write reference")
        self.provider = provider
        self.session_id = session_id
        super().__init__(
            f"{provider} session {session_id} may be partially written. Inspect before retrying."
        )


class HindsightSession:
    """Keep the synchronous official SDK and its aiohttp session on one event loop.

    Use one context per server configuration. Construct it in the serving process.
    """

    def __init__(self, **options):
        import asyncio
        from concurrent.futures import ThreadPoolExecutor
        from threading import Lock

        from hindsight_client import Hindsight

        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hindsight")
        self._lock = Lock()
        self._closed = False

        def start():
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            try:
                return Hindsight(**options)
            except BaseException:
                self._loop.close()
                raise

        try:
            self._sdk = self._pool.submit(start).result()
        except BaseException:
            self._pool.shutdown()
            raise

    def _call(self, method, options):
        with self._lock:
            if self._closed:
                raise RuntimeError("Closed Hindsight session")
            pending = self._pool.submit(method, **options)
        return pending.result()

    def retain(self, **options):
        return self._call(self._sdk.retain, options)

    def recall(self, **options):
        return self._call(self._sdk.recall, options)

    def close(self):
        def shutdown():
            try:
                self._sdk.close()
            finally:
                self._loop.close()

        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                self._pool.submit(shutdown).result()
            finally:
                self._pool.shutdown()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class HindsightEngine:
    name = "hindsight"

    def __init__(self, client):
        _check_client(client, ("retain", "recall"))
        self.client = client

    def add(self, text, *, user_id, thread_id="default"):
        bank = namespace(user_id, thread_id)
        mid = uuid4().hex
        response = self.client.retain(
            bank_id=bank,
            content=_valid(text, "text"),
            document_id=mid,
            tags=[bank],
            metadata={"opencma_scope": bank},
        )
        if (
            not getattr(response, "success", False)
            or getattr(response, "bank_id", None) != bank
        ):
            raise RuntimeError("Hindsight did not accept the document")
        usage = getattr(response, "usage", None)
        return dict(
            results=[dict(id=mid, event="RETAIN", kind="document")],
            usage=usage.model_dump() if usage else None,
        )

    def search(self, query, *, user_id, thread_id="default", limit=5):
        _check_limit(limit)
        scope = _scope(user_id, thread_id)
        bank = namespace(*scope)
        try:
            result = self.client.recall(
                bank_id=bank,
                query=_valid(query, "query"),
                tags=[bank],
                tags_match="all_strict",
                max_tokens=1500,
            )
        except Exception as exc:
            # The SDK returns a bank-specific 404 on first read, before retain.
            # Never normalize an unrelated missing endpoint or a denied request.
            if getattr(exc, "status", None) == 404:
                try:
                    details = json.loads(getattr(exc, "body", ""))
                except (TypeError, ValueError):
                    details = None
                if details == {"detail": f"Bank '{bank}' not found"}:
                    return {"results": []}
            raise
        rows = []
        for hit in result.results:
            if (
                bank not in (hit.tags or [])
                or (hit.metadata or {}).get("opencma_scope", bank) != bank
            ):
                raise PermissionError("Unexpected Hindsight bank tag")
            rows.append(_row(self.name, scope, hit.id, hit.text))
        return _page(rows, limit)


class EverOSEngine:
    """EverOS local HTTP API v2. A client has its base URL and auth set by the host."""

    name = "everos"

    def __init__(self, client):
        _check_client(client, ("post",))
        self.client = client

    def _post(self, operation, **body):
        r = self.client.post("/api/v2/memory/" + operation, json=body)
        r.raise_for_status()
        return r.json()["data"]

    def add(self, text, *, user_id, thread_id="default"):
        owner = namespace(user_id, thread_id)
        sid = uuid4().hex
        opts = dict(app_id="opencma", project_id=owner, session_id=sid)
        text = _valid(text, "text")
        try:
            data = self._post(
                "add",
                **opts,
                messages=[
                    dict(
                        sender_id=owner,
                        role="user",
                        timestamp=time.time_ns() // 1000000,
                        content=text,
                    )
                ],
            )
        except Exception as exc:
            raise WriteUnconfirmed(self.name, sid) from exc
        if not isinstance(data, dict) or data.get("message_count") != 1:
            raise WriteUnconfirmed(self.name, sid)
        # Session ID is returned on partial success. Never retry a write blindly.
        try:
            flushed = self._post("flush", **opts)
            state = flushed["status"]
        except Exception as exc:
            raise WriteUnconfirmed(self.name, sid) from exc
        return dict(
            results=[
                dict(
                    id=sid,
                    event="FLUSH",
                    kind="session",
                    status=state,
                    search_visibility="unverified",
                )
            ]
        )

    def search(self, query, *, user_id, thread_id="default", limit=5):
        _check_limit(limit)
        scope = _scope(user_id, thread_id)
        owner = namespace(*scope)
        data = self._post(
            "search",
            user_id=owner,
            app_id="opencma",
            project_id=owner,
            query=_valid(query, "query"),
            method="keyword",
            top_k=limit,
        )
        hits = data["episodes"]
        rows = []
        for item in hits:
            if (item.get("user_id"), item.get("app_id"), item.get("project_id")) != (
                owner,
                "opencma",
                owner,
            ):
                raise PermissionError("Unexpected EverOS scope")
            rows.append(
                _row(self.name, scope, item["id"], item["episode"], item["score"])
            )
        return _page(rows, limit)


class MemCogClient:
    """One worker per operation prevents cross-request mutation of global STORE_ROOT."""

    name = "memcog"

    def __init__(
        self,
        checkout,
        storage,
        *,
        python=sys.executable,
        base_url=None,
        model=None,
        timeout=600,
        max_tokens=1200,
    ):
        self.checkout = Path(checkout).resolve(strict=True)
        self.storage = Path(storage).resolve()
        self.python = os.path.abspath(python)
        if sys.version_info[:2] < (3, 12) and self.python == os.path.abspath(
            sys.executable
        ):
            raise ValueError("Use a Python 3.12+ MemCog worker")
        if (
            type(max_tokens) is not int
            or not 1 <= max_tokens <= 32768
            or type(timeout) is not int
            or not 1 <= timeout <= 3600
        ):
            raise ValueError("Invalid MemCog request bounds")
        if base_url is not None:
            url = urlsplit(base_url)
            if (
                url.hostname not in {"localhost", "127.0.0.1", "::1"}
                or url.scheme != "http"
                or url.username
                or url.password
                or url.fragment
                or url.query
            ):
                raise ValueError("Supply a trusted loopback model URL")
            _valid(model, "model")
        self.base_url = base_url
        self.model = model
        self.max_tokens = max_tokens
        self.timeout = timeout
        self._check()

    @property
    def supported_operations(self):
        return ("search", "answer", "add") if self.base_url else ("search",)

    def _check(self):
        def git(*args):
            return subprocess.check_output(
                ["git", "-C", str(self.checkout), *args], text=True, timeout=20
            ).strip()

        if git("rev-parse", "HEAD") != PINS["memcog"] or git(
            "status", "--porcelain", "--untracked-files=all", "--", "src"
        ):
            raise ValueError("Expected the pinned, clean MemCog checkout")
        if not (self.checkout / "src/store_build/pipeline.py").is_file():
            raise ValueError("Missing MemCog sources")

    def _run(self, op, scope, text, limit=5):
        self._check()
        if op != "search" and self.base_url is None:
            raise ValueError("MemCog generation requires an explicit model endpoint")
        root = self.storage / namespace(*scope)
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if root.is_symlink() or root.resolve().parent != self.storage:
            raise PermissionError("Unexpected MemCog store")
        req = dict(
            op=op,
            text=text,
            session=uuid4().hex,
            model=self.model,
            url=self.base_url,
            src=str(self.checkout / "src"),
            timeout=self.timeout,
            max_tokens=self.max_tokens,
            limit=limit,
        )
        child_env = dict(
            HOME=str(root),
            LANG="C.UTF-8",
            PATH=os.defpath,
            NO_PROXY="localhost,127.0.0.1,::1",
        )
        # Serialize file-based agent writes even across SDK processes.
        import fcntl

        with (root / ".opencma.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                process = subprocess.run(
                    [
                        self.python,
                        "-I",
                        "-B",
                        str(Path(__file__).with_name("_memcog_worker.py")),
                    ],
                    input=json.dumps(req),
                    text=True,
                    capture_output=True,
                    cwd=root,
                    env=child_env,
                    timeout=self.timeout,
                )
            except subprocess.TimeoutExpired as exc:
                if op == "add":
                    raise WriteUnconfirmed(self.name, req["session"]) from exc
                raise
        if process.returncode:
            if op == "add":
                raise WriteUnconfirmed(self.name, req["session"])
            raise RuntimeError(
                f"MemCog worker failed during {op}. Check worker dependencies, provider and store."
            )
        return json.loads(process.stdout)

    def add(self, text, *, user_id, thread_id="default"):
        messages = text if isinstance(text, list) else [dict(role="user", content=text)]
        if not messages or any(
            not isinstance(m, dict)
            or set(m) != {"role", "content"}
            or m["role"] not in ("user", "assistant")
            for m in messages
        ):
            raise ValueError("Expected text or a list of role/content pairs")
        for m in messages:
            _valid(m["content"], "content")
        return self._run("add", _scope(user_id, thread_id), messages)

    def search(self, query, *, user_id, thread_id="default", limit=5):
        _check_limit(limit)
        scope = _scope(user_id, thread_id)
        hits = self._run("search", scope, _valid(query, "query"), limit)
        return _page(
            [_row(self.name, scope, x["id"], x["memory"], x["score"]) for x in hits],
            limit,
        )

    def answer(self, query, *, user_id, thread_id="default"):
        return self._run("answer", _scope(user_id, thread_id), _valid(query, "query"))
