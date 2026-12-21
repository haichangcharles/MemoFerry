"""Read-only declarative mapping for JSON search services. No expression language."""

import re
from urllib.parse import urlsplit

from .native import _check_limit, _scope
from .provider_api import checked_page


def endpoint(value, allowed_hosts=()):
    if not isinstance(value, str) or any(c.isspace() or c == "\\" for c in value):
        raise ValueError("Invalid endpoint")
    url = urlsplit(value)
    if (
        not url.hostname
        or url.scheme not in ("https", "http")
        or url.username is not None
        or url.password is not None
        or url.query
        or url.fragment
        or url.port == 0
    ):
        raise ValueError("Invalid endpoint")
    if url.hostname not in ("127.0.0.1", "localhost", "::1") and (
        url.scheme != "https" or url.hostname not in allowed_hosts
    ):
        raise ValueError("External hosts need explicit HTTPS authorization")
    return value.rstrip("/")


def _path(path):
    if not isinstance(path, str) or not re.fullmatch(
        r"[A-Za-z][A-Za-z0-9_-]{0,62}(\.[A-Za-z][A-Za-z0-9_-]{0,62}){0,5}", path
    ):
        raise ValueError("Use a simple JSON field path")
    return path.split(".")


def _read(data, path):
    for part in _path(path):
        if not isinstance(data, dict) or part not in data:
            raise ValueError("Missing result field")
        data = data[part]
    return data


class JsonSearch:
    """Map a single POST endpoint. The source must return verifiable scope fields."""

    name = "http"
    supported_operations = ("search",)

    def __init__(
        self,
        *,
        url,
        token="",
        query="query",
        user="user_id",
        thread="thread_id",
        count="limit",
        results="results",
        text="memory",
        key="id",
        result_user="user_id",
        result_thread="thread_id",
        allowed_hosts=(),
    ):
        import httpx

        self.url = endpoint(url, allowed_hosts)
        self.keys = [query, user, thread, count]
        self.results = results
        self.columns = {
            "id": key,
            "memory": text,
            "user_id": result_user,
            "thread_id": result_thread,
        }
        if len(set(self.keys)) != 4 or any(len(_path(k)) != 1 for k in self.keys):
            raise ValueError("Four distinct JSON request keys required")
        for path in [results, *self.columns.values()]:
            _path(path)
        self.client = httpx.Client(
            headers={"Authorization": "Bearer " + token} if token else {},
            trust_env=False,
            follow_redirects=False,
            timeout=15,
        )

    def search(self, query, *, user_id, thread_id="default", limit=5):
        import json

        _check_limit(limit)
        scope = _scope(user_id, thread_id)
        body = dict(zip(self.keys, [query, user_id, thread_id, limit]))
        with self.client.stream("POST", self.url, json=body) as response:
            response.raise_for_status()
            raw = bytearray()
            for part in response.iter_bytes(65536):
                raw.extend(part)
                if len(raw) > 4 * 1024 * 1024:
                    raise ValueError("Search response too large")
        hits = _read(json.loads(raw), self.results)
        if not isinstance(hits, list) or len(hits) > limit:
            raise ValueError("Unexpected results")
        rows = [{k: _read(hit, v) for k, v in self.columns.items()} for hit in hits]
        return checked_page({"results": rows}, self.name, scope, limit)

    def close(self):
        self.client.close()
