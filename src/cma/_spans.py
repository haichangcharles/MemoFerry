"""R15 multiple-choice packing and R25 chronological rendering of original spans."""

import re

from ._evidence import question_intent, rx_num, rx_time, tokens
from .events import parsed

ordinal = {
    k: i + 1
    for i, k in enumerate(
        "first second third fourth fifth sixth seventh eighth ninth tenth".split()
    )
}


def options(q, h, posts):
    who, quoted, timed, count, mem = question_intent(q, h.roles)
    focus = set(tokens(q)) - {k for n in h.roles for k in tokens(n)}
    pat = re.search(
        r"\b(\d{1,2})(?:st|nd|rd|th)\b|\b(" + "|".join(ordinal) + r")\b", q.lower()
    )
    order = int(pat[1]) if pat and pat[1] else ordinal[pat[2]] if pat else None
    total = sum(h.idf.get(k, 0) for k in sorted(focus)) + 0.01
    opts = {}
    for j, (k, prob) in enumerate(posts[:20]):
        i = h.index[k]
        t = h.rows[i]
        _, role, msg, _, _, _ = t
        date = parsed(t)
        label = f"[{date:%Y-%m-%d}] {role}: "
        cuts = (
            [0] + [m.end() for m in re.finditer(r"(?<=[.!?])\s+|\n+", msg)] + [len(msg)]
        )
        starts = [(a, b) for a, b in zip(cuts, cuts[1:]) if msg[a:b].strip()]
        if not starts:
            continue

        def cost(a, b):
            s = msg[a:b].strip()
            cov = sum(h.idf.get(k, 0) for k in sorted(set(tokens(s)) & focus)) / total
            num = bool(rx_num.search(s))
            time = bool(rx_time.search(s))
            nth = order and re.search(r"^\s*(?:\*\*)?" + str(order) + r"\s*[.)\]:-]", s)
            return (
                cov
                + 0.16 * (num and count)
                + 0.17 * (time and timed)
                + 1.7 * bool(nth)
                - 0.08 * s.endswith("?")
            )

        w = [cost(*s) for s in starts]
        best = max(
            range(len(starts)),
            key=lambda i: (w[i] + 0.15 * max(w[max(i - 1, 0) : i + 2]), -i),
        )
        choices = [(0, len(msg), 1.0)]
        optionset = set()
        if len(msg) > 115:
            for n, discount in [(1, 0.80), (0, 0.59)]:
                left = max(0, best - n)
                right = min(len(starts) - 1, best + n)
                a, b = starts[left][0], starts[right][1]
                if b - a > 1050 and n == 0:
                    matches = [
                        m
                        for m in re.finditer(r"\b\w+\b", msg[a:b])
                        if set(tokens(m[0])) & focus
                    ]
                    center = a + (
                        max(
                            matches, key=lambda m: h.idf.get(tokens(m[0])[0], 0)
                        ).start()
                        if matches
                        else 0
                    )
                    a, b = max(a, center - 150), min(b, center + 430)
                choices.append((a, b, discount))
        opts[k] = []
        for a, b, f in choices:
            txt = msg[a:b].strip()
            if not txt or (len(txt) > 2300) or txt in optionset:
                continue
            optionset.add(txt)
            a = msg.index(txt, a)
            b = a + len(txt)
            s = (
                label
                + ("… " if a else "")
                + txt
                + (" …" if b < len(msg.rstrip()) else "")
                + "\n"
            )
            weight = (prob**0.79 + 0.027 / (1 + j)) * f
            opts[k].append([s, weight, a, b])
    return opts


def choose(opts, limit, count_tokens):
    dp = {0: (0.0, [])}
    for k, rows in opts.items():
        d = dp.copy()
        for t, util, a, b in rows:
            c = count_tokens(t)
            if c > limit:
                continue
            for size, (base, z) in dp.items():
                if size + c <= limit and (
                    size + c not in d or d[size + c][0] < util + base
                ):
                    d[size + c] = (base + util, z + [(k, a, b, t)])
        dp = d
    val, z = max(dp.values(), key=lambda x: x[0])
    return "".join(x[-1] for x in z).strip(), [x[:3] for x in z]


def originals(spans, h):
    def stamp(k):
        t = h[k]
        return (parsed(t), t[4], t[5])

    def line15(k, a, b):
        t = h[k]
        text = t[2]
        s = (
            f"[{parsed(t):%Y-%m-%d}] {t[1]}: "
            + ("… " if a else "")
            + text[a:b]
            + (" …" if b < len(text.rstrip()) else "")
        )
        return s

    active = {k: line15(k, a, b) for k, a, b in spans}
    return active, sorted(active, key=stamp)
