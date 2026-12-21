"""Budgeted memory projections. Only the context field goes to the reader."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from . import _preferences, _relations, _sessions, _spans, _versions
from ._evidence import History, rank
from .pipeline import Turn
from .ranking import select

Policy = Literal["r26", "r29", "r30", "r31", "r32", "r33"]


@dataclass(frozen=True)
class MemoryView:
    """One bounded reader input and local diagnostics, which may contain old statements."""

    context: str
    policy: str
    route: str
    token_count: int
    ranking: tuple[tuple[str, float], ...]
    trace: dict

    @property
    def active_version(self) -> str | None:
        """ID chosen by an explicit version decision, before final truncation."""
        version = self.trace.get("version")
        return version["active"][0] if version else None

    @property
    def inactive_versions(self) -> tuple[str, ...]:
        """IDs omitted by version selection. Unrelated topics are not deprecated."""
        version = self.trace.get("version")
        if not version:
            return ()
        return tuple(
            dict.fromkeys(
                row[0] for row in version["inactive"] if row[0] != self.active_version
            )
        )


def _structured(q, db, index, scores, count, limit, trace):
    ids = [key for key, _ in scores[:20]]
    raw, spans = _spans.choose(_spans.options(q, index, scores), limit - 2, count)
    trace["span_candidates"] = spans
    text, events = _relations.render(q, db, ids, raw)
    text, pair = _relations.pairs(q, index, ids, text)
    text, statements = _preferences.statements(q, index, scores, text)
    text, preferences = _preferences.preferences(q, index, scores, text)
    text, shared = _preferences.join(q, index, scores, text)
    trace.update(
        events=events, pair=pair, preferences=preferences or statements, shared=shared
    )
    if _versions.enabled(q):
        candidate, state = _versions.snapshot(q, index, scores, text)
        if state and _versions.safe(q, state["active"][2]):
            text = candidate
            trace["version"] = state
    text, date = _relations.single_date(q, index, events, scores, text)
    if date:
        trace.pop("version", None)
        trace["single_date"] = date
    # Chronology only applies if no earlier stage introduced a structured relation.
    if text == raw:
        lines, order = _spans.originals(spans, db)
        text = "\n".join(lines[k] for k in order)
        trace["chronology"] = order
        text, change = _versions.revise(q, db, scores, text)
        if change:
            trace["version"] = change
    return text


def _focused(q, db, scores, chosen, count, budget):
    """Drop weak secondary topics, then try successively shorter whole-turn packets."""
    prob = dict(scores)
    if len(chosen) > 3 and not _sessions.many.search(q) and max(prob.values()) >= 0.74:
        total = sum(prob[k] for k in chosen)
        for i in range(2, len(chosen)):
            if (
                sum(prob[k] for k in chosen[:i]) >= 0.85 * total
                and max(prob[k] for k in chosen[i:]) < 0.07
            ):
                chosen = chosen[:i]
                break
    if not chosen:
        return db[scores[0][0]].text[:320], []
    for size in range(len(chosen), max(0, len(chosen) - 5), -1):
        keep = chosen[:size]
        text = _sessions.render(db, keep, prob)
        if count(text) <= budget:
            break
    return text, keep


def _prefix(text, budget, count, truncate):
    if count(text) <= budget:
        return text
    if truncate is not None:
        result = truncate(text, budget)
        if (
            not isinstance(result, str)
            or not text.startswith(result)
            or count(result) > budget
        ):
            raise ValueError("truncate must return a prefix within the token budget")
        return result
    # BPE length can be nonmonotone. Keep a known fitting prefix, not necessarily the longest.
    low, high = 0, len(text)
    while high - low > 1:
        middle = (low + high) // 2
        if count(text[:middle]) <= budget:
            low = middle
        else:
            high = middle
    return text[:low]


def project_memory(
    question: str,
    history: Mapping[str, Turn],
    seed: Sequence[str],
    *,
    count_tokens: Callable[[str], int],
    policy: Policy = "r26",
    budget: int = 448,
    packing_budget: int | None = None,
    question_date: str = "",
    truncate: Callable[[str, int], str] | None = None,
) -> MemoryView:
    """Rerank a supplied seed and project the permitted transcript, without a model call.

    Pass only turns that may be inspected. Candidate expansion uses the entire
    supplied history. Budget applies to the excerpt alone, excluding prompts.
    packing_budget controls the internal candidate pool before the reader cut.
    It defaults to budget. Use a fixed value to compare multiple reader windows.
    Count tokens without special tokens. Optional truncate(text, limit) must
    return a literal prefix. Dates use the same two formats as Turn.recorded.
    """
    if policy not in ("r26", "r29", "r30", "r31", "r32", "r33"):
        raise ValueError(f"Unsupported memory policy: {policy}")
    if type(budget) is not int or not 1 <= budget <= 448:
        raise ValueError("budget must be an integer from 1 to 448")
    if packing_budget is None:
        packing_budget = budget
    if type(packing_budget) is not int or not 1 <= packing_budget <= 448:
        raise ValueError("packing_budget must be an integer from 1 to 448")
    if not question.strip():
        raise ValueError("Question must not be empty")
    if not seed or len(set(seed)) != len(seed) or any(k not in history for k in seed):
        raise ValueError("Seed must contain distinct, available IDs")
    if any(k != t.id for k, t in history.items()):
        raise ValueError("History keys must equal turn IDs")
    if len({(t.session, t.position) for t in history.values()}) != len(history):
        raise ValueError("Positions must be unique within each session")

    @lru_cache(maxsize=256)
    def count(text):
        n = count_tokens(text)
        if type(n) is not int or n < 0 or (text == "" and n):
            raise ValueError("Invalid token count")
        return n

    def clip(text):
        return _prefix(text, budget, count, truncate)

    index = History(list(history.values()))
    scores, interval = rank(index, history, question, seed, question_date)
    trace = {"interval": interval, "packing_budget": packing_budget, "budget": budget}
    views = {}
    if policy not in ("r29", "r30"):
        structured = _structured(
            question, history, index, scores, count, packing_budget, trace
        )
        if not structured:
            # No full envelope fits. Preserve speaker attribution if possible.
            t = history[scores[0][0]]
            structured = f"{t.speaker}: {t.text}"
            trace["fallback"] = "top_turn"
        views["r26"] = structured
    if policy in ("r31", "r32", "r33"):
        _, views["r6"], trace["links"] = select(question, history, seed)
    if policy != "r26":
        packet, steps = _sessions.select(
            question, history, scores[:24], count, lim=min(443, packing_budget)
        )
        if not steps:
            first = history[scores[0][0]]
            packet = first.speaker + ": " + first.text[:1600]
        trace["episode_candidates"] = steps
        views["r29"] = packet
        if policy in ("r30", "r33"):
            views["r30"], trace["focused_candidates"] = _focused(
                question, history, scores, [k for k, _, _ in steps], count, budget
            )

    route = policy
    if policy == "r33":
        visible = {name: clip(text) for name, text in views.items()}
        db = {k: _sessions.norm(history[k].text) for k, _ in scores[:18]}
        route, trace["decision"] = _sessions.decide(question, visible, db, scores)
        result = visible[route]
    elif policy in ("r31", "r32"):
        text, record = _sessions.policy(
            question, history, scores, views["r26"], views["r29"], views["r6"]
        )
        if policy == "r32":
            text, record = _sessions.apply(
                question, history, scores, views["r26"], text, record
            )
        trace["decision"] = record
        route = record["action"]
        result = clip(text)
    else:
        result = clip(views[route])
    size = count(result)
    if size > budget:
        raise ValueError("Excerpt exceeds the requested budget")
    return MemoryView(result, policy, route, size, tuple(scores), trace)
