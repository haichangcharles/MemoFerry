"""Declarative mapping for JSON search services. No expression language."""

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
    """Map search and optional same-origin POST writes. The source must return verifiable scope fields."""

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
        write_path="",
        content="text",
        receipt="id",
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
        self.write_url = None
        if write_path:
            if not re.fullmatch(r"/[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*", write_path):
                raise ValueError("Use an absolute path on the search service")
            base = urlsplit(self.url)
            self.write_url = base._replace(path=write_path).geturl()
            if (
                self.write_url == self.url
                or len(_path(content)) != 1
                or content in (user, thread)
            ):
                raise ValueError("Use distinct search, write and identity fields")
            _path(receipt)
            self.content = content
            self.receipt = receipt
            self.supported_operations = ("search", "add")
        self.client = httpx.Client(
            headers={"Authorization": "Bearer " + token} if token else {},
            trust_env=False,
            follow_redirects=False,
            timeout=15,
        )

    def _post(self, url, body):
        import json

        with self.client.stream("POST", url, json=body) as response:
            response.raise_for_status()
            raw = bytearray()
            for part in response.iter_bytes(65536):
                raw.extend(part)
                if len(raw) > 4 * 1024 * 1024:
                    raise ValueError("Service response too large")
        return json.loads(raw)

    def add(self, text, *, user_id, thread_id="default"):
        from uuid import uuid4

        from .backends import WriteUnconfirmed
        from .client import _valid

        if not self.write_url:
            raise PermissionError("No write path configured")
        scope = _scope(user_id, thread_id)
        body = {
            self.content: _valid(text, "text"),
            self.keys[1]: user_id,
            self.keys[2]: thread_id,
        }
        request = uuid4().hex
        try:
            data = self._post(self.write_url, body)
            if (
                _read(data, self.columns["user_id"]),
                _read(data, self.columns["thread_id"]),
            ) != scope:
                raise PermissionError("Unexpected acknowledgement scope")
            mid = _valid(_read(data, self.receipt), "receipt")
        except Exception as exc:
            raise WriteUnconfirmed(self.name, request) from exc
        return {"results": [{"id": mid, "event": "ADD"}]}

    def search(self, query, *, user_id, thread_id="default", limit=5):
        _check_limit(limit)
        scope = _scope(user_id, thread_id)
        body = dict(zip(self.keys, [query, user_id, thread_id, limit]))
        hits = _read(self._post(self.url, body), self.results)
        if not isinstance(hits, list) or len(hits) > limit:
            raise ValueError("Unexpected results")
        rows = [{k: _read(hit, v) for k, v in self.columns.items()} for hit in hits]
        return checked_page({"results": rows}, self.name, scope, limit)

    def close(self):
        self.client.close()
