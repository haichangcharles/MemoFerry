"""Portable active facts, version 1. Explicit one-page snapshots, scoped imports."""

import json
from dataclasses import dataclass

from .client import Memory
from .lifecycle import identifier
from .native import _check_limit, _scope
from .provider_api import checked_page, current_rows, provider_name


@dataclass(frozen=True)
class FactPage:
    provider: str
    instance: str
    user_id: str
    thread_id: str
    facts: tuple[tuple[str, str], ...]

    def __post_init__(self):
        provider_name(self.provider)
        identifier(self.instance)
        _scope(self.user_id, self.thread_id)
        if (
            not isinstance(self.facts, tuple)
            or len(self.facts) > 128
            or any(not isinstance(pair, tuple) or len(pair) != 2 for pair in self.facts)
        ):
            raise ValueError("Expected at most 128 immutable pairs")
        checked_page(self._rows(), self.provider, (self.user_id, self.thread_id), 128)

    def _rows(self):
        return dict(
            results=[
                dict(
                    id=k,
                    memory=v,
                    provider=self.provider,
                    user_id=self.user_id,
                    thread_id=self.thread_id,
                )
                for k, v in self.facts
            ]
        )

    def dumps(self):
        return json.dumps(
            dict(
                format="opencma.facts.v1",
                provider=self.provider,
                instance=self.instance,
                user_id=self.user_id,
                thread_id=self.thread_id,
                facts=[dict(id=k, memory=v) for k, v in self.facts],
            ),
            ensure_ascii=False,
        )

    @classmethod
    def loads(cls, raw):
        data = json.loads(raw)
        if (
            not isinstance(data, dict)
            or set(data)
            != {"format", "provider", "instance", "user_id", "thread_id", "facts"}
            or data.pop("format") != "opencma.facts.v1"
        ):
            raise ValueError("Unknown interchange format")
        rows = data.pop("facts")
        if not isinstance(rows, list) or any(
            not isinstance(r, dict) or set(r) != {"id", "memory"} for r in rows
        ):
            raise ValueError("Invalid portable facts")
        return cls(**data, facts=tuple((r["id"], r["memory"]) for r in rows))

    def restore(
        self, memory, *, user_id, thread_id="default", on_conflict="error", ttl=None
    ):
        """Atomic and idempotent for one page in CMA. Always import as tool evidence."""
        if not isinstance(memory, Memory):
            raise TypeError("Use copy_text for native stores")
        if _scope(user_id, thread_id) != (self.user_id, self.thread_id):
            raise PermissionError("Cannot reassign imported identity")

        class Source:
            name = self.provider

            def search(_, query, **kw):
                return self._rows()

        return memory.import_external(
            Source(),
            "portable",
            user_id=user_id,
            thread_id=thread_id,
            instance=self.instance,
            limit=128,
            on_conflict=on_conflict,
            ttl=ttl,
        )

    def copy_text(self, target, *, user_id, thread_id="default", confirm_lossy=False):
        """Copy into a native text-only store, stopping at the first uncertain write."""
        if _scope(user_id, thread_id) != (self.user_id, self.thread_id):
            raise PermissionError("Cannot reassign imported identity")
        if confirm_lossy is not True or isinstance(target, Memory):
            raise ValueError(
                "Explicitly authorize text-only transfer to a native store"
            )
        done = []
        for key, text in self.facts:
            try:
                out = target.add(text, user_id=user_id, thread_id=thread_id)
                refs = [identifier(row["id"]) for row in out["results"]]
                if not refs:
                    raise ValueError("No write receipt")
            except Exception as exc:
                raise TransferInterrupted(done, key) from exc
            done.append(dict(source=key, target=refs))
        return done


class TransferInterrupted(RuntimeError):
    def __init__(self, completed, uncertain):
        self.completed = completed
        self.uncertain = uncertain
        super().__init__("Inspect the uncertain source ID before resuming the transfer")


def export_facts(
    source, *, user_id, thread_id="default", instance="default", query=None, limit=128
):
    """Export a single current page. Caller is responsible for provider retention rules."""
    scope = _scope(user_id, thread_id)
    _check_limit(limit)
    kw = dict(user_id=user_id, thread_id=thread_id, limit=limit)
    if isinstance(source, Memory):
        name = "cma"
        page = (
            source.get_all(**kw)
            if query is None
            else source.search(query, version="current", **kw)
        )
        with source._store.transaction() as db:
            for row in page["results"]:
                state = db.execute(
                    "SELECT expires,inactive FROM cma_states WHERE mid=?", (row["id"],)
                ).fetchone()
                if state and (state["expires"] is not None or state["inactive"]):
                    raise ValueError(
                        "Refusing to flatten time-limited or inactive evidence"
                    )
    else:
        name = provider_name(source.name)
        page = source.get_all(**kw) if query is None else source.search(query, **kw)
    rows = current_rows(checked_page(page, name, scope, limit)["results"])
    for row in rows:
        for group in (row, row.get("metadata") or {}):
            if (
                not isinstance(group, dict)
                or any(
                    group.get(k) is not None
                    for k in (
                        "expires",
                        "expires_at",
                        "expiration_date",
                        "ttl",
                        "deleted_at",
                    )
                )
                or group.get("deleted")
                or group.get("inactive")
            ):
                raise ValueError("Review provider retention before exporting")
    return FactPage(
        name, instance, user_id, thread_id, tuple((r["id"], r["memory"]) for r in rows)
    )
