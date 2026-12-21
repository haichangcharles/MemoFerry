"""Portable R13 inference and the R14 event-time adjustment.

Only numeric splits and leaf values are stored in the package. Inputs are
quantized to float32 to match the histogram classifier used during fitting.
"""

import calendar
import datetime as dt
import json
import math
import re
from array import array
from collections import Counter, defaultdict
from functools import lru_cache
from importlib.resources import files

import Stemmer

from .events import date_re, parsed, resolve

stemmer = Stemmer.Stemmer("english")
sw = set(
    """a an the this that these those as of it its in on is was were did does do very after before has have had are during with without while if what which when how where why whose who whom will would should i my me mine we our them they you your him he she his her at by been be their or and for to from not tell there about between could can please give remind remember anything something think likely any said say going previous conversation looking back wanted want like based other really know us past said mentioned happen recently one some time earlier need help need here many much thing considering might asked answer""".split()
)


def words(text):
    return re.findall(r"[a-zA-Z0-9]+(?:'[a-z]+)?", text.lower())


def tokens(text):
    return stemmer.stemWords([x for x in words(text) if x not in sw and len(x) > 1])


def question_intent(q, roles):
    names = [n for n in roles if re.search(r"\b" + re.escape(n) + r"\b", q, re.I)]
    quoted = bool(
        re.search(
            r"\b(?:you|your)\b.{0,55}\b(?:recommend\w*|mention\w*|told|tell|suggest\w*|say|said|explain\w*|gave|list\w*|share\w*|respond\w*|response|advice|answer)\b|\b(?:did|have|had) you\b|\b(?:answer|list|information|advice|tip\w*) you\b",
            q,
            re.I,
        )
    )
    speaker = names[0] if len(names) == 1 else None
    if "user" in roles:
        speaker = "assistant" if quoted else "user"
    q = q.lower()
    time = bool(
        re.search(
            r"^(when|how (?:much earlier|long|late|early))\b|\b(?:what (?:time|day|date|year|month)|(?:happened|came|occurred) first|how many (?:hours|weeks|days|minutes|months|years))\b",
            q,
        )
    )
    count = bool(
        re.search(
            r"\b(?:how many|how much|count|total|amount|number of|average|combined|together|both)\b",
            q,
        )
    )
    memory = bool(
        re.search(
            r"\b(?:previous|last|recent|latest|formerly|earlier|now|updated|currently|again|first)\b",
            q,
        )
    )
    return speaker, quoted, time, count, memory


rx_time = re.compile(
    r"\b(?:today|tonight|yesterday|tomorrow|last|next|since|ago|(?:mon|tues|wednes|thurs|fri|satur|sun)day|\d\d?:\d\d|months?|days?|minutes?|years?|hours?|weeks?|january|february|march|april|may|june|july|august|september|october|november|december)\b",
    re.I,
)
rx_num = re.compile(
    r"\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|both|dozen|pair|half|hundred|twice)\b",
    re.I,
)


class History:
    """Index permitted messages and local conversation edges for a query."""

    def __init__(self, h):
        self.rows = h
        self.doc = [z[2] for z in h]
        self.ids = [z[0] for z in h]
        self.index = {k: i for i, k in enumerate(self.ids)}
        self.roles = set(t[1] for t in h)
        self.loc = {(t[4], t[5]): i for i, t in enumerate(h)}
        self.tf = [Counter(tokens(t)) for t in self.doc]
        self.n = len(h)
        self.length = [sum(x.values()) for x in self.tf]
        self.avg = sum(self.length) / self.n
        self.df = Counter(k for x in self.tf for k in x)
        self.idf = {k: math.log((self.n + 1) / (n + 0.5)) for k, n in self.df.items()}
        self.post = defaultdict(list)
        for i, x in enumerate(self.tf):
            for k, n in x.items():
                self.post[k].append(
                    (i, n / (n + 1.2 * (0.25 + 0.75 * self.length[i] / self.avg)))
                )

    def features(self, q, seed):
        """Return ordered turn IDs and their 62-dimensional training-time features."""
        who, quoted, timed, count, mem = question_intent(q, self.roles)
        ban = {k for name in self.roles for k in tokens(name)}
        qw = [k for k in tokens(q) if k not in ban]
        focus = set(qw)
        idf = {k: self.idf.get(k, 0.0) for k in focus}
        total = sum(idf[x] for x in sorted(idf)) + 0.01
        weights = [0.0] * self.n
        norm = [0.0] * self.n
        for k in sorted(focus):
            for i, w in self.post[k]:
                weights[i] += w * idf[k]
                norm[i] += idf[k]
        weights = [v / total for v in weights]
        norm = [v / total for v in norm]
        lexical = [
            int(i)
            for i in sorted(range(self.n), key=lambda i: -weights[i])[:32]
            if weights[i] > 0
        ]
        src = [self.index[k] for k in seed]
        sp = {i: j for j, i in enumerate(src)}
        lp = {i: j for j, i in enumerate(lexical)}

        def near(i, off):
            return self.loc.get((self.rows[i][4], self.rows[i][5] + off))

        edges = [near(i, d) for i in src[:12] + lexical[:12] for d in (-1, 1)]
        pool = list(dict.fromkeys(src + lexical + [i for i in edges if i is not None]))
        threads = defaultdict(list)
        for i in pool:
            threads[self.rows[i][4]].append(i)
        qbi = set(zip(qw, qw[1:]))
        features = []
        for i in pool:
            k, role, msg, _, s, b = self.rows[i]
            terms = self.tf[i]
            over = focus & terms.keys()
            n = len(over)
            tw = tokens(msg)
            bigram = len(qbi & set(zip(tw, tw[1:]))) / max(1, len(qbi))
            match = role == who
            qmark = "?" in msg[-220:]
            timer = bool(rx_time.search(msg))
            hasnum = bool(rx_num.search(msg))
            strong = max([idf[x] for x in over], default=0)
            bonus = sp.get(i, 70)
            b2 = lp.get(i, 70)
            # Intrinsic content, one scalar rank per independent source and role agreement.
            z = [
                1 / (1 + bonus),
                1 / (1 + b2),
                n,
                n / max(1, len(focus)),
                weights[i],
                norm[i],
                len(terms),
                strong,
                bigram,
                match,
                quoted,
                who is not None,
                timed,
                count,
                mem,
                qmark,
                timer,
                hasnum,
                match and not qmark,
                match and timed and timer,
                match and count and hasnum,
                "?" in q,
                role == "assistant",
                min(20, len(qw)),
                len(msg.split("\n")),
                len(qbi),
                n > 0 and n == len(focus),
            ]
            # Thread-level agreement, local dependency and complementary evidence.
            group = threads[s]
            other = [j for j in group if j != i]
            gmax = max([norm[j] for j in other], default=0)
            z += [
                max([weights[j] for j in other], default=0),
                gmax,
                min(12, len(other)),
                sum(j in sp and sp[j] < 6 for j in other),
                sum(j in lp and lp[j] < 6 for j in other),
                max([1 / (1 + sp.get(j, 70)) for j in other], default=0),
                min(6, b),
            ]
            for off in [-1, 1, -2, 2]:
                j = near(i, off)
                if j is None:
                    z += [0] * 7
                    continue
                z += [
                    1,
                    weights[j],
                    norm[j],
                    1 / (1 + sp.get(j, 70)),
                    int("?" in self.doc[j][-180:]),
                    int(self.rows[j][1] == who),
                    sum(idf[x] for x in sorted(focus & self.tf[j].keys() - over))
                    / total,
                ]
            features.append(z)
        return [self.ids[i] for i in pool], [array("f", row) for row in features]


mo = "|".join(calendar.month_name[1:])
explicit = re.compile(
    rf"\b(?:(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?)?({mo})(?:\s+(\d{{1,2}})(?:st|nd|rd|th)?\b)?(?:[, ]+((?:19|20)\d\d))?\b",
    re.I,
)
nums = dict(
    zip(
        "one two three four five six seven eight nine ten eleven twelve".split(),
        range(1, 13),
    )
)


def span(q, date):
    x = explicit.search(q)
    if x:
        day, m, d, y = x.groups()
        month = list(calendar.month_name).index(m.title())
        if not y and not date:
            return None
        year = int(y) if y else date.year - int(month > date.month)
        try:
            if d or day:
                t = dt.date(year, month, int(d or day))
                return t, t
            return dt.date(year, month, 1), dt.date(
                year, month, calendar.monthrange(year, month)[-1]
            )
        except ValueError:
            return None
    if date:
        words = re.sub(
            r"\b(" + "|".join(nums) + r") (days?|weeks?) ago\b",
            lambda x: str(nums[x[1]]) + " " + x[2] + " ago",
            q.lower(),
        )
        rel = date_re.search(words)
        if rel:
            t = resolve(rel[0], date, q)
            if isinstance(t, dt.date):
                pad = dt.timedelta(days=3 if "week" in rel[0] else 0)
                return t - pad, t + pad
    return None


@lru_cache(24000)
def stamp(s):
    return parsed([0, 0, "", s])


def adjust(q, date, db, sc):
    target = span(q, stamp(date) if date else None)
    if target is None:
        return sc, []
    d1, d2 = target
    sharp = (d2 - d1).days < 2

    def distance(t):
        return max((d1 - t).days, (t - d2).days, 0)

    # An event may be mentioned later. Record date is a weak prior, never a hard constraint.
    fit = {}
    evidence = []
    for k, p in sc:
        t = db[k]
        s = stamp(t[3])
        dist = distance(s)
        projected = [resolve(m[0], s, t[2]) for m in date_re.finditer(t[2])]
        hits = any(distance(t) == 0 for t in projected if isinstance(t, dt.date))
        boost = (4.0 if sharp else 2.25) * (
            1 if hits else 0.82 if not dist else 0.34 * math.exp(-dist / 4)
        )
        odds = max(1e-7, p) / max(1e-7, 1 - p)
        fit[k] = odds * math.exp(boost) / (1 + odds * math.exp(boost))
        if hits or not dist:
            evidence.append([k, dist, hits])
    return sorted(fit.items(), key=lambda v: -v[1]), [str(d1), str(d2), evidence]


@lru_cache(maxsize=1)
def _forest():
    return json.loads(files("cma").joinpath("ranker.json").read_text(encoding="utf8"))


def _probability(row):
    model = _forest()
    logit = model["bias"]
    for tree in model["trees"]:
        node = tree[0]
        while isinstance(node, list):
            feature, threshold, left, right = node
            node = tree[left if row[feature] <= threshold else right]
        logit += node
    return 1.0 / (1.0 + math.exp(-logit))


def rank(history, db, q, seed, question_date):
    ids, rows = history.features(q, seed)
    scores = sorted(
        ((k, _probability(row)) for k, row in zip(ids, rows)), key=lambda x: -x[1]
    )
    return adjust(q, question_date, db, scores)
