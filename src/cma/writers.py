"""Trusted writers propose changes. Only the client validates and commits them."""

from __future__ import annotations

import inspect
import re
from dataclasses import dataclass
from typing import Callable

from .readers import RECORD_FIELDS, ReadRecord, _load_spec

WRITER_API = 1


@dataclass(frozen=True)
class WriteRequest:
    text: str
    records: tuple[ReadRecord, ...]


@dataclass(frozen=True)
class WriteOp:
    key: str
    text: str
    expected_revision: int
    reason: str = "fact"
    metadata: dict | None = None
    action: str = "put"


@dataclass(frozen=True)
class WriterSpec:
    name: str
    revision: str
    propose: Callable[[WriteRequest], tuple[WriteOp, ...]]
    api_version: int
    requires: tuple[str, ...] = ()

    def validate(self):
        if type(self.api_version) is not int or self.api_version != WRITER_API:
            raise ValueError("Unsupported writer API")
        for value in (self.name, self.revision):
            if not isinstance(value, str) or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9._+-]{0,127}", value
            ):
                raise ValueError("Invalid writer identity")
        if not isinstance(self.requires, tuple) or any(
            not isinstance(k, str) or k not in RECORD_FIELDS for k in self.requires
        ):
            raise ValueError("Unsupported writer input fields")
        if inspect.iscoroutinefunction(self.propose) or inspect.iscoroutinefunction(
            getattr(self.propose, "__call__", None)
        ):
            raise TypeError("Expected synchronous writer")
        try:
            inspect.signature(self.propose).bind(object())
        except (TypeError, ValueError) as e:
            raise TypeError("Writer must accept one WriteRequest") from e


def load_writer(
    name: str, *, distribution: str, version: str, revision: str
) -> WriterSpec:
    return _load_spec(
        name, distribution, version, revision, "opencma.writers", WriterSpec
    )


def validate_plan(plan, records):
    if not isinstance(plan, tuple) or len(plan) > 64:
        raise ValueError("Expected a tuple of up to 64 WriteOp objects")
    seen = set()
    active = {r.key: r for r in records if r.key}
    for op in plan:
        if (
            not isinstance(op, WriteOp)
            or not isinstance(op.key, str)
            or not op.key.strip()
            or "\x00" in op.key
            or op.key in seen
            or op.key.startswith(("auto.", "mem0:", "external.v1:"))
            or type(op.expected_revision) is not int
            or op.expected_revision < 0
            or not isinstance(op.reason, str)
            or not re.fullmatch("[A-Za-z][A-Za-z0-9_.-]{0,63}", op.reason)
            or op.action not in ("put", "retire")
            or not isinstance(op.text, str)
            or (op.action == "put" and not op.text.strip())
            or (
                op.action == "retire"
                and (
                    op.text != "" or op.metadata is not None or not op.expected_revision
                )
            )
            or "\x00" in op.text
        ):
            raise ValueError("Invalid writer operation")
        seen.add(op.key)
        current = active.get(op.key)
        if (current is not None and current.role != "user") or op.expected_revision != (
            current.revision if current else 0
        ):
            raise ValueError("Writer revision conflict")
