"""Build one context from a question, a message archive and a candidate ranking."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import NamedTuple

from .events import clean, view
from .packing import pack
from .ranking import line, select
from .routing import mode


class Turn(NamedTuple):
    id: str
    speaker: str
    text: str
    recorded: str
    session: int
    position: int


@dataclass
class Projection:
    context: str
    route: str
    ranked_ids: list[str]
    links: list
    spans: list
    events: list


def project(
    question: str,
    history: Mapping[str, Turn],
    seed: Sequence[str],
    *,
    count_tokens: Callable[[str], int] | None = None,
) -> Projection:
    """Apply the frozen R10 policy. The returned text is prior to reader truncation.

    Supply the full available history to recover adjacent replies. For a closed
    candidate pool, restrict history to the permitted records before this call.
    """
    if not seed or len(set(seed)) != len(seed):
        raise ValueError("Provide a non-empty ranking of distinct message IDs")
    if any(k not in history for k in seed):
        raise ValueError("Each seed ID must refer to an available turn")
    if any(k != row.id for k, row in history.items()):
        raise ValueError("History keys must equal message IDs")
    if len({(t.session, t.position) for t in history.values()}) != len(history):
        raise ValueError("Turn positions must be unique within a session")

    route = mode(question)
    if route == "r0":
        return Projection(
            "\n".join(line(history[i]) for i in seed), route, list(seed), [], [], []
        )

    ids, context, links = select(question, history, seed)
    spans, events = [], []
    if route == "r7":
        if count_tokens is None:
            raise ValueError(
                "Numeric packing requires count_tokens without special tokens"
            )
        context, spans = pack(question, history, ids, count_tokens)
    elif route == "r8":
        annotated, trace = view(question, history, ids, context)
        context, events = clean(question, history, ids, trace, annotated)
    return Projection(context, route, ids, links, spans, events)
