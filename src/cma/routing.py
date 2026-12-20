"""Choose the context representation from the question alone."""

import re


def mode(query):
    q = query.casefold().strip()
    time = bool(
        re.search(
            r"^when\b|\b(what (day|time|date|month|year)|how long|how much earlier|how many (seconds|minutes|hours|days|weeks|months|years)|happened first|came first|occurred first|days ago)\b",
            q,
        )
    )
    numeric = bool(
        re.search(r"\b(how many|how much|amount|quantity|number of|count of)\b", q)
    )
    multi = bool(re.search(r"[,;]|\b(and|or|combined|together|across|altogether)\b", q))
    if time:
        return "r8"
    if numeric and multi:
        return "r0"
    if numeric:
        return "r7"
    return "r6"
