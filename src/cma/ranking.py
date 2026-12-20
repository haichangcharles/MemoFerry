"""Order candidate turns and recover adjacent replies in the supplied history."""

import re


def line(t):
    return "[" + t[3] + "] " + t[1] + ": " + t[2]


def owner(q, db, items):
    roles = set(db[i][1] for i in items)
    speakers = [r for r in roles if re.search(r"\b" + re.escape(r) + r"\b", q, re.I)]
    if len(speakers) == 1:
        return speakers[0]
    if "user" in roles:
        if re.search(
            r"\b(you|your)\b.{0,50}\b(suggest\w*|recommend\w*|provid\w*|say|said|gave|give|share\w*|mention\w*|told)\b",
            q,
            re.I,
        ):
            return "assistant"
        if re.search(r"\b(i|me|my|mine)\b", q, re.I):
            return "user"
    return None


def evidence(q, db, items):
    """Promote statements matching the expected answer type and speaker."""
    want = owner(q, db, items)
    duration = bool(
        re.search(
            r"\b(how long|how much time|how many (?:days?|hours?|weeks?|months?|years?))\b",
            q,
            re.I,
        )
    )
    q = q.lower()
    when = bool(
        re.search(
            r"\b(when|what (?:day|date|month|year|time)|how long|how (?:many|much) (?:days?|hours?|weeks?|months?|years?))\b",
            q,
        )
    )
    count = bool(
        re.search(
            r"\b(how (?:many|much)|number of|how old|total|cost|price|quantity)\b", q
        )
    )
    if not when and not count:
        return items

    def bonus(i):
        msg = db[i][2].lower()
        if when:
            match = re.search(
                r"\b(today|yesterday|tomorrow|last|next|ago|earlier|since|tonight|this (?:week|morning|month|weekend|evening|afternoon|year)|\d{1,2}(?:st|nd|rd|th)|\d{4}|(?:mon|tues|wednes|thurs|fri|satur|sun)day|(?:january|february|march|april|may|june|july|august|september|october|november|december))\b",
                msg,
            )
        else:
            match = re.search(
                r"\b(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozen|hundred|thousand|both|pair|twice|half)\b",
                msg,
            )
        if want and db[i][1] != want:
            return 0
        if duration and (re.search(r"\b(how long|how much time)\b", q)):
            match = re.search(
                r"\b(?:days?|hours?|minutes?|weeks?|months?|years?|decades?|nights?|hrs?|mins?)\b",
                msg,
            )
        if match:
            return 5 if "?" not in msg else 3
        return 0

    return [k for j, k in sorted(enumerate(items), key=lambda t: t[0] - bonus(t[1]))]


def adjacency(q, items, db):
    """Look for a reply immediately after a relevant question in the same session."""
    target = owner(q, db, items)
    if target is None:
        return items, []
    near = {(row[4], row[5]): k for k, row in db.items()}
    paths = []
    a = items.copy()
    for k in items[:4]:
        _, who, msg, _, s, b = db[k]
        if who == target or "?" not in msg:
            continue

        # Require overlap in the question clause, not an unrelated status update.
        def features(x):
            return (
                set(re.findall(r"[a-z0-9]+", x.lower()))
                - set(
                    "what when which why where did you your her she he his they how the and are was were been has had have about that this them with from does for who their there any can will would could should".split()
                )
                - {w[1].lower() for w in db.values()}
            )

        whs = " ".join(re.findall(r"[^.!?]*[?]", msg))
        matched = any(len(w) >= 3 for w in features(whs) & features(q))
        if not matched and re.search(
            r"\b(it|that|they|them|their|you|your)\b", whs, re.I
        ):
            # A pronoun may refer to an event in the previous clause of the same message.
            from Stemmer import Stemmer

            stem = Stemmer("english").stemWords
            matched = any(
                len(w) >= 4
                for w in set(stem(list(features(msg)))) & set(stem(list(features(q))))
            )
        if not matched:
            continue
        linked = near.get((s, b + 1))
        if linked is None or linked in a[:5] or db[linked][1] != target:
            continue
        if linked in a:
            a.remove(linked)
        a.insert(a.index(k) + 1, linked)
        paths.append([k, linked])
    return a[:20], paths


def select(question, db, seed):
    items = evidence(question, db, list(seed))
    items, links = adjacency(question, items, db)
    return items, "\n".join(line(db[i]) for i in items), links
