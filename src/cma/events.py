"""Resolve relative dates and project event time without editing the original turns."""

import calendar
import datetime as dt
import re

from .packing import terms
from .ranking import owner

month = "|".join(calendar.month_name[1:])
weekday = "|".join(calendar.day_name)
date_re = re.compile(
    rf"\b(today|yesterday|tomorrow|tonight|(?:last|next|this) (?:{weekday}|month|year)|(?:{month}) \d{{1,2}}(?:st|nd|rd|th)?(?:,? \d{{4}})?|\d+ (?:day|week)s? ago)\b",
    re.I,
)


def parsed(t):
    ds = t[3]
    return dt.datetime.strptime(
        ds, "%I:%M %p on %d %B, %Y" if " on " in ds else "%Y/%m/%d (%a) %H:%M"
    ).date()


def resolve(surface, stamp, sentence):
    s = surface.lower()
    if s in ["today", "yesterday", "tomorrow", "tonight"]:
        return stamp + dt.timedelta(
            days=dict(today=0, yesterday=-1, tomorrow=1, tonight=0)[s]
        )
    if s.endswith(" ago"):
        n = int(s.split()[0])
        if n > 999:
            return
        return stamp - dt.timedelta(days=n * (7 if "week" in s else 1))
    a, b, *_ = s.split()
    if a in ("last", "this", "next"):
        shift = {"last": -1, "this": 0, "next": 1}[a]
        if b == "month":
            y, m = divmod(stamp.year * 12 + stamp.month - 1 + shift, 12)
            return f"{calendar.month_name[m + 1]} {y}"
        if b == "year":
            return str(stamp.year + shift)
        if not shift:
            return None
        diff = list(calendar.day_name).index(b.title()) - stamp.weekday()
        return stamp + dt.timedelta(days=shift * ((shift * diff) % 7 or 7))
    dig = re.findall(r"\d+", s)
    m = list(calendar.month_name).index(a.title())
    y = int(dig[1]) if len(dig) > 1 else stamp.year
    try:
        t = dt.date(y, m, int(dig[0]))
        if (
            len(dig) == 1
            and t > stamp
            and re.search(r"\b(did|was|were|went|had|\w+ed)\b", sentence, re.I)
        ):
            t = t.replace(year=y - 1)
        return t
    except ValueError:
        return None


def view(q, db, items, default):
    if not re.search(
        r"\b(when|how long|time|date|first|last|days?|months?|years?|earlier|later|before|after)\b",
        q,
        re.I,
    ):
        return default, []
    focus = terms(q)
    wanted = owner(q, db, items)
    candidates = []
    for rank, k in enumerate(items[:12]):
        t = db[k]
        stamp = parsed(t)
        if wanted and t[1] != wanted:
            continue
        for p in re.finditer(r"[^.!?\n]+[.?!]?", t[2]):
            sentence = p[0].strip()
            for match in date_re.finditer(sentence):
                resolved = resolve(match[0], stamp, sentence)
                if resolved is None:
                    continue
                overlap = sorted(terms(sentence) & focus)
                support = (2 + len(overlap)) / (rank + 2) ** 0.69
                if sentence.endswith("?"):
                    support *= 0.45
                start = max(0, match.start() - 110)
                end = min(len(sentence), match.end() + 65)
                fragment = sentence[start:end]
                note = (
                    resolved.strftime("%-d %B %Y")
                    if isinstance(resolved, dt.date)
                    else resolved
                )
                candidates.append(
                    (support, k, fragment, note, match[0], overlap, resolved)
                )
    if not candidates:
        return default, []
    selected = []
    ids = set()
    covered = set()
    while len(selected) < 3:
        left = [t for t in candidates if t[1] not in ids]
        if not left:
            break
        z = max(left, key=lambda v: v[0] * (1 + 0.55 * len(set(v[5]) - covered)))
        selected.append(z)
        ids.add(z[1])
        covered.update(z[5])
    if (
        len(selected) > 1
        and isinstance(selected[0][-1], dt.date)
        and isinstance(selected[1][-1], dt.date)
    ):
        gap = abs((selected[0][-1] - selected[1][-1]).days)
    else:
        gap = None
    lines = ["Event times inferred from each message date:"]
    audit = []
    for _, k, frag, note, cue, _, _ in selected:
        lines.append(f"{db[k][1]} · {note} ({cue}) — “{frag}”")
        audit.append([k, note, cue, frag])
    if gap is not None and re.search(
        r"\b(between|how many days|how long|before|after|apart)\b", q, re.I
    ):
        lines.append(f"Elapsed time between the first two dates above: {gap} days.")
    return "\n".join(lines) + "\nSource messages:\n" + default, audit


def clean(q, db, items, trace, otherwise):
    if not trace:
        return otherwise, []
    # Only the audit trail receives original anchors and relative expressions.
    rows = []
    edges = []
    dates = {}
    seen = set()
    for k, note, cue, fragment in trace:
        record = db[k]
        assert cue in fragment and fragment in record[2]
        event = resolve(cue, parsed(record), fragment)
        if not event:
            continue
        sentences = list(re.finditer(r"[^.!?\n]+[.!?]?", record[2]))
        matching = next((i for i, s in enumerate(sentences) if fragment in s[0]), None)
        if matching is None:
            continue
        representation = note
        if isinstance(event, dt.date):
            representation = event.strftime("%-d %B %Y")
        # Include one neighboring clause for topical continuity when the event is deictic.
        l = r = matching
        if len(sentences[matching][0].split()) < 14:
            l = max(0, matching - 1)
            r = min(len(sentences) - 1, matching + 1)
        raw = record[2][sentences[l].start() : sentences[r].end()].strip()
        statement = raw.replace(cue, representation, 1)
        if len(statement) > 530:
            statement = fragment.replace(cue, representation, 1)
        if (statement, representation) in seen:
            continue
        seen.add((statement, representation))
        if hasattr(event, "toordinal"):
            dates[event] = representation
        rows.append(
            (
                event.toordinal() if hasattr(event, "toordinal") else 9999999,
                k,
                representation,
                statement,
            )
        )
        edges.append(
            dict(
                id=k,
                recorded=record[3],
                event=representation,
                phrase=cue,
                source=fragment,
            )
        )
    if not rows:
        return otherwise, []
    rows.sort(key=lambda v: v[0])
    out = ["Events in chronological order (dates inferred from the conversation):"]
    for _, k, date_label, s in rows:
        out.append(f"[{date_label}] {db[k][1]}: {s}")
    for x, y in zip(sorted(dates), sorted(dates)[1:]):
        out.append(f"{dates[x]} → {dates[y]}: {(y - x).days} elapsed days.")
    return "\n".join(out), edges
