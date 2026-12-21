"""Offline import of a scoped Mem0 results page. No dependency on a server."""

import json

from .client import _attrs, _valid


def mem0_rows(payload, user_id, thread_id, agent_id, run_id):
    for value, name in [(agent_id, "agent_id"), (run_id, "run_id")]:
        if value is not None:
            _valid(value, name)
    rows = payload.get("results") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise ValueError("Expected a list or a results page")
    seen, items = set(), []
    for row in rows:
        if not isinstance(row, dict) or (
            row.get("user_id"),
            row.get("agent_id"),
            row.get("run_id"),
        ) != (user_id, agent_id, run_id):
            raise ValueError("Source user, agent or run does not match import scope")
        if "thread_id" in row and row["thread_id"] != thread_id:
            raise ValueError("Source thread does not match import scope")
        mid = _valid(row.get("id"), "id")
        if mid in seen:
            raise ValueError("Duplicate source id in page")
        seen.add(mid)
        key = "mem0:" + json.dumps([agent_id, run_id, mid], separators=(",", ":"))
        extra = row.get("metadata")
        if extra is not None:
            _attrs(extra)
        for item in (row, extra or {}):
            if (
                item.get("expiration_date") is not None
                or item.get("expires_at") is not None
            ):
                raise ValueError("Expiring records need an explicit retention policy")
            if (
                item.get("is_deleted")
                or item.get("deleted_at")
                or item.get("is_expired")
            ):
                raise ValueError("Cannot import deleted or expired records")
        if str(row.get("event", "")).upper() in (
            "DELETE",
            "DELETED",
            "EXPIRE",
            "EXPIRED",
        ):
            raise ValueError("Cannot import a deletion event")
        source = {
            k: row[k]
            for k in (
                "id",
                "agent_id",
                "run_id",
                "actor_id",
                "role",
                "attributed_to",
                "created_at",
                "updated_at",
                "categories",
                "metadata",
            )
            if k in row
        }
        attrs = _attrs({"source": "mem0", "mem0": source})
        # Extracted text is imported as derived material, never a verbatim user turn.
        items.append(
            (
                {"role": "tool", "content": _valid(row.get("memory"), "memory")},
                key,
                attrs,
            )
        )
    return items
