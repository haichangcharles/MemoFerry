"""Live read-only gateway check against three previously seeded native stores."""

import argparse
import json
import secrets
from contextlib import ExitStack

import httpx
from gateway_demo import loopback

from cma import (
    HindsightSession,
    MemCogClient,
    Memory,
    MemoryRouter,
    Route,
    RouterClient,
    external_retriever,
    open_engine,
)
from cma.gateway import create_gateway


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("hindsight", "everos", "checkout", "storage"):
        p.add_argument("--" + key, required=True)
    p.add_argument("--user", default="demo")
    p.add_argument("--thread", default="poster")
    args = p.parse_args()
    scope = dict(user_id=args.user, thread_id=args.thread)
    with ExitStack() as stack:
        h = stack.enter_context(HindsightSession(base_url=args.hindsight))
        e = stack.enter_context(
            httpx.Client(base_url=args.everos, trust_env=False, timeout=90)
        )
        mc = MemCogClient(args.checkout, args.storage)
        routes = {}
        for name, client in (("hindsight", h), ("everos", e), ("memcog", mc)):
            native = open_engine(name, client=client)
            routes[name + "/native"] = native
            local = stack.enter_context(
                Memory(":memory:", retriever=external_retriever(native))
            )
            rows = local.import_external(native, "Atlas", **scope)["results"]
            assert rows, name
            routes[name + "/cma"] = Route(local, provider=name, search_only=True)
        api = MemoryRouter(routes).bind(**scope)
        token = secrets.token_urlsafe(32)
        url = stack.enter_context(loopback(create_gateway({token: api})))
        service = stack.enter_context(RouterClient(url, token=token, timeout=120))
        catalog = service.catalog()["engines"]
        assert set(catalog) == set(routes)
        assert catalog["memcog/native"]["operations"] == ["search"]
        for name in catalog:
            output = service.search("Atlas", engine=name)
            assert output["routing"]["engine"] == name
            assert any(
                "black" in row["memory"].casefold() for row in output["results"]
            ), name
            assert output["routing"]["provider"] == name.split("/")[0]
            if name.endswith("/cma"):
                assert catalog[name]["operations"] == ["search"]
                assert "black" in output["context"].casefold()
            print(name, len(output["results"]), flush=True)
        try:
            service.add("reject", engine="memcog/native")
        except httpx.HTTPStatusError as exc:
            assert exc.response.status_code == 403
        else:
            raise AssertionError("Gateway allowed an unauthorized write")
        usage = service.usage()
        assert all(
            usage[n]["requests"] == 1 and usage[n]["failures"] == 0 for n in catalog
        )
        print(json.dumps(usage))


if __name__ == "__main__":
    main()
