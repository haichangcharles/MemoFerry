"""Live read-only gateway check against three previously seeded native stores."""

import argparse
import json
import secrets
from contextlib import ExitStack

import httpx
from fastapi.testclient import TestClient

from cma import (
    HindsightSession,
    MemCogClient,
    Memory,
    MemoryRouter,
    Route,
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
            routes[name + "/cma"] = Route(local, writable=False)
        api = MemoryRouter(routes).bind(**scope)
        token = secrets.token_urlsafe(32)
        service = stack.enter_context(TestClient(create_gateway({token: api})))
        service.headers["Authorization"] = "Bearer " + token
        catalog = service.get("/v1/engines").json()["engines"]
        assert set(catalog) == set(routes)
        assert catalog["memcog/native"]["operations"] == ["search"]
        for name in catalog:
            r = service.post("/v1/search", json=dict(query="Atlas", engine=name))
            r.raise_for_status()
            output = r.json()
            assert output["routing"]["engine"] == name
            assert any(
                "black" in row["memory"].casefold() for row in output["results"]
            ), name
            if name.endswith("/cma"):
                assert "black" in output["context"].casefold()
            print(name, len(output["results"]), flush=True)
        assert (
            service.post(
                "/v1/memories", json=dict(text="reject", engine="memcog/native")
            ).status_code
            == 403
        )
        usage = service.get("/v1/usage").json()
        assert all(
            usage[n]["requests"] == 1 and usage[n]["failures"] == 0 for n in catalog
        )
        print(json.dumps(usage))


if __name__ == "__main__":
    main()
