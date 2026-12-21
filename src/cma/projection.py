"""Isolate each rebuilt index in a fresh namespace of a Studio-owned server."""

import http.client
import json
import re
from urllib.parse import urlencode
from .backends import namespace
from .provider_api import checked_page

TARGETS = ("everos", "hindsight")


def _documents(root, bank):
    folder = root / "managed" / "everos" / "store" / "opencma" / bank / ".input_log"
    if folder.resolve() != folder:
        raise ValueError("Linked input log")
    for path in sorted(folder.glob("*.jsonl")):
        if path.is_symlink():
            raise ValueError("Linked input log")
        with path.open(encoding="utf8") as f:
            for line in f:
                row = json.loads(line)
                if row["project_id"] != bank or row["app_id"] != "opencma":
                    raise ValueError("Unexpected project")
                msgs = row["messages"]
                if (
                    len(msgs) != 1
                    or msgs[0]["sender_id"] != bank
                    or msgs[0]["role"] != "user"
                ):
                    raise ValueError("Unexpected sender")
                yield row["session_id"], row["received_at"], msgs[0]["content"]


def _request(port, bank, suffix):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        conn.request("GET", f"/v1/default/banks/{bank}/documents" + suffix)
        resp = conn.getresponse()
        if resp.status != 200:
            raise ValueError("Document not found")
        return json.loads(resp.read(16 * 1024 * 1024))
    finally:
        conn.close()


def _fetch(port, bank, key):
    if not re.fullmatch("[0-9a-f]{32}", key):
        raise ValueError("Unexpected document ID")
    obj = _request(port, bank, "/" + key)
    if (
        obj["bank_id"] != bank
        or obj["id"] != key
        or bank not in obj["tags"]
        or obj.get("attachments")
    ):
        raise ValueError("Document scope mismatch")
    return obj


def _pages(port, bank):
    seen = set()
    cursor = None
    while True:
        params = dict(tags=bank, tags_match="all_strict", limit=100)
        if cursor:
            params["cursor"] = cursor
        data = _request(port, bank, "?" + urlencode(params))
        if not cursor:
            total = data["total"]
        if data.get("total_is_estimate") or not data["items"] or data["total"] != total:
            raise ValueError("Unstable page")
        for doc in data["items"]:
            key = doc["id"]
            if key in seen or len(seen) >= total:
                raise ValueError("Inventory changed")
            seen.add(key)
            row = _fetch(port, bank, key)
            yield key, row["updated_at"], row["original_text"]
        cursor = data.get("next_cursor")
        if not cursor:
            break
    if len(seen) != total:
        raise ValueError("Incomplete page")


def inventory(s, name):
    """Rebuild from native records even without the local send journal."""
    proc, port = s._owned[name]
    bank = namespace(*s._scope)

    def scan():
        if proc.poll() != None:
            raise ValueError("Stopped server")
        if name == "everos":
            return sorted(_documents(s.root, bank))
        return sorted(_pages(port, bank))

    rows = scan()
    if not rows or len({k for k, _, _ in rows}) != len(rows) or rows != scan():
        raise ValueError("Missing or changing source data")
    return sorted(rows, key=lambda r: (r[1], r[0]))


class Projection:
    supported_operations = ("search",)

    def __init__(self, s, name, target):
        self.studio = s
        self.name = target
        self.scope = (name, namespace(*s._scope))
        self.bank = namespace(*self.scope)
        self._client()

    def _client(self):
        s = self.studio
        if self.name not in s._owned or s._owned[self.name][0].poll() is not None:
            raise ValueError("Managed server unavailable")
        return s._routes[self.name + "/native"].client

    def search(self, query, *, user_id, thread_id="default", limit=5):
        if (user_id, thread_id) != self.studio._scope:
            raise PermissionError("Wrong scope")
        result = self._client().search(
            query, user_id=self.scope[0], thread_id=self.scope[1], limit=limit
        )
        checked_page(result, self.name, self.scope, limit)
        return {
            **result,
            "results": [
                dict(r, user_id=user_id, thread_id=thread_id) for r in result["results"]
            ],
        }

    def build(self, texts):
        expected = []
        for text in texts:
            rows = self._client().add(
                text, user_id=self.scope[0], thread_id=self.scope[1]
            )["results"]
            if len(rows) != 1 or rows[0].get("status", "extracted") != "extracted":
                raise ValueError("Extraction unconfirmed")
            expected.append((rows[0]["id"], text))
        if self.name == "everos":
            found = [
                (k, text) for k, _, text in _documents(self.studio.root, self.bank)
            ]
        else:
            port = self.studio._owned[self.name][1]
            found = [
                (key, _fetch(port, self.bank, key)["original_text"])
                for key, _ in expected
            ]
        if len(set(k for k, _ in expected)) != len(texts) or sorted(found) != sorted(
            expected
        ):
            raise ValueError("Document readback mismatch")
