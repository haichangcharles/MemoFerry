"""Resolve calendars and clock times, then bind operands to source text."""

import datetime as dt
import itertools
import math
import re
from decimal import Decimal

from ._evidence import question_intent, tokens
from .events import clean, date_re, parsed, resolve, view
from .packing import terms
from .ranking import owner
from .routing import mode

rx = re.compile(r"(?i)\b([0-1]?\d|2[0-3]):([0-5]\d)(?:\s*([ap])\.?m\.?)?")


def gate(q):
    return bool(
        re.search(
            r"\b(what time|how much (?:earlier|later)|time of day|what hour|what o.clock|how many (?:minutes|hours)|how early|how late)\b",
            q,
            re.I,
        )
    )


def clock(q, db, ids, otherwise):
    if not gate(q):
        return otherwise, []
    who = owner(q, db, ids)
    focus = terms(q)
    c = []
    for pos, k in enumerate(ids):
        _, role, text, *_ = db[k]
        if who and who != role:
            continue
        for sent in re.split(r"(?<=[.!?])\s+|\n+", text):
            for m in rx.finditer(sent):
                h, n, ampm = m.groups()
                h = int(h)
                minute = int(n)
                val = 60 * (h % 12 + 12 * (ampm.lower() == "p") if ampm else h) + minute
                clip = sent[max(0, m.start() - 142) : m.end() + 88].strip()
                hit = terms(clip) & focus
                c.append((len(hit) + 0.8 / (1 + pos), val, k, clip, m[0].strip()))
    if not c:
        return otherwise, []
    seen = set()
    lines = []
    trace = []
    for score, t, k, span, exp in sorted(c, key=lambda z: -z[0]):
        if t in seen:
            continue
        seen.add(t)
        trace.append([k, t, exp, span])
        lines.append(f"{db[k][1]} · {exp} — {span}")
        if len(lines) == 3:
            break
    if len(trace) > 1 and re.search(
        r"\b(earlier|later|between|difference|apart|how many minutes)\b", q, re.I
    ):
        gap = abs(trace[0][1] - trace[1][1])
        lines += [
            "Difference between the first two clock times on the same day: "
            + str(gap)
            + " minutes."
        ]
    return "\n".join(lines) + "\nOther statements:\n" + otherwise, trace


def render(q, db, ids, prior):
    if gate(q):
        out, clocklog = clock(q, db, ids, prior)
        return out, dict(kind="clock", derived=clocklog)
    if mode(q) != "r8":
        return prior, dict(kind="raw")
    _, events = view(q, db, ids, prior)
    if not events:
        return prior, dict(kind="unresolved")
    # A temporal clause may need its antecedent. Keep temporal support only in a high-ranked source,
    # when it overlaps the event phrase, or when it is connected to a leading turn in the same thread.
    focus = set(tokens(q)) - {x for r in {t[1] for t in db.values()} for x in tokens(r)}
    used = {db[k][4] for k in ids[:3]}
    confident = []
    for ev in events:
        k, when, cue, span = ev
        if span.endswith("?"):
            continue
        if ids.index(k) < 2 or db[k][4] in used or set(tokens(span)) & focus:
            confident.append(ev)
    if not confident:
        return prior, dict(kind="weak")
    body, links = clean(q, db, ids, confident, prior)
    if not links:
        return prior, dict(kind="weak")
    if not re.search(
        r"\b(between|how long|how many days|before|after|apart)\b", q, re.I
    ):
        body = "\n".join(
            s for s in body.splitlines() if not s.endswith(" elapsed days.")
        )
    # When the anchor itself is not time-stamped, retain the retrieval view as a second channel.
    if not set(ids[:2]) & {e["id"] for e in links} or re.search(
        r"\b(how long|which|order|ago|before|after)\b", q, re.I
    ):
        body += "\nConversation excerpts by message date:\n" + prior
    return body, dict(kind="events", derived=links)


def sides(q):
    q = q.lower().strip(" ?")
    for pattern in [
        r"\bbetween (.+?) and (.+)$",
        r"\bfirst[, :]*(.+?) or (.+)$",
        r"(.+?) (?:compared (?:to|with)|versus|vs\.?|than) (.+)$",
    ]:
        m = re.search(pattern, q)
        if m:
            a, b = map(lambda v: set(tokens(v)), m.groups())
            return a - b, b - a
    return set(), set()


def pairs(q, h, ids, default):
    a, b = sides(q)
    if not a or not b:
        return default, {}
    role = question_intent(q, h.roles)[0]
    focus = set(tokens(q))
    db = {t[0]: t for t in h.rows}
    facts = []
    if gate(q):
        _, vals = clock(q, db, ids, "")
        kind = "clock"
        for k, v, s, raw in vals:
            facts.append((k, v, s, raw))
    elif re.search(r"\b(price|cost|pay|paid|amount|more|less|dollars?)\b", q, re.I):
        kind = "cash"
    elif re.search(
        r"\b(first|how long|how many (?:days?|weeks?|months?|years?))\b", q, re.I
    ):
        kind = "date"
    else:
        return default, {}
    if kind != "clock":
        for k in ids[:18]:
            t = db[k]
            if role and t[1] != role:
                continue
            for sent in re.split(r"(?<=[.!?])\s+|\n+", t[2]):
                if sent.endswith("?"):
                    continue
                if kind == "cash":
                    for m in re.finditer(
                        r"\$\s?([0-9]+(?:,[0-9]{3})*(?:\.\d\d)?)(?!\d|[kKmM])", sent
                    ):
                        facts.append((k, Decimal(m[1].replace(",", "")), m[0], sent))
                else:
                    for m in date_re.finditer(sent):
                        event = resolve(m[0], parsed(t), sent)
                        if isinstance(event, dt.date):
                            facts.append((k, event, event.strftime("%-d %B %Y"), sent))
    if len(facts) < 2:
        return default, {}

    def match(row, left, right):
        k, v, label, s = row
        words = set(tokens(s))
        intext = left & words
        if not intext:
            return -100

        def weight(z):
            return sum(1 + h.idf.get(x, 0) for x in sorted(z))

        return (
            weight(intext) / weight(left)
            - 0.5 * weight(words & right) / weight(right)
            + 0.12 * weight(words & focus) / (1 + weight(focus))
            + 0.21 / (1 + ids.index(k))
        )

    def quality(ab):
        x, y = ab
        if x[3] == y[3] or x[1] == y[1]:
            return -300
        return match(x, a, b) + match(y, b, a)

    x, y = max(itertools.permutations(facts, 2), key=quality)
    if min(match(x, a, b), match(y, b, a)) < 0.15 or quality((x, y)) < 0.8:
        return default, {}
    if kind == "date" and re.search(r"\bfirst\b", q, re.I) and x[1] > y[1]:
        x, y = y, x
    delta = abs(x[1] - y[1])
    summary = (
        {
            "clock": lambda: f"{delta} minutes",
            "cash": lambda: f"${delta:,}",
            "date": lambda: f"{delta.days} days",
        }
    )[kind]()
    r = ["Paired observations from the conversation:"]
    for k, v, label, s in (x, y):
        assert s in db[k][2]
        r.append(f"{db[k][1]} · {label} — {s}")
    r.append("Absolute difference: " + summary + ".")
    if len(" ".join(r)) > 1300:
        return default, {}
    return "\n".join(r), dict(
        kind=kind,
        active=[[u[0], u[2], u[3]] for u in (x, y)],
        inactive=[[z[0], z[2], z[3]] for z in facts if z not in (x, y)],
        delta=summary,
    )


def single_date(query, h, record, posts, prior):
    if record["kind"] != "events" or not re.match(
        r"^(when|what (?:day|date|year|month))\b", query, re.I
    ):
        return prior, None
    if re.search(
        r"\b(before|after|first|last time|between|and|or|dates|both|since|times)\b",
        query,
        re.I,
    ):
        return prior, None
    events = record["derived"]
    if len(events) < 2:
        return prior, None
    slots = set(tokens(query)) - {z for n in h.roles for z in tokens(n)}
    score = dict(posts)

    def utility(row):
        over = slots & set(tokens(row["source"]))
        weight = sum(h.idf.get(k, 0) for k in sorted(over))
        return weight + 2.0 * math.sqrt(score[row["id"]])

    ranked = sorted(events, key=utility, reverse=True)
    lead = ranked[0]
    if utility(lead) < utility(ranked[1]) + 2.0:
        return prior, None
    k = lead["id"]
    raw = lead["source"]
    speaker = h.rows[h.index[k]][1]
    assert raw in h.doc[h.index[k]]
    event = lead["event"]
    statement = raw.replace(lead["phrase"], event, 1)
    if not set(tokens(statement)) & slots:
        return prior, None
    ctx = f"Event inferred from the message date:\n[{event}] {speaker}: {statement}"
    return ctx, [k, raw, lead["phrase"], event]
