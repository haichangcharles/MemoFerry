# Memory Router API 1

OpenCMAmemory gives applications one interface for several independent memory providers. The host chooses which providers may receive each user's data. Applications choose a route per request and can inspect the outcome. CMA is the bundled engine. Native routes work without a CMA database.

## Engine names and hosted providers in 0.23

[Configuration, development and distribution](provider-guide.md) · [Working JSON](../examples/engine_config.json). Use RouterClient(url, token=token, engine="otter/native") for a default. Changing engine in search selects a preauthorized route. Installed provider discovery only happens on the host. The new root page serves a read-only console. Supplying a Marketplace to create_gateway enables authenticated GET /v1/marketplace and GET /v1/marketplace/{digest}. Only an administrator with filesystem access can publish. The remote provider adapter verifies a scoped binding and expected response identity. An older gateway without binding can still be called directly with RouterClient.

AutoPolicy is opt-in for search only. Each explicitly granted offer has a normalized quality prior, optional estimated USD per call and initial latency in milliseconds. Auto selection excludes unsupported filters, missing required prices and over-budget estimates. It subtracts weighted cost, latency in seconds and recent failure rate from quality. It issues one search. No implicit failover, model-trained selection or billing is involved. Catalog offers are visible to authorized clients. Do not include secrets in public metadata. A leaderboard run explicitly queries every named route.

## Run a local gateway

Use Python 3.10+ and a checkout of this repository.

```sh
python -m pip install '.[server,router]'
python examples/router.py
python examples/gateway_demo.py
```

The second example starts a loopback Uvicorn server, calls it with a fresh bearer token, and closes both. For a remote client alone install `.[router]`. To expose the optional multi-provider gateway in your own ASGI app, create one registry per process. Keep its clients alive until all requests finish. The existing `cma-serve` command serves the separate [Context Map application](service.md).

```python
# application.py
import os
from cma import Memory, MemoryRouter, Route
from cma.gateway import create_gateway

store = Memory("team.sqlite3")
router = MemoryRouter({
    "local/cma": store,
    "local/lookup": Route(store, search_only=True),
}, default="local/cma")
access = router.bind(user_id="alice", thread_id="poster",
                     allow=["local/cma", "local/lookup"], write=True)
app = create_gateway({os.environ["ROUTER_TOKEN"]: access})
```

Use a different strong token for each grant, for example from `secrets.token_urlsafe(32)`. Pass it privately to the server and the client. Run `uvicorn application:app --host 127.0.0.1 --port 8766`. Close the store on application shutdown. For deployment, terminate TLS, enforce request size, rate and concurrency limits, and protect server logs. Calls can contain private text. Never take a provider URL, a credential, a plugin path, or a grant from model output.

```python
import os
from cma import RouterClient

with RouterClient("http://127.0.0.1:8766", token=os.environ["ROUTER_TOKEN"]) as client:
    print(client.catalog())
    client.add("The Atlas poster is black.", engine="local/cma")
    hit = client.search("Atlas", engine="local/lookup")
    print(hit["results"], hit["routing"])
    print(client.usage())
```

Replace `client` with `access` for in-process calls. RouterClient accepts HTTPS endpoints and local HTTP, ignores environment proxies, refuses redirects and uses a 60 second HTTP timeout by default. Set a longer timeout for local generation. No write is retried by the router.

## Register a provider twice

This example uses a running Hindsight service and `.[hindsight]`. Use a dedicated disposable bank for experiments. The host imports an authorized page before offering the managed route. `HindsightSession` creates the official synchronous SDK on a dedicated thread, including its event loop and close operation. Use this wrapper when sharing a client between workers. A normal Hindsight instance is also supported on its original thread.

```python
from cma import HindsightSession, Memory, MemoryRouter, Route, external_retriever, open_engine

scope = dict(user_id="alice", thread_id="poster")
with HindsightSession(base_url="http://127.0.0.1:8888", timeout=600) as h:
    native = open_engine("hindsight", client=h)
    native.add("My Atlas poster is black.", **scope)
    with Memory(":memory:", retriever=external_retriever(native)) as m:
        m.import_external(native, "Atlas", ttl=3600, **scope)
        app = MemoryRouter({
            "hindsight/native": native,
            "hindsight/cma": Route(m, provider="hindsight", search_only=True),
        }).bind(**scope)
        for engine in app.catalog()["engines"]:
            result = app.search("Atlas", engine=engine)
            print(engine, result["results"], result.get("context"))
```

A native read preserves the provider's ordering. A mixed read restricts live hits by local authorization, matching text and source, lifecycle and budget, then compiles a context. Set a distinct `instance` on both import and retriever for each installation of the same provider. A mixed read can legitimately return fewer records. Switching routes never moves a store. Configure import, expiry and upstream deletion explicitly. [Provider instructions](providers-native.md) cover EverOS and MemCog. [Mem0 and LangGraph](engines.md) have separate native contracts.

## Routes and grants

| Operation | HTTP | Input |
| --- | --- | --- |
| catalog | GET /v1/engines | Only permitted engines, operations, metadata filter support and managed manifests |
| add | POST /v1/memories | text, engine |
| search | POST /v1/search | query, engine, optional limit, where and fallback |
| get_all | POST /v1/list | engine, optional limit and where |
| answer | POST /v1/answer | query, engine, when supported |
| usage | GET /v1/usage | Counts per bound handle |

Engine names such as `everos/native` are host-defined. A default is optional. The first and only route in a single-route grant is selected automatically. Multi-route grants without a default require explicit selection. The token binds one user and one thread. The body cannot override either. Bindings are read-only by default. Supply an explicit allow list for each client because omitting it grants visibility to every registered route. A grant can authorize a provider answer that itself incurs model cost. Use `Route(client, search_only=True)` to restrict it to retrieval. A managed engine with a custom retriever does not expose raw inventory through the gateway.

A native plugin is a trusted synchronous object with a name, search(query, *, user_id, thread_id, limit), and add(text, *, user_id, thread_id) if writable. Return a dictionary with a results list. Each search result needs a nonempty string id and memory and should include the verified user_id and thread_id. The adapter must enforce the provider's own scope before returning results. Optional get_all and answer are advertised when callable. A supported_operations collection may further restrict the methods. Pass `Route(plugin, provider="acme", search_only=True)` to use a custom search service without changing the SDK. Use [Engine API 1](engines.md) for a managed algorithm operating on CMA records.

By default a request contacts exactly one route. A search may supply up to three distinct fallback names. All must be approved before the first call. A recognized connection failure, timeout or explicit ProviderUnavailable can activate another target. Empty results, validation failures, denied access, and HTTP status errors do not activate another target. A fallback can send the same query to another provider and can read different data. Pre-authorize only allowed destinations. The router never automatically fans out or mirrors writes.

Successful responses include routing.id, requested, engine, provider, operation, attempts and reported_usage. Attempts count provider invocations, including failed attempts. Totals are process-local and reset on restart. They cover only counters actually reported to the router. Missing usage stays null. Costs, background extraction, embeddings and nested operations can be unmetered. Treat these as diagnostics. For a WriteUnconfirmed exception or HTTP 502 with write_unconfirmed, inspect the returned provider and session_id before deciding whether to retry. Other interruptions can also leave uncertain writes.

## Managed filters

```python
where = {"$and": [
    {"project": {"$in": ["atlas", "borealis"]}},
    {"priority": {"$gte": 2, "$lt": 5}},
    {"$or": [{"approved": True}, {"reviewer": {"$exists": True}}]},
]}
rows = client.search("poster", engine="local/cma", where=where)
```

Use metadata on the SDK's Memory.add or upsert to populate these fields. The gateway's portable add accepts text only. Top-level fields support scalar equality and $eq, $ne, $in, $nin, $exists, $gt, $gte, $lt, $lte. Combine with $and, $or and $not. Equality preserves JSON types. Numeric ordering excludes booleans. $ne and $nin both require a present key. $exists distinguishes null from missing. Lists are limited to 32 choices. Complex predicates have depth, size and parameter limits. Flat dictionaries keep the original exact-match behavior. SQLite and PostgreSQL apply predicates before limiting local candidates, including checks on reply parents. Native routing rejects where on every path, including fallback targets, to avoid silently dropping a restriction. A managed filter limits local evidence. A configured external retriever can still receive the query and search its own store.
