"""Check three seeded stores through HTTP. Optionally include four temporary routes."""

import argparse
import json
import secrets
from concurrent.futures import ThreadPoolExecutor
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


def add_local_routes(routes, scope, stack):
    """Only for this standalone check. Mem0 uses a process-wide test environment."""
    from langgraph.store.memory import InMemoryStore
    from verify_mem0 import local_mem0

    from cma import mem0_retriever
    from cma.providers import embedding_model

    primary = stack.enter_context(Memory(":memory:"))
    primary.add("The Atlas poster is red", key="decision", **scope)
    primary.add("The Atlas poster is black", key="decision", **scope)
    routes["cma/local"] = primary
    store = InMemoryStore(
        index=dict(
            dims=128, embed=embedding_model("local", dimensions=128), fields=["memory"]
        )
    )
    graph = open_engine("langgraph", client=store)
    graph.add("The Atlas poster is black", **scope)
    routes["langgraph/native"] = graph

    client = stack.enter_context(local_mem0())
    native = open_engine("mem0", client=client)
    native.add("The Atlas poster is black", **scope)
    routes["mem0/native"] = native
    mixed = stack.enter_context(Memory(":memory:", retriever=mem0_retriever(client)))
    mixed.import_mem0(native.get_all(**scope), run_id=scope["thread_id"], **scope)
    routes["mem0/cma"] = Route(mixed, provider="mem0", search_only=True)


def check_search(service, name, catalog):
    output = service.search("Atlas", engine=name)
    assert output["routing"]["engine"] == name
    assert output["routing"]["provider"] == name.split("/")[0]
    assert any("black" in row["memory"].casefold() for row in output["results"]), name
    if name.endswith("/cma"):
        assert catalog[name]["operations"] == ["search"]
        assert "black" in output["context"].casefold()
    if name == "cma/local":
        assert "red" not in output["context"].casefold()
    return len(output["results"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("hindsight", "everos", "checkout", "storage"):
        p.add_argument("--" + key, required=True)
    p.add_argument("--user", default="demo")
    p.add_argument("--thread", default="poster")
    p.add_argument(
        "--ecosystem",
        action="store_true",
        help="Include temporary CMA, Mem0 and LangGraph stores and a four-worker concurrency check",
    )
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
        if args.ecosystem:
            add_local_routes(routes, scope, stack)
        api = MemoryRouter(routes).bind(**scope)
        token = secrets.token_urlsafe(32)
        url = stack.enter_context(loopback(create_gateway({token: api})))
        service = stack.enter_context(RouterClient(url, token=token, timeout=120))
        catalog = service.catalog()["engines"]
        assert set(catalog) == set(routes)
        assert catalog["memcog/native"]["operations"] == ["search"]
        for name in catalog:
            print(name, check_search(service, name, catalog), flush=True)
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
        if args.ecosystem:
            assert len(catalog) == 10
            with ThreadPoolExecutor(max_workers=4) as workers:
                jobs = [
                    workers.submit(check_search, service, name, catalog)
                    for name in list(catalog) * 2
                ]
                for job in jobs:
                    job.result()
            usage = service.usage()
            assert all(
                usage[n]["requests"] == 3 and not usage[n]["failures"] for n in catalog
            )
            print("10 routes and 30 HTTP searches passed")
        print(json.dumps(usage))


if __name__ == "__main__":
    main()
