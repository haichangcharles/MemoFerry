"""Public, versioned boundary for trusted optional read policies."""

from __future__ import annotations

import inspect
import json
import math
import re
from dataclasses import dataclass, field, fields
from importlib import metadata
from typing import Callable

from .memory import MemoryView

READER_API = 1
ENTRY_GROUP = "opencma.readers"


@dataclass(frozen=True)
class ReadRecord:
    """One eligible revision. No SQLite connection or access to other scopes."""

    id: str
    revision: int
    seq: int
    role: str
    text: str
    key: str | None
    created_at: str
    source_seq: int | None
    _metadata: str = field(repr=False)

    @property
    def metadata(self) -> dict:
        """An isolated copy, even for nested JSON."""
        return json.loads(self._metadata)


@dataclass(frozen=True)
class ReadRequest:
    query: str
    records: tuple[ReadRecord, ...]  # same order as the retrieval seed
    version: str
    as_of: int | None
    budget: int
    unit: str
    count_tokens: Callable[[str], int]


@dataclass(frozen=True)
class ReadDecision:
    """A per-query choice for a UI. No persistent state mutation."""

    id: str
    action: str
    reason: str


@dataclass(frozen=True)
class ReadResult:
    context: str
    ranking: tuple[tuple[str, float], ...]
    route: str = "reader"
    decisions: tuple[ReadDecision, ...] = ()


RECORD_FIELDS = frozenset(
    f.name for f in fields(ReadRecord) if not f.name.startswith("_")
) | {"metadata"}


@dataclass(frozen=True)
class ReaderSpec:
    name: str
    revision: str
    project: Callable[[ReadRequest], ReadResult]
    api_version: int
    requires: tuple[str, ...] = ()

    def validate(self):
        if type(self.api_version) is not int or self.api_version != READER_API:
            raise ValueError(f"Unsupported reader API, expected {READER_API}")
        for label in (self.name, self.revision):
            if not isinstance(label, str) or not re.fullmatch(
                r"[a-zA-Z0-9][a-zA-Z0-9._+-]{0,127}", label
            ):
                raise ValueError("Invalid reader name or revision")
        if not callable(self.project):
            raise TypeError("Reader requires a callable projector")
        if inspect.iscoroutinefunction(self.project) or inspect.iscoroutinefunction(
            getattr(self.project, "__call__", None)
        ):
            raise TypeError("Reader projector must be synchronous")
        try:
            inspect.signature(self.project).bind(object())
        except (TypeError, ValueError) as exc:
            raise TypeError("Reader must accept one positional ReadRequest") from exc
        if not isinstance(self.requires, tuple) or not all(
            isinstance(k, str) and k in RECORD_FIELDS for k in self.requires
        ):
            raise ValueError("Unsupported record fields")


def load_reader(
    name: str, *, distribution: str, version: str, revision: str
) -> ReaderSpec:
    """Explicitly load a trusted entry point from a pinned installed distribution."""
    return _load_spec(name, distribution, version, revision, ENTRY_GROUP, ReaderSpec)


def _load_spec(name, distribution, version, revision, group, kind):
    if not all(
        isinstance(v, str) and v.strip()
        for v in (name, distribution, version, revision)
    ):
        raise ValueError("All plugin pins are required")
    # Restrict discovery to a requested package. Installing a package never
    # auto-enables it. Do not use inputs from conversations or untrusted files.
    matches = list(metadata.distributions(name=distribution))
    if len(matches) != 1 or matches[0].version != version:
        raise ValueError("Expected one matching plugin distribution at pinned version")
    entries = [
        e for e in matches[0].entry_points if e.group == group and e.name == name
    ]
    if len(entries) != 1:
        raise ValueError("Missing or ambiguous plugin entry point")
    spec = entries[0].load()
    if not isinstance(spec, kind):
        raise TypeError(f"Entry point must export a {kind.__name__}")
    spec.validate()
    if spec.name != name or spec.revision != revision:
        raise ValueError("Plugin identity does not match requested name and revision")
    return spec


def _read_records(records):
    return tuple(
        ReadRecord(
            r["id"],
            r["revision"],
            r["seq"],
            r["role"],
            r["memory"],
            r["key"],
            r["created_at"],
            r["source_seq"],
            json.dumps(r["metadata"], ensure_ascii=False, allow_nan=False),
        )
        for r in records.values()
    )


def _run_spec(spec, records, query, mode, as_of, cap, unit, counter):
    candidates = _read_records(records)
    request = ReadRequest(query, candidates, mode, as_of, cap, unit, counter)
    output = spec.project(request)
    if not isinstance(output, ReadResult) or not isinstance(output.context, str):
        raise ValueError("Reader must return ReadResult with a text context")
    return MemoryView(
        output.context,
        spec.name.casefold(),
        output.route,
        counter(output.context),
        output.ranking,
        {"decisions": output.decisions},
    )


def _validate_view(view, policy, records, counter, cap):
    if not isinstance(view, MemoryView) or view.policy != policy:
        raise ValueError("Projector must return a MemoryView for the selected policy")
    if (
        not isinstance(view.context, str)
        or not isinstance(view.route, str)
        or not view.route.strip()
    ):
        raise ValueError("Invalid reader text or route")
    n = counter(view.context)
    if (
        type(n) is not int
        or type(view.token_count) is not int
        or n != view.token_count
        or not 0 <= n <= cap
    ):
        raise ValueError("Invalid projector budget")
    if not isinstance(view.ranking, (tuple, list)):
        raise ValueError("Invalid reader ranking")
    ranking = {}
    for item in view.ranking:
        if not isinstance(item, (tuple, list)) or len(item) != 2:
            raise ValueError("Invalid reader ranking entry")
        mid, score = item
        if not isinstance(mid, str) or mid not in records or mid in ranking:
            raise ValueError("Projector returned invalid IDs")
        if type(score) not in (int, float) or not math.isfinite(score):
            raise ValueError("Projector must return finite numeric scores")
        ranking[mid] = score
    if view.context and not ranking:
        raise ValueError("Nonempty context requires ranked source IDs")
    return ranking


def _decisions(view, records, ranking):
    """Only validated source references and short reason codes reach explain()."""
    decisions = view.trace["decisions"]
    if not isinstance(decisions, tuple):
        raise ValueError("Expected a tuple of ReadDecision objects")
    seen, out = set(), []
    for item in decisions:
        if (
            not isinstance(item, ReadDecision)
            or not isinstance(item.id, str)
            or item.id not in records
            or item.id in seen
            or item.action not in ("include", "exclude")
            or not isinstance(item.reason, str)
            or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.-]{0,63}", item.reason)
        ):
            raise ValueError("Invalid reader decision")
        if item.action == "include" and (item.id not in ranking or not view.context):
            raise ValueError("Included source requires a ranked ID and a context")
        seen.add(item.id)
        out.append(
            dict(
                id=item.id,
                revision=records[item.id]["revision"],
                action=item.action,
                reason=item.reason,
            )
        )
    if (
        view.context
        and ranking
        and all(mid in seen for mid in ranking)
        and not any(item["action"] == "include" for item in out)
    ):
        raise ValueError("All ranked sources excluded for a nonempty context")
    return out
