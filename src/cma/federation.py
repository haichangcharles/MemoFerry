"""Verified intersection with live external results. A local import grants no upstream rights."""

from __future__ import annotations

import hashlib
from dataclasses import replace

from .backends import PINS, namespace
from .engines import Component, _ranking
from .lifecycle import identifier
from .native import _check_limit, _scope

PREFIX = "external.v1:"


def _source(backend, instance):
    if backend.name not in PINS:
        raise ValueError("Unsupported external provider")
    return dict(provider=backend.name, instance=identifier(instance))


def _key(provenance):
    import json

    return (
        PREFIX
        + hashlib.sha256(
            json.dumps(provenance, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
    )


def _live(backend, source, query, user, thread, limit):
    page = backend.search(query, user_id=user, thread_id=thread, limit=limit)
    rows = page.get("results")
    if not isinstance(rows, list) or len(rows) > limit:
        raise ValueError("Invalid native results")
    result = {}
    for row in rows:
        if (row.get("provider"), row.get("user_id"), row.get("thread_id")) != (
            source["provider"],
            user,
            thread,
        ):
            raise PermissionError("Unverified external result")
        meta = dict(source, id=identifier(row["id"]), namespace=namespace(user, thread))
        key = _key(meta)
        text = row["memory"]
        if (
            key in result
            or not isinstance(text, str)
            or not text.strip()
            or "\x00" in text
        ):
            raise ValueError("Invalid or duplicate external record")
        result[key] = (text, meta)
    return result


def ingest(
    memory,
    backend,
    query,
    *,
    user_id,
    thread_id="default",
    instance="default",
    limit=5,
    on_conflict="error",
    ttl=None,
):
    from .client import _attrs, _valid
    from .plans import _thread

    scope = _scope(user_id, thread_id)
    _check_limit(limit)
    if on_conflict not in ("error", "replace"):
        raise ValueError("Use error or replace")
    if ttl is not None:
        if type(ttl) not in (int, float) or not 0 < ttl < 253402300800:
            raise ValueError("Use a positive TTL in seconds")
    source = _source(backend, instance)
    originals = _live(backend, source, _valid(query, "query"), *scope, limit)
    items = [
        (
            dict(role="tool", content=text),
            key,
            _attrs({"source": backend.name, "external": meta}),
        )
        for key, (text, meta) in originals.items()
    ]
    with memory._store.transaction(True) as db:
        if _thread(db, scope)[0] is False:
            raise ValueError("Resume thread before importing")
        return memory._write(
            scope,
            items,
            dedup=True,
            reject_change=on_conflict == "error",
            ttl=ttl,
            _db=db,
        )


def external_retriever(backend, *, instance="default", top_k=10, local=None):
    """Use official order for eligible imported facts. Optionally fuse a local retriever by reciprocal rank."""
    source = _source(backend, instance)
    _check_limit(top_k)
    if local is not None:
        if not isinstance(local, Component) or local.kind != "retriever":
            raise TypeError("Expected a local retriever")
        local.validate()

    def retrieve(req):
        if req.as_of is not None or req.version != "current":
            raise ValueError("Live providers cannot serve historical snapshots")
        eligible = {}
        own = {}
        for record in req.records:
            meta = record.metadata.get("external")
            if (
                isinstance(meta, dict)
                and record.role == "tool"
                and record.key == _key(meta)
            ):
                if all(meta.get(k) == v for k, v in source.items()):
                    eligible[record.key] = record
            elif not (record.key or "").startswith((PREFIX, "mem0:")):
                own[record.id] = record
        rankings = []
        if eligible:
            hits = _live(backend, source, req.query, req.user_id, req.thread_id, top_k)
            rankings.append(
                [
                    eligible[k].id
                    for k, (text, _) in hits.items()
                    if k in eligible and eligible[k].text == text
                ]
            )
        if local and own:
            fresh = replace(req, records=tuple(own.values()), ranking=())
            ranked = _ranking(local.run(fresh), own)
            rankings.append([mid for mid, _ in ranked])
        scores = {}
        for ids in rankings:
            for rank, mid in enumerate(ids, 1):
                scores[mid] = scores.get(mid, 0.0) + 1 / (60 + rank)
        return tuple(sorted(scores.items(), key=lambda item: -item[1]))

    suffix = f"-rrf-{local.name}" if local else ""
    name = f"{backend.name}-live-k{top_k}{suffix}"
    if len(name) > 128:
        name = name[:110] + "-" + hashlib.sha256(name.encode()).hexdigest()[:12]
    return Component("retriever", name, "1", retrieve)
