"""Separate earlier requests from user statements and link shared attributes."""

import math
import re
from collections import Counter

from ._evidence import tokens
from .events import parsed


def prospective(q):
    if re.search(
        r"\b(?:did (?:you|i)|you (?:had|previously|suggested|mentioned)|what (?:was|were)|remind me|how (?:many|much|long))\b",
        q,
        re.I,
    ):
        return False
    return bool(
        re.search(
            r"\b(?:any (?:tips|ideas|recommendations|advice|suggestions)|(?:advice|tips|suggestions|recommendations) (?:on|for)|what (?:else )?(?:should|could|can|would)|how (?:should|could|can|would|do) (?:i|we|you)|help me|can you|could you|would you|do you (?:think|have|recommend)|(?:could|might) (?:this|that|there)|why (?:is|might|could|would|do)|recommend|suggest)\b",
            q,
            re.I,
        )
    )


def statements(q, h, order, prior):
    if not prospective(q) or "user" not in h.roles:
        return prior, []
    focus = set(tokens(q)) - set(
        tokens(
            "weekend tips suggestions ideas advice recommendations help planning struggling need thinking good better reason"
        )
    )
    total = 0.01 + sum(h.idf.get(k, 0) for k in sorted(focus))
    cand = []
    for i, (k, p) in enumerate(order[:24]):
        t = h.rows[h.index[k]]
        if t[1] != "user":
            continue
        lines = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", t[2]) if s.strip()]
        for j, s in enumerate(lines):
            if s.endswith("?") or len(s) < 17:
                continue
            overlap = set(tokens(s)) & focus
            strength = sum(h.idf.get(z, 0) for z in sorted(overlap)) / total
            change = bool(
                re.search(
                    r"\b(?:new|changed|got|bought|recently|started|replaced|tried|previously|prefer|like|love|enjoy|style|usually|often|allergic|avoid|instead|can't|cannot|budget|favorite)\b",
                    s,
                    re.I,
                )
            )
            firsthand = bool(re.search(r"\b(?:I|I've|I'm|me|my|we|our)\b", s, re.I))
            relevance = (
                0.45 * math.sqrt(p)
                + 0.36 * strength
                + 0.16 * change
                + 0.11 * firsthand
                + 0.08 / (1 + i)
            )
            if not overlap and not change:
                relevance *= 0.56
            if not overlap and p < 0.03:
                continue
            cand.append((relevance, k, s, change))
    if not cand:
        return prior, []
    seen = set()
    rows = []
    trace = []
    budget = 1050
    for score, k, s, update in sorted(cand, key=lambda c: -c[0]):
        content = set(tokens(s))
        if not content or len(content - seen) / len(content) < 0.42 or score < 0.2:
            continue
        if len(s) > budget:
            continue
        t = h.rows[h.index[k]]
        assert s in t[2]
        rows.append(f"[{parsed(t):%Y-%m-%d}] {s}")
        trace.append([k, s, score])
        seen.update(content)
        budget -= len(s) + 20
        if len(rows) >= 5:
            break
    if not rows:
        return prior, []
    return (
        "Personal context relevant to the current request. Earlier statements by the user, in their own words:\n"
        + "\n".join(rows),
        trace,
    )


def preferences(q, h, order, prior):
    if not prospective(q) or "user" not in h.roles:
        return prior, []
    focus = set(tokens(q)) - set(
        tokens(
            "weekend tips suggestions ideas advice recommendations help planning struggling need thinking good better reason"
        )
    )
    total = 0.01 + sum(h.idf.get(k, 0) for k in sorted(focus))
    cand = []
    for i, (k, p) in enumerate(order[:24]):
        t = h.rows[h.index[k]]
        if t[1] != "user":
            continue
        lines = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", t[2]) if s.strip()]
        for j, s in enumerate(lines):
            if len(s) < 17:
                continue
            overlap = set(tokens(s)) & focus
            strength = sum(h.idf.get(z, 0) for z in sorted(overlap)) / total
            change = bool(
                re.search(
                    r"\b(?:new|changed|got|bought|recently|started|replaced|tried|previously|prefer|like|love|enjoy|style|usually|often|allergic|avoid|instead|can't|cannot|budget|favorite)\b",
                    s,
                    re.I,
                )
            )
            firsthand = bool(re.search(r"\b(?:I|I've|I'm|me|my|we|our)\b", s, re.I))
            relevance = (
                0.45 * math.sqrt(p)
                + 0.36 * strength
                + 0.16 * change
                + 0.11 * firsthand
                + 0.08 / (1 + i)
            )
            if not overlap and not change:
                relevance *= 0.56
            if not overlap and p < 0.03:
                continue
            if s.endswith("?"):
                # Separate a declarative preface from the attached request while keeping a literal source span.
                clause = re.split(
                    r"[,;]\s+(?=(?:do|could|can|would|will|what|any|how|is|are)\b)",
                    s,
                    flags=re.I,
                )[0]
                if len(clause) >= 22 and clause != s:
                    s = clause
                else:
                    relevance *= 0.85
            cand.append((relevance, k, s, change))
    if not cand:
        return prior, []
    seen = set()
    rows = []
    trace = []
    budget = 1130
    used = Counter()
    cluster = Counter(h.rows[h.index[k]][4] for k, p in order[:7])

    def preference(row):
        score, k, s, _ = row
        n = cluster[h.rows[h.index[k]][4]]
        return score * (1 + 0.14 * min(n, 3)) / (1 + 1.75 * used[k])

    while cand:
        row = max(cand, key=preference)
        cand.remove(row)
        score, k, s, update = row
        content = set(tokens(s))
        if not content or len(content - seen) / len(content) < 0.42 or score < 0.2:
            continue
        if len(s) > budget:
            continue
        t = h.rows[h.index[k]]
        assert s in t[2]
        label = "Earlier question" if s.endswith("?") else "User"
        rows.append(f"[{parsed(t):%Y-%m-%d}] {label}: {s}")
        used[k] += 1
        trace.append([k, s, score])
        seen.update(content)
        budget -= len(s) + 20
        if len(rows) >= 6:
            break
    if not rows:
        return prior, []
    return (
        "Personal context relevant to the current request. Earlier statements by the user, in their own words:\n"
        + "\n".join(rows),
        trace,
    )


def shared(q):
    return re.search(
        r"\b(both|in common|common to|in common with|similarit\w+|share\??$)\b",
        q.lower(),
    )


def join(q, h, order, prior):
    if not shared(q) or len(h.roles) != 2 or "user" in h.roles:
        return prior, []
    ban = {s for name in h.roles for s in tokens(name)} | set(
        tokens(
            "Thanks awesome sure glad good nice week cool happy fun good great love enjoy look take day hope make see year again doing going wow last next today time always friend family yes yeah hello hey something really much way guys want work things feel used got right back get new better yesterday pretty life made amazing sounds help keep never know"
        )
    )
    ban |= set(tokens("both same together share also common"))
    focus = set(tokens(q)) - ban

    def named(z):
        return (
            set(tokens(" ".join(re.findall(r"(?<![.!?] )(?<!^)\b[A-Z][a-z]+", z))))
            - ban
        )

    strength = dict(order)
    candidates = []
    for i, (k, p) in enumerate(order[:36]):
        row_index = h.index[k]
        row = h.rows[row_index]
        for word in sorted(set(h.tf[row_index]) - ban - focus):
            if h.df[word] > max(12, 0.055 * h.n) or len(word) < 3 or word.isnumeric():
                continue
            for j, _ in h.post[word]:
                peer = h.rows[j]
                v = peer[0]
                if row[1] == peer[1]:
                    continue
                proper = word in named(row[2]) and word in named(peer[2])
                if not proper and not ((set(h.tf[row_index]) | set(h.tf[j])) & focus):
                    continue

                def cite(t):
                    pieces = [
                        s.strip()
                        for s in re.split(r"(?<=[.!?])\s+|\n+", t[2])
                        if word in tokens(s)
                    ]
                    if not pieces:
                        return ""
                    return max(
                        pieces,
                        key=lambda s: (
                            len(focus & set(tokens(s)))
                            + int(not s.endswith("?"))
                            + int(
                                bool(re.search(r"\b(I|I've|we|my|me|our)\b", s, re.I))
                            )
                        ),
                    )

                a, b = cite(row), cite(peer)
                if not a or not b or (a.endswith("?") and b.endswith("?")):
                    continue
                weight = 0
                for z in [a, b]:
                    weight += (
                        0.6 * len(set(tokens(z)) & focus)
                        + 0.42 * bool(re.search(r"\b(i|i've|we|my|me|our)\b", z, re.I))
                        - 0.9 * z.endswith("?")
                    )
                weight += 1.18 * proper + 0.61 * min(
                    2, len((set(tokens(a)) & set(tokens(b))) - ban - {word})
                )
                val = (
                    weight
                    + 0.33 * h.idf[word]
                    + 0.88 / math.sqrt(1 + i)
                    + 1.4 * math.sqrt(strength.get(v, 0))
                    + 0.27 * (row[4] != peer[4])
                )
                candidates.append((val, word, k, v, a, b))
    if not candidates:
        return prior, []
    out = []
    seen = set()
    trace = []
    for score, term, x, y, a, b in sorted(candidates, key=lambda t: -t[0]):
        if score < 2.3 or term in seen:
            continue
        if x in seen and y in seen:
            continue
        seen.update([term, x, y])
        trace.append([x, y, a, b, score])
        for k, s in [(x, a), (y, b)]:
            t = h.rows[h.index[k]]
            assert s in t[2]
            out.append(t[1] + ": " + s)
        if len(trace) >= 3:
            break
    if not trace:
        return prior, []
    return "Related statements by each speaker:\n" + "\n".join(
        out
    ) + "\nEarlier context:\n" + prior, trace
