"""Optional HTTP transport for the scoped MemoryRouter interface."""

from __future__ import annotations

import math
from urllib.parse import urlsplit

from .backends import WriteUnconfirmed
from .router import ROUTER_API


class RouterClient:
    """Use one host-issued grant. A request cannot override its identity."""

    def __init__(self, base_url, *, token, timeout=60, engine=None):
        from .router import _name

        self.engine = _name(engine) if engine is not None else None
        if not isinstance(base_url, str) or any(
            c.isspace() or c == "\\" for c in base_url
        ):
            raise ValueError("Expected an HTTPS endpoint or loopback HTTP")
        url = urlsplit(base_url)
        if (
            not url.hostname
            or url.username is not None
            or url.password is not None
            or url.query
            or url.fragment
            or (
                url.scheme != "https"
                and not (
                    url.scheme == "http"
                    and url.hostname in ("127.0.0.1", "localhost", "::1")
                )
            )
        ):
            raise ValueError("Expected an HTTPS endpoint or loopback HTTP")
        if (
            not isinstance(token, str)
            or len(token) < 24
            or not token.isascii()
            or not token.isprintable()
            or " " in token
        ):
            raise ValueError("Expected a router credential")
        if (
            type(timeout) not in (int, float)
            or not 0 < timeout <= 3600
            or not math.isfinite(timeout)
        ):
            raise ValueError("Invalid timeout")
        try:
            import httpx
        except ImportError as error:
            raise ImportError(
                "HTTP routing needs the router extra. Install context-map-agent[router] or .[router] from a checkout."
            ) from error

        self._http = httpx.Client(
            base_url=base_url.rstrip("/") + "/v1/",
            headers={"Authorization": "Bearer " + token},
            timeout=timeout,
            trust_env=False,
            follow_redirects=False,
        )

    def _request(self, path, body=None):
        if (
            path != "feedback"
            and body is not None
            and body.get("engine") is None
            and self.engine is not None
        ):
            body = dict(body, engine=self.engine)
        # All paths are constants. Do not replay writes across redirects.
        response = (
            self._http.get(path) if body is None else self._http.post(path, json=body)
        )
        if path == "memories" and response.status_code == 502:
            try:
                issue = response.json()
            except ValueError:
                issue = None
            if (
                isinstance(issue, dict)
                and issue.get("error") == "write_unconfirmed"
                and isinstance(issue.get("session_id"), str)
            ):
                raise WriteUnconfirmed(issue.get("provider"), issue["session_id"])
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Invalid gateway response")
        if path != "usage":
            info = data if path in ("engines", "feedback") else data.get("routing")
            if not isinstance(info, dict) or info.get("api_version") != ROUTER_API:
                raise ValueError("Unexpected router API")
        return data

    def marketplace(self, query=""):
        r = self._http.get("marketplace", params={"q": query})
        r.raise_for_status()
        return r.json()["packages"]

    def fetch_wheel(self, sha256):
        from .market import MAX_SIZE, _digest, wheel_info

        with self._http.stream("GET", "marketplace/" + _digest(sha256)) as r:
            r.raise_for_status()
            raw = bytearray()
            for block in r.iter_bytes(65536):
                raw.extend(block)
                if len(raw) > MAX_SIZE:
                    raise ValueError("Remote wheel too large")
            info = wheel_info(r.headers["X-Wheel-Name"], raw)
            if info["sha256"] != sha256:
                raise ValueError("Digest mismatch")
            return info, bytes(raw)

    def catalog(self):
        return self._request("engines")

    def feedback(self, receipt, helpful):
        return self._request("feedback", dict(receipt=receipt, helpful=helpful))

    def usage(self):
        return self._request("usage")

    def add(self, text, *, engine=None):
        return self._request("memories", dict(engine=engine, text=text))

    def search(self, query, *, engine=None, limit=5, fallback=(), where=None):
        if not isinstance(fallback, (list, tuple)):
            raise ValueError("Expected explicit fallback routes")
        return self._request(
            "search",
            dict(
                engine=engine,
                query=query,
                limit=limit,
                fallback=list(fallback),
                where=where,
            ),
        )

    def get_all(self, *, engine=None, limit=64, where=None):
        return self._request("list", dict(engine=engine, limit=limit, where=where))

    def answer(self, query, *, engine=None):
        return self._request("answer", dict(engine=engine, query=query))

    def close(self):
        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class RemoteProvider:
    """An API 1 endpoint with a fixed engine and a server-issued scope binding."""

    def __init__(
        self, name, *, base_url, engine, token_env=None, token=None, timeout=60
    ):
        import os

        from .provider_api import OPS, provider_name
        from .router import _name

        self.name = provider_name(name)
        self.engine = _name(engine)
        if (token_env is None) == (token is None):
            raise ValueError("Specify either token_env or token")
        if token_env is not None:
            token = os.environ.get(token_env)
        self.client = RouterClient(base_url, token=token, timeout=timeout)
        try:
            meta = self.client.catalog()
            self.binding = meta["binding"]
            item = meta["engines"][engine]
            self.provider = _name(item["provider"])
            ops = item["operations"]
            if (
                not isinstance(self.binding, str)
                or not self.binding.startswith("ocma-")
                or not isinstance(ops, list)
                or "search" not in ops
                or not set(ops) <= OPS
            ):
                raise ValueError("Invalid remote capabilities")
            self.supported_operations = tuple(ops)
            self.client._http.headers["X-OpenCMA-Scope"] = self.binding
        except BaseException:
            self.close()
            raise

    def validate_scope(self, user_id, thread_id):
        from .backends import namespace

        if namespace(user_id, thread_id) != self.binding:
            raise PermissionError("Remote token scope mismatch")

    def _run(self, op, args, user, thread, limit=None):
        from .native import _check_limit
        from .provider_api import checked_page

        self.validate_scope(user, thread)
        if op not in self.supported_operations:
            raise PermissionError("Remote operation unavailable")
        kw = {"engine": self.engine}
        if limit is not None:
            _check_limit(limit)
            kw["limit"] = limit
        result = getattr(self.client, op)(*args, **kw)
        path = result["routing"]
        if (
            path.get("engine") != self.engine
            or path.get("operation") != op
            or path.get("provider") != self.provider
        ):
            raise PermissionError("Unexpected upstream route")
        if limit is not None:
            rows = checked_page(result, self.provider, (user, thread), limit)["results"]
            result["results"] = [dict(row, provider=self.name) for row in rows]
        return result

    def search(self, query, *, user_id, thread_id="default", limit=5):
        return self._run("search", (query,), user_id, thread_id, limit)

    def get_all(self, *, user_id, thread_id="default", limit=64):
        return self._run("get_all", (), user_id, thread_id, limit)

    def answer(self, query, *, user_id, thread_id="default"):
        return self._run("answer", (query,), user_id, thread_id)

    def add(self, text, *, user_id, thread_id="default"):
        return self._run("add", (text,), user_id, thread_id)

    def close(self):
        self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
