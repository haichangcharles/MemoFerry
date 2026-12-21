"""Operator-picked local evidence. Tickets only live in the serving process."""

import json
import re
import secrets
from time import monotonic

from .pmm import _digest
from .trials import identity, local_targets, snapshot


def agent_name(agent):
    if not isinstance(agent, str) or not re.fullmatch(r"[\w.-]{1,64}", agent):
        raise ValueError("Invalid recipient label")
    return agent


def _source(s, source):
    if source != s._default or source not in s._routes:
        raise PermissionError("Wrong route")
    base = source.partition("/")[0]
    if base not in s._trials and base not in {
        x.partition("/")[0] for x in local_targets(s)
    }:
        raise PermissionError("Hand off a reviewed local snapshot only")
    return identity(s, source)


def preview(s, source, agent, query=""):
    cursor = _digest([_source(s, source), agent_name(agent)])
    page = snapshot(s, source, query.strip())
    known = set(s._seen.get(cursor, []))
    for row in page["rows"]:
        row["received"] = row["ref"] in known
    return dict(
        cursor=cursor,
        review_id=_digest([source, cursor, page, query]),
        excluded=page["excluded"],
        rows=page["rows"],
    )


class Tickets:
    def __init__(self):
        self.pending = {}

    def status(self):
        now = monotonic()
        self.pending = {k: v for k, v in self.pending.items() if v["deadline"] > now}
        return [
            dict(
                agent=v["agent"],
                count=len(v["selected"]),
                seconds=int(v["deadline"] - now),
            )
            for v in self.pending.values()
        ]

    def revoke(self, agent):
        agent_name(agent)
        self.pending = {k: v for k, v in self.pending.items() if v["agent"] != agent}
        return self.status()

    def issue(self, s, source, agent, review_id, selected, query=""):
        self.status()
        data = preview(s, source, agent, query)
        if (
            review_id != data["review_id"]
            or not 1 <= len(selected) <= 64
            or len(set(selected)) != len(selected)
            or set(selected) - {r["ref"] for r in data["rows"]}
        ):
            raise ValueError("Review the current page again")
        self.revoke(agent)
        if len(self.pending) >= 64:
            raise ValueError("Too many unclaimed handoffs")
        token = secrets.token_urlsafe(32)
        self.pending[_digest(token)] = dict(
            agent=agent,
            source=source,
            query=query,
            cursor=data["cursor"],
            selected=selected.copy(),
            deadline=monotonic() + 600,
        )
        return dict(ticket=token, grants=self.status())

    def claim(self, s, agent, token):
        self.status()
        key = _digest(token)
        grant = self.pending.get(key)
        if not grant or grant["agent"] != agent:
            raise PermissionError("Handoff unavailable")
        self.pending.pop(key)
        route = grant["source"]
        cursor = _digest([_source(s, route), agent])
        if cursor != grant["cursor"]:
            raise PermissionError("Source changed")
        items = {
            r["ref"]: r["text"]
            for r in snapshot(s, route, grant["query"].strip())["rows"]
        }
        refs = grant["selected"]
        if set(refs) - items.keys() or grant["deadline"] <= monotonic():
            raise PermissionError("One or more notes unavailable")
        seen = s._seen.copy()
        prior = seen.pop(cursor, [])
        seen[cursor] = ([v for v in prior if v not in refs] + refs)[-512:]
        if len(seen) > 256:
            seen.pop(next(iter(seen)))
        s._save(s._profiles, s._default, seen=seen)
        s._seen = seen
        return dict(
            agent=agent,
            source=route,
            results=[dict(ref=r, memory=items[r]) for r in refs],
        )


def main():
    import argparse
    import getpass
    import http.client

    parser = argparse.ArgumentParser(
        description="Claim a one-use handoff from a local Studio"
    )
    parser.add_argument("--agent", required=True, type=agent_name)
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Invalid port")
    ticket = getpass.getpass("One-time ticket: ")
    conn = http.client.HTTPConnection("127.0.0.1", args.port, timeout=45)
    try:
        conn.request(
            "POST",
            "/v1/handoff",
            body=json.dumps({"agent": args.agent}).encode(),
            headers={
                "Authorization": "Bearer " + ticket,
                "Content-Type": "application/json",
            },
        )
        response = conn.getresponse()
        if response.status != 200:
            raise SystemExit("Unable to claim this handoff. Request a new ticket.")
        print(json.dumps(json.loads(response.read()), ensure_ascii=False))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
