"""Conservative single-bank interchange with OpenMem PMM v1.

The operator chooses both the source instance and the destination grant. Imported
documents are evidence. No tool calls, client settings or remote writes follow.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from .client import Memory, _attrs, _valid
from .lifecycle import identifier
from .native import _scope
from .plans import _thread
from .provider_api import provider_name

MAX_RECORDS = 10_000
MAX_BYTES = 32 * 1024 * 1024


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Repeated key")
    return data


def _digest(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, allow_nan=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def _object(raw):
    obj = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(obj, dict):
        raise ValueError("Expected object")
    return obj


def _label(value):
    value = identifier(value)
    if (
        value != value.strip()
        or value == "*"
        or any(not c.isprintable() for c in value)
    ):
        raise ValueError("Expected a literal label")
    return value


def _parse(raw):
    if not isinstance(raw, str) or len(raw.encode("utf8")) > MAX_BYTES:
        raise ValueError("Expected a PMM file up to 32 MiB")
    try:
        header = _object(raw)
        rows = header.pop("records", None)
    except json.JSONDecodeError:
        lines = (line for line in raw.split("\n") if line.strip())
        header = _object(next(lines, "{}"))
        rows = []
        for line in lines:
            if len(rows) >= MAX_RECORDS:
                raise ValueError("Oversized PMM")
            rows.append(_object(line))
    if (
        type(header.get("pmm_version")) is not int
        or header["pmm_version"] != 1
        or set(header)
        - {"pmm_version", "exported_at", "source_provider", "scope", "note"}
        or not isinstance(rows, list)
        or not 1 <= len(rows) <= MAX_RECORDS
    ):
        raise ValueError("Expected a non-empty single-bank PMM v1")
    scope = header.get("scope")
    if (
        not isinstance(scope, dict)
        or set(scope) - {"bank", "user_id", "dataset", "dataset_id"}
        or len(scope.keys() & {"bank", "user_id"}) != 1
    ):
        raise ValueError("Export one bank at a time")
    bank = _label(scope.get("bank", scope.get("user_id")))
    provider = provider_name(header.get("source_provider"))
    return provider, bank, rows, bool(header.get("note"))


def _check_metadata(obj):
    # Unknown expiry, sharing or lifecycle policies cannot be converted into permanent text.
    if obj is None:
        return
    if not isinstance(obj, dict):
        raise ValueError("Expected metadata object")
    for name, value in obj.items():
        if value is None:
            continue
        if name == "cognee" and isinstance(value, dict):
            if set(value) - {"name", "externalMetadata"} or value.get(
                "externalMetadata"
            ):
                raise ValueError("Cannot flatten Cognee metadata")
            continue
        if name not in {
            "type",
            "name",
            "category",
            "created_at",
            "updated_at",
            "source",
            "tags",
            "description",
        }:
            raise ValueError("Unmapped metadata. Review the source before moving it.")
        if isinstance(value, dict) or (
            isinstance(value, list) and not all(isinstance(v, str) for v in value)
        ):
            raise ValueError("Unmapped metadata")


def _records(raw, instance):
    provider, bank, rows, note = _parse(raw)
    _label(instance)
    items = {}
    metadata = 0
    for row in rows:
        if not isinstance(row, dict) or set(row) - {
            "id",
            "scope_key",
            "content",
            "metadata",
        }:
            raise ValueError("Unknown PMM record fields")
        if row.get("scope_key", bank) != bank:
            raise PermissionError("Mixed scopes")
        meta = row.get("metadata")
        _check_metadata(meta)
        metadata += bool(meta)
        mid = _label(row.get("id"))
        text = _valid(row.get("content"), "content")
        text.encode("utf8")
        ref = dict(provider=provider, instance=instance, bank=bank, id=mid)
        slot = "pmm.v1:" + _digest(ref)
        entry = (
            dict(role="tool", content=text),
            slot,
            _attrs({"source": "pmm.v1", "pmm": ref}),
        )
        if slot in items and items[slot] != entry:
            raise ValueError("Conflicting source records")
        items[slot] = entry
    info = dict(
        provider=provider,
        bank=bank,
        instance=instance,
        records=len(rows),
        duplicates=len(rows) - len(items),
        metadata_rows=metadata,
        upstream_note=note,
        source_coverage="unknown",
        original_threads="unverified",
    )
    return items, info


def _target(memory, user_id, thread_id):
    if not isinstance(memory, Memory):
        raise TypeError("Select the local CMA store")
    return _scope(user_id, thread_id)


def _plan(db, scope, items, info, raw):
    if _thread(db, scope)[0] is False:
        raise ValueError("Inactive target")
    add = []
    unchanged = conflicts = 0
    observed = []
    for message, slot, attrs in items.values():
        prior = db.execute(
            """SELECT v.mid,v.rev,v.speaker,v.body,v.attrs,s.inactive,s.expires
            FROM versions v LEFT JOIN cma_states s ON s.mid=v.mid
            WHERE v.owner=? AND v.thread=? AND v.slot=? ORDER BY v.rev DESC LIMIT 1""",
            (*scope, slot),
        ).fetchone()
        if prior is None:
            add.append((message, slot, attrs))
            continue
        observed.append(
            (slot, prior["mid"], prior["rev"], prior["inactive"], prior["expires"])
        )
        if (
            prior["speaker"] == "tool"
            and prior["body"] == message["content"]
            and json.loads(prior["attrs"]) == json.loads(attrs)
            and not prior["inactive"]
            and prior["expires"] is None
        ):
            unchanged += 1
        else:
            conflicts += 1
    review = dict(
        info,
        user_id=scope[0],
        thread_id=scope[1],
        new=len(add),
        unchanged=unchanged,
        conflicts=conflicts,
    )
    review["review_id"] = _digest(
        [review, observed, hashlib.sha256(raw.encode()).hexdigest()]
    )
    return review, add


def preview_pmm(memory, raw, *, user_id, thread_id="default", instance):
    """Summarize the exact file and destination without changing either."""
    scope = _target(memory, user_id, thread_id)
    items, info = _records(raw, instance)
    with memory._store.transaction() as db:
        return _plan(db, scope, items, info, raw)[0]


def import_pmm(
    memory,
    raw,
    *,
    user_id,
    thread_id="default",
    instance,
    bank,
    review_id,
    accept_flatten=False,
):
    """Apply an approved snapshot in one transaction, including revalidation."""
    scope = _target(memory, user_id, thread_id)
    items, info = _records(raw, instance)
    if accept_flatten is not True:
        raise PermissionError("Confirm that all notes may be combined into one thread")
    if _label(bank) != info["bank"]:
        raise PermissionError("Unexpected bank")
    with memory._store.transaction(True) as db:
        review, add = _plan(db, scope, items, info, raw)
        if review["review_id"] != review_id or review["conflicts"]:
            raise ValueError("Stale or conflicting import. Preview again.")
        if add:
            memory._trace.set(None)
            memory._write(scope, add, dedup=True, reject_change=True, _db=db)
    return dict(review, imported=len(add))


def export_pmm(memory, *, user_id, thread_id="default", bank):
    """Portable latest notes only. Never imply that this is a backup."""
    scope = _target(memory, user_id, thread_id)
    bank = _label(bank)
    with memory._store.transaction() as db:
        if _thread(db, scope)[0] is False:
            raise ValueError("Inactive thread")
        rows = db.execute(
            """SELECT v.mid,v.body,v.speaker,v.attrs,v.rev,v.source_seq,
                   s.inactive,s.expires,EXISTS(SELECT 1 FROM cma_edges e
                       WHERE e.src=v.seq OR e.dst=v.seq) AS linked
               FROM versions v LEFT JOIN cma_states s ON v.mid=s.mid
               WHERE v.owner=? AND v.thread=?
                 AND v.rev=(SELECT MAX(w.rev) FROM versions w WHERE w.mid=v.mid)
               ORDER BY v.mid LIMIT ?""",
            (*scope, MAX_RECORDS + 1),
        ).fetchall()
    if len(rows) > MAX_RECORDS:
        raise ValueError("Oversized scope. No partial export.")
    records = []
    excluded = dict(restricted=0, linked=0, role=0, metadata=0)
    for r in rows:
        if r["expires"] is not None or r["inactive"]:
            excluded["restricted"] += 1
        elif r["linked"] or r["source_seq"] is not None:
            excluded["linked"] += 1
        elif r["speaker"] not in ("tool", "user"):
            excluded["role"] += 1
        else:
            attrs = json.loads(r["attrs"])
            if attrs and not (
                set(attrs) == {"pmm", "source"} and attrs["source"] == "pmm.v1"
            ):
                excluded["metadata"] += 1
                continue
            records.append(
                dict(id=r["mid"], content=r["body"], scope_key=bank, metadata={})
            )
    doc = dict(
        pmm_version=1,
        exported_at=datetime.now(timezone.utc).isoformat(),
        source_provider="opencma",
        scope=dict(bank=bank),
        records=records,
    )
    raw = json.dumps(doc, ensure_ascii=False, allow_nan=False)
    if len(raw.encode()) > MAX_BYTES:
        raise ValueError("Oversized PMM. No partial export.")
    return dict(
        archive=raw,
        records=len(records),
        excluded=excluded,
        omitted_revisions=sum(r["rev"] - 1 for r in rows),
    )
