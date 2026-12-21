"""R29–R33 session packing and selection over reader-visible alternatives."""

import math
import re
from collections import Counter, defaultdict

from ._evidence import question_intent, tokens
from ._preferences import prospective
from .events import parsed


def facets(q, db, posts):
    roles = {t[1] for t in db.values()}
    who, quoted, timed, count, recent = question_intent(q, roles)
    focus = set(tokens(q)) - {a for r in roles for a in tokens(r)}
    n = len(posts)
    w = {k: set(tokens(db[k][2])) for k, p in posts}
    df = Counter(z for k in w for z in w[k] & focus)
    weights = {z: 1 + math.log((n + 1) / (1 + f)) for z, f in df.items()}
    return who, quoted, timed, count, recent, w, weights


def render(db, chosen, prob):
    # Keep each contiguous context in timestamp order, rank packets by support.
    clusters = {}
    for k in chosen:
        clusters.setdefault(db[k][4], []).append(k)
    ordered = sorted(clusters.values(), key=lambda keys: -max(prob[k] for k in keys))
    out = []
    for keys in ordered:
        keys.sort(key=lambda k: db[k][5])
        p = keys[0]
        out.append(f"[{parsed(db[p]):%-d %B %Y}]")
        prev = -100
        for k in keys:
            t = db[k]
            if prev >= 0 and t[5] != prev + 1:
                out.append("…")
            out.append(t[1] + ": " + t[2].strip())
            prev = t[5]
    return "\n".join(out)


def pieces(db, posts):
    return {
        k: db[k][1] + ": " + db[k][2].strip() + "\n"
        for k, p in posts
        if db[k][2].strip() and len(db[k][2]) <= 2250
    }


def select(q, db, posts, count_tokens, lim=443):
    who, quoted, timed, count, recent, w, weights = facets(q, db, posts)
    positions = pieces(db, posts)
    denom = sum(weights.values()) + 0.01
    probability = dict(posts)
    possible = [k for k in positions if count_tokens(positions[k]) + 9 <= lim]
    picked = []
    sessions = set()
    freq = Counter()
    trace = []
    # Candidate utility is submodular in lexical coverage. A small complementary
    # bonus for adjacent responses decays once that exchange is present.
    while possible:
        best = None
        for k in possible:
            t = db[k]
            sid = t[4]
            seen = sid in sessions
            cost = count_tokens(positions[k]) + (1 if seen else 9)
            if cost > lim:
                continue
            cov = (
                sum(weights[z] / (1 + freq[z]) for z in sorted(w[k] & weights.keys()))
                / denom
            )
            nbors = [j for j in picked if db[j][4] == sid and abs(db[j][5] - t[5]) == 1]
            paired = any(
                db[j][1] != t[1] and ("?" in db[j][2] or "?" in t[2]) for j in nbors
            )
            duplicate = max(
                [len(w[k] & w[j]) / max(1, len(w[k] | w[j])) for j in picked] + [0.0]
            )
            gain = (
                probability[k] ** 0.74
                * (1 + 0.28 * cov + 0.15 * paired + 0.09 * (who == t[1]))
                * (1 - 0.46 * duplicate)
            )
            priority = gain / (18 + cost) ** 0.34
            if best is None or priority > best[0]:
                best = priority, k, cost
        if best is None:
            break
        val, k, cost = best
        picked.append(k)
        possible.remove(k)
        sessions.add(db[k][4])
        lim -= cost
        freq.update(w[k])
        trace.append([k, round(val, 7), cost])
    return render(db, picked, probability), trace


many = re.compile(
    r"\b(?:their|either|several|some|all|every|different|both|which ones|types|kinds|places|other|across|and|or|between|from|compare|before|after|how (?:many|much|long)|earliest|first|most|latest|previous|last|recommend\w*|suggest\w*|potentially|would|could)\b|\w{3,}s\b",
    re.I,
)

taste = re.compile(
    r"\b(?:my (?:style|preference|favorite|budget|taste|goal)|I (?:really |especially |particularly )?(?:prefer|love|like|enjoy|want|need|hate|avoid|choose|chose|decided|plan|can't|usually|often|always)|I['’]m (?:looking for|interested in|going for|allergic|trying to)|I['’]ll (?:try|go with|choose)|allerg\w*|intoleran\w*|instead of|my first)\b",
    re.I,
)


def personal(q, db, post):
    focus = set(tokens(q)) - set(
        tokens(
            "weekend tips suggestions ideas advice recommendations help planning struggling need thinking good better reason"
        )
    )
    groups = defaultdict(list)
    choices = defaultdict(list)
    for k, p in post[:25]:
        t = db[k]
        if t[1] != "user":
            continue
        overlap = set(tokens(t[2])) & focus
        if not overlap and p < 0.04:
            continue
        groups[t[4]].append((k, p, overlap))
    for sid in groups:
        groups[sid]
        for k, t in db.items():
            if t[4] != sid or t[1] != "user":
                continue
            for s in re.split(r"(?<=[.!?])\s+|\n+", t[2]):
                if len(s) < 15 or len(s) > 650:
                    continue
                matches = set(tokens(s)) & focus
                f = bool(taste.search(s))
                if not matches and not f:
                    continue
                w = (
                    0.6 * len(matches)
                    + 0.73 * f
                    + 0.12 * (not s.endswith("?"))
                    + math.sqrt(dict(post).get(k, 0))
                )
                choices[sid].append((w, k, s, f))

    def score(s):
        a = groups[s]
        p = max(x[1] for x in a)
        match = set().union(*(x[2] for x in a))
        return (
            0.85 * math.sqrt(p)
            + 0.3 * len(match)
            + 0.44 * min(2, sum(f for _, _, _, f in choices[s]))
            + 0.05 * min(3, len(a))
        )

    ids = sorted(groups, key=score, reverse=True)
    if not ids or not any(f for _, _, _, f in choices[ids[0]]):
        return None
    best = ids[0]
    show = [best] + [i for i in ids[1:2] if score(i) > 0.74 * score(best)]
    selected = []
    left = 1040
    for sid in show:
        kept = set()
        for w, k, s, f in sorted(choices[sid], reverse=True):
            if k in kept or len(s) > left or len(kept) >= 3:
                continue
            kept.add(k)
            selected.append((k, s))
            left -= len(s)
    if not selected:
        return None
    return "Prior goals and preferences, grouped by conversation:\n" + "\n".join(
        f"[{parsed(db[k]):%-d %B %Y}] user: {s}" for k, s in selected
    ), dict(action="preferences", sources=selected)


def policy(q, db, post, view, packet, original):
    who, quoted, timed, count, recent = question_intent(q, {x[1] for x in db.values()})
    if view.startswith("Paired observations") and re.search(
        r"\b(?:how (?:many|much|long)|difference|interval)\b", q, re.I
    ):
        delta = re.search(r"Absolute difference: (.+)\.$", view)
        if delta:
            labels = [
                s.split(" — ", 1)[0] for s in view.splitlines()[1:-1] if " — " in s
            ]
            if len(labels) == 2:
                return (
                    "Computed interval between the two selected observations: "
                    + delta[1]
                    + ".\n"
                    + "\n".join(labels),
                    dict(action="difference", operands=labels, raw=view),
                )
    if view.startswith("Personal context") and prospective(q):
        r = personal(q, db, post)
        if r:
            return r
    if not view.startswith("[") or timed or count or recent or quoted:
        return view, dict(action="prior")
    if re.search(
        r"\b(?:apart from|besides|except|other than|in addition to)\b", q, re.I
    ):
        return original, dict(action="alternate")
    if len(post) >= 2 and post[0][1] > 0.78 and post[1][1] < 0.12:
        return view, dict(action="stable")
    return packet, dict(action="episode")


def apply(q, db, post, prior, v, record):
    act = record["action"]
    if act == "difference":
        # Keep each full supporting span with the derived relation placed first.
        val = prior.splitlines()[-1]
        sources = prior.splitlines()[1:-1]
        return (
            "Computed relation between these observations. "
            + val
            + "\n"
            + "\n".join(sources),
            dict(action="bound_difference", supports=sources),
        )
    if act != "preferences":
        return v, dict(action=act)
    focus = set(tokens(q)) - set(
        tokens(
            "weekend tips suggestions ideas advice recommendations help planning struggling need thinking good better reason time recent new trying thanks please want need"
        )
    )
    if not focus:
        return prior, dict(action="no_subject")
    p = dict(post)
    scores = defaultdict(float)
    turns = defaultdict(list)
    for k, s in record["sources"]:
        overlap = focus & set(tokens(s))
        sid = db[k][4]
        if overlap:
            scores[sid] += len(overlap) ** 0.66 * (
                0.6 + 0.66 * bool(taste.search(s)) + 0.50 * math.sqrt(p.get(k, 0))
            )
        turns[sid].append((k, s))
    if not scores:
        return prior, dict(action="no_overlap")
    best = max(scores, key=scores.get)
    anchor = set().union(
        *(set(tokens(s)) for k, s in turns[best] if focus & set(tokens(s)))
    )
    keys = [(k, s) for k, s in turns[best] if set(tokens(s)) & anchor]
    if not keys:
        return prior, dict(action="no_link")
    return "Relevant earlier goal and choices by the user:\n" + "\n".join(
        f"[{parsed(db[k]):%-d %B %Y}] user: {s}" for k, s in keys
    ), dict(action="bound_preference", selected=keys)


def norm(x):
    return " ".join(x.lower().split())


def coverage(ctx, db, scores):
    text = norm(ctx)
    z = 0
    total = 0
    hits = []
    for j, (k, p) in enumerate(scores[:18]):
        if not db.get(k):
            continue
        raw = db[k]
        power = 0.80 * p + 0.20 / (j + 2)
        total += power
        start = text.find(raw)
        fraction = 1.0
        if start < 0 and len(raw) >= 70:
            # Exact local support for compressed text. The original token order remains fixed.
            spans = [raw[i : i + 42] for i in range(0, len(raw) - 41, 42)]
            found = [text.find(t) for t in spans if text.find(t) >= 0]
            if not found:
                continue
            fraction = 0.9 * math.sqrt(len(found) / len(spans))
            start = min(found)
        if start < 0:
            continue
        distance = start / max(len(text), 1)
        z += power * fraction * (1 - 0.14 * math.sin(math.pi * distance))
        hits.append([k, round(fraction, 4)])
    return z / max(0.001, total), hits


def decide(q, x, db, scores):
    # Maintain the linked and version-specific view. Keep the original if the
    # assumed reading benefit is small relative to its support under the display.
    if not x["r26"].startswith("["):
        return "r26", dict(reason="linked")
    if re.search(
        r"\b(?:apart from|besides|except|other than|in addition to)\b", q, re.I
    ):
        return "r6", dict(reason="alternative")
    z = {a: coverage(c, db, scores) for a, c in x.items()}
    best = max(z, key=lambda a: z[a][0])
    delta = z[best][0] - z["r26"][0]
    p = "r26" if delta < 0.035 else best
    return p, dict(
        reason="coverage" if p != "r26" else "preserve", utility=z, advantage=delta
    )
