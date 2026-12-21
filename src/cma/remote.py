"""Optional HTTP transport for the scoped MemoryRouter interface."""

from __future__ import annotations

import math
from urllib.parse import urlsplit

from .backends import WriteUnconfirmed
from .router import ROUTER_API


class RouterClient:
    """Use one host-issued grant. A request cannot override its identity."""

    def __init__(self, base_url, *, token, timeout=60):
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
        import httpx

        self._http = httpx.Client(
            base_url=base_url.rstrip("/") + "/v1/",
            headers={"Authorization": "Bearer " + token},
            timeout=timeout,
            trust_env=False,
            follow_redirects=False,
        )

    def _request(self, path, body=None):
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
            info = data if path == "engines" else data.get("routing")
            if not isinstance(info, dict) or info.get("api_version") != ROUTER_API:
                raise ValueError("Unexpected router API")
        return data

    def catalog(self):
        return self._request("engines")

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
