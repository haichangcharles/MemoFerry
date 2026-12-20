"""Rank verbatim spans and choose at most one span per turn under the token budget."""

import collections
import datetime as dt
import math
import re

from Stemmer import Stemmer

from .ranking import owner

stem = Stemmer("english")
ignore = set(
    "a an the is are that it be were how of to me i my for his her may with does do did was would you your from in when what who can why which about and could some have am has on we so been our at had their if he she".split()
)


def terms(s):
    return set(
        stem.stemWords(
            [w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in ignore]
        )
    )


def choices(q, db, order):
    who = owner(q, db, order)
    sought = terms(q) - set(stem.stemWords(sorted({v[1].lower() for v in db.values()})))
    df = collections.Counter(w for k in order for w in terms(db[k][2]) & sought)
    num = bool(
        re.search(
            r"\b(how many|how much|how long|amount|total|cost|ratio|number of|percentage|price|how old)\b",
            q,
            re.I,
        )
    )
    temporal = bool(
        re.search(
            r"\b(when|time|date|first|last|weeks?|days?|years?|ago|before|after|earlier|later)\b",
            q,
            re.I,
        )
    )

    def score(line):
        overlap = terms(line) & sought
        rarity = sum(
            math.log((len(order) + 1) / (df[t] + 0.5)) for t in sorted(overlap)
        )
        quant = num and bool(
            re.search(
                r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|both|pair|hour|minute|dozen|half)\b",
                line,
                re.I,
            )
        )
        time = temporal and bool(
            re.search(
                r"\b(yesterday|last|next|ago|before|after|today|days?|months?|weeks?|\w+day|\d+)\b",
                line,
                re.I,
            )
        )
        return (
            rarity
            + 0.45 * len(overlap)
            + 1.3 * quant
            + time
            - 0.30 * line.endswith("?")
        )

    options = {}
    for j, k in enumerate(order[:15]):
        _, r, t, ds, _, _ = db[k]
        date = dt.datetime.strptime(
            ds, "%I:%M %p on %d %B, %Y" if " on " in ds else "%Y/%m/%d (%a) %H:%M"
        )
        label = f"[{date:%Y-%m-%d}] {r}: "
        # Exact character offsets. Each option is contiguous in a single turn.
        s = [0] + [a.end() for a in re.finditer(r"(?<=[.?!])\s+|\n+", t)] + [len(t)]
        heads = [
            (s[i], s[i + 1]) for i in range(len(s) - 1) if t[s[i] : s[i + 1]].strip()
        ]
        if not heads:
            continue
        best = max(
            range(len(heads)), key=lambda i: (score(t[slice(*heads[i])].strip()), -i)
        )
        ranges = list(
            dict.fromkeys(
                [
                    (0, len(t)),
                    heads[best],
                    (
                        heads[max(0, best - 1)][0],
                        heads[min(best + 1, len(heads) - 1)][1],
                    ),
                ]
            )
        )
        options[k] = []
        for a, b in ranges:
            l = t[a:b].strip()
            if len(l) > 1500:
                continue
            start = t.index(l, a)
            end = start + len(l)
            labeltext = (
                label
                + ("… " if start else "")
                + l
                + (" …" if end < len(t.rstrip()) else "")
                + "\n"
            )
            role = 1 if not who or who == r else 0.64
            support = max(0.25, score(l))
            priority = 2.7 / (1 + j / 3) + min(support, 6) * 0.56
            utility = (
                priority
                * role
                * (
                    1
                    if (a, b) == (0, len(t))
                    else 0.77
                    if (a, b) == heads[best]
                    else 0.9
                )
            )
            options[k].append([labeltext, utility, start, end])
    return options


def pack(question, db, ids, count_tokens):
    """Use the caller's tokenizer, excluding special tokens, for both budget checks."""
    options = choices(question, db, ids)
    dp = {0: (0, [])}
    for key, rows in options.items():
        # All transitions start from the previous table. Two spans from a
        # single message therefore cannot both enter the final context.
        updated = dp.copy()
        for text, utility, start, end in rows:
            cost = count_tokens(text)
            if cost > 445:
                continue
            for size, (value, path) in dp.items():
                total = size + cost
                if total <= 445 and (
                    total not in updated or updated[total][0] < value + utility
                ):
                    updated[total] = (value + utility, path + [(key, start, end, text)])
        dp = updated
    _, selected = max(dp.values(), key=lambda x: x[0])
    if not selected:
        raise ValueError("No span fits the 445-token packing budget")
    context = "".join(row[-1] for row in selected).strip()
    if count_tokens(context) > 448:
        raise ValueError("Rendered context exceeds 448 tokens")
    return context, [row[:3] for row in selected]
