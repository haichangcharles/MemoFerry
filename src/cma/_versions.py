"""Select compatible updates without mutating the transcript."""

import math
import re

from ._evidence import question_intent, rx_num, tokens
from .events import parsed

cadence = re.compile(
    r"\b(?:now|currently|currently have|recently|latest|as of|just|so far|up to|since|already|total|overall|updated|again|[a-z]+ing at)\b",
    re.I,
)


def enabled(q):
    if re.search(
        r"\b(?:before|previous|at first|formerly|first|initial|during|between|last (?:year|month)|ago|both|each|different|altogether|combined|compare|or|and|than|together)\b|[,;]",
        q,
        re.I,
    ):
        return False
    return bool(
        re.search(
            r"\b(?:now|currently|current|latest|most recent|how much|how often|how many|my preferred|where am i|how long have|what is my|what are my)\b",
            q,
            re.I,
        )
    )


def snapshot(q, h, order, prior):
    who, _, timed, count, _ = question_intent(q, h.roles)
    if not who:
        return prior, {}
    topic = (
        set(tokens(q))
        - set(
            tokens(
                "now currently current latest recent total many much preferred long often how since already just started again since last first"
            )
        )
        - {z for w in h.roles for z in tokens(w)}
    )
    den = sum(1.0 + h.idf.get(w, 0.0) for w in sorted(topic)) + 0.01
    if not topic:
        return prior, {}

    def mass(words):
        return sum(1 + h.idf.get(w, 0.0) for w in sorted(words)) / den

    rows = []
    for n, (k, p) in enumerate(order[:16]):
        row = h.rows[h.index[k]]
        if row[1] != who:
            continue
        for s in re.split(r"(?<=[.!?])\s+|\n+", row[2]):
            if s.endswith("?") or len(s) > 780 or len(s) < 9:
                continue
            if (
                re.search(
                    r"\b(?:should|planning to|want to|might|could|aiming|maybe|used to|hope to)\b",
                    s,
                    re.I,
                )
                and count
            ):
                continue
            if count and not rx_num.search(s):
                continue
            content = set(tokens(s))
            over = content & topic
            if not over or mass(over) < 0.23:
                continue
            marker = bool(cadence.search(s))
            support = mass(over) + 0.22 * math.sqrt(p) + 0.11 * marker + 0.10 / (1 + n)
            rows.append([support, parsed(row), k, s, over, marker])
    if len(rows) < 2:
        return prior, {}
    lead = max(rows, key=lambda t: t[0])
    if lead[0] < 0.65:
        return prior, {}
    chain = [
        v
        for v in rows
        if v[0] >= 0.49 * lead[0]
        and mass(v[4] & lead[4]) >= 0.29
        and (
            v[5]
            or lead[5]
            or re.search(r"\b(now|currently|current|since|latest)\b", q, re.I)
        )
    ]
    if len(set(t[1] for t in chain)) < 2:
        return prior, {}
    t = max(chain, key=lambda r: (r[1], r[0]))
    # Do not allow a tenuous late mention to erase a high-confidence source.
    if t[0] < 0.75 * lead[0] or any(
        v[1] == t[1] and v[2] != t[2] and v[0] > 0.88 * t[0] and v[3] != t[3]
        for v in chain
    ):
        return prior, {}
    inactive = [[v[2], str(v[1]), v[3]] for v in chain if v[1] < t[1]]
    if not inactive:
        return prior, {}
    assert t[3] in h.doc[h.index[t[2]]]
    return f"Latest matching statement by {who} ({t[1]:%-d %B %Y}):\n{t[3]}", dict(
        active=[t[2], str(t[1]), t[3]], inactive=inactive
    )


def safe(q, span):
    if re.search(
        r"\b(left|remaining|to go|missing|need|difference|more|less|additional|combined|longer|how far|over the|how long|how often)\b",
        q,
        re.I,
    ):
        return False
    if re.search(r"\b(how many|how much)\b", q, re.I):
        numeric = re.sub(r"\b(?:18|19|20)\d\d(?:-[A-Za-z]+)?\b", " ", span)
        if not rx_num.search(numeric):
            return False
        if re.search(
            r"\b(added|got|received|bought|earned|gained|acquired|picked up|another|extra|additional|new)\b",
            span,
            re.I,
        ) and not re.search(
            r"\b(overall|total|since|so far|up to|now at|makes|bringing|all in all)\b",
            span,
            re.I,
        ):
            return False
    return True


change = re.compile(
    r"\b(?:moved|relocated|switched|changed|replaced|updated|promoted|upgraded|cancelled|canceled|instead|actually|now|no longer|back to|currently|so far|as of|all told|altogether|in total|bringing|brings|up to)\b",
    re.I,
)
before = re.compile(
    r"\b(?:previous|before|former|initial|original|previously|used to|when I (?:first|just) started|at first|started my|earliest|prior)\b",
    re.I,
)
multi = re.compile(
    r"\b(?:between|how much more|earlier than|days?|weeks?|compare|compared|difference|combined|altogether|together|average|or|and|both|across|each|left|remaining|plus|recently bought)\b|[,;]",
    re.I,
)


def revise(q, h, rank, prior):
    if multi.search(q) or re.match(
        r"^(when|why|how did|did you|can|would|could)\b", q, re.I
    ):
        return prior, {}
    who, quoted, time, count, memory = question_intent(q, {t[1] for t in h.values()})
    if quoted or not who:
        return prior, {}
    prev = bool(before.search(q))
    focus = (
        set(tokens(q))
        - set(
            tokens(
                "previous previously earlier recent currently now first last again amount number total recently initially different just current city started role so far my own"
            )
        )
        - set(tokens(who))
    )
    if not focus:
        return prior, {}
    hits = []
    for k, p in rank[:15]:
        t = h[k]
        if t[1] != who:
            continue
        sents = [s for s in re.split(r"(?<=[.!?])\s+|\n+", t[2]) if s.strip()]
        for i, s in enumerate(sents):
            if s.endswith("?") or len(s) > 720:
                continue
            if count and not rx_num.search(s):
                continue
            left = sents[i - 1] if i else ""
            glimpse = left + " " + s
            own = set(tokens(s)) & focus
            support = set(tokens(glimpse)) & focus
            if not support:
                continue
            ref = not own and bool(
                re.search(
                    r"\b(it|its|them|ones?|those|she|he|they|that|these)\b", s, re.I
                )
            )
            if not own and not ref:
                continue
            label = bool(change.search(s))
            prevmark = bool(before.search(s))
            cov = (len(own) + 0.69 * len(support - own)) / len(focus)
            if ref and not label and not prevmark:
                continue
            score = (
                0.60 * cov + 0.26 * math.sqrt(p) + 0.16 * (prevmark if prev else label)
            )
            hits.append(
                (
                    k,
                    parsed(t),
                    s,
                    score,
                    support,
                    label,
                    prevmark,
                    glimpse if ref else s,
                )
            )
    if len(hits) < 2:
        return prior, {}
    head = max(hits, key=lambda r: r[3])
    chain = [r for r in hits if r[3] > 0.44 * head[3] and r[4] & head[4]]
    if len({r[1] for r in chain}) < 2 or max(v[3] for v in chain) < 0.43:
        return prior, {}
    if prev:
        # Require an explicit former state or the earliest observation of a later-changed value.
        if not any(v[5] or v[6] for v in chain):
            return prior, {}
        pick = max([v for v in chain if v[6]], key=lambda r: r[3], default=None)
        if not pick:
            pick = min(chain, key=lambda r: (r[1], -r[3]))
    else:
        pick = max(chain, key=lambda r: (r[1], r[3]))
        if not pick[5]:
            return prior, {}
        if (
            count
            and re.search(
                r"\b(another|just (?:got|added|purchased)|more|extra)\b", pick[2], re.I
            )
            and not re.search(
                r"\b(so far|in total|bringing|brings|altogether|now at)\b",
                pick[2],
                re.I,
            )
        ):
            return prior, {}
    if pick[3] < 0.64 * head[3]:
        return prior, {}
    if any(
        v[1] == pick[1] and v[2] != pick[2] and v[3] >= 0.86 * pick[3] for v in chain
    ):
        return prior, {}
    k, day, _, _, _, _, _, span = pick
    raw = h[k][2]
    assert all(part.strip() in raw for part in span.split(" ") if part)
    return (
        "Earlier" if prev else "Latest"
    ) + f" matching statement, {day:%-d %B %Y}, {who}:\n{span}", dict(
        active=[k, span],
        history=prev,
        inactive=[[t[0], t[2]] for t in chain if t != pick],
    )
