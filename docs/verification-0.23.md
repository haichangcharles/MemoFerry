# Provider release checks · 2026-12-21

These are engineering checks. The short fixture exercises protocol and lifecycle behavior. It supplies no LoCoMo or LongMemEval scores.

## Independent developer and consumer

1. Built an SDK wheel before creating Otter. In an independent development environment outside the SDK checkout, used the installed generator to create a separate Git project, then wrote a Unicode-aware SQLite text ranker. The SDK contains no Otter import or provider name branch.
2. Built a wheel in that project. Installed it and the SDK in another clean virtual environment. Python isolated mode loaded both from site-packages. Entry point discovery, scoped writes, native reads, stable IDs and R33 compilation passed. The project was copied into [examples/otter](../examples/otter) for reproduction.
3. Updated the independent project to report explicit supersession and inactive records. In one consumer environment installed versions 0.1.0, 0.2.0, 0.1.0 and 0.2.0 using the catalog CLI. Eight native and mixed reads retained the same stored ID. The SDK Python source digest was unchanged throughout the four installs. This proves compatibility for the tested ordinary record. An older plugin can ignore newer invalidation metadata. Do not downgrade a live store without an appropriate backup.
4. The [sample catalog](../examples/marketplace) in the Git repository contains both distributions. The files are also pinned in [SHA256SUMS](../examples/marketplace/SHA256SUMS). They have not been published to PyPI. The SDK wheel does not bundle third-party providers.

## Revision test

The [switch test](../examples/verify_switch.py) sends two identical queries before and after a user-confirmed link between two existing records. It checks the current poster color and an independent cover. The query suite digest is identical across conditions. The native store keeps the old record accessible by design. The framework receives explicit lifecycle evidence and uses it in the compiled view. It does not infer the correction from unstructured text.

| Provider state | Route | Required evidence present | Forbidden evidence present | Both checks passed |
|---|---|---:|---:|---:|
| No relation | otter/native | 2/2 | 1/2 | 1/2 |
| No relation | otter/cma | 2/2 | 1/2 | 1/2 |
| Confirmed replacement | otter/native | 2/2 | 1/2 | 1/2 |
| Confirmed replacement | otter/cma | 2/2 | 0/2 | 2/2 |

A query matching only the old color also returns no mixed results because the plugin flags the old ID as inactive. With just an edge on the newer record, a search page omitting that newer record would not provide enough information. The SDK rejects cycles. These two labeled cases cannot establish a statistical advantage.

## Transport, installation and interoperability

- [Network verification](../examples/verify_provider_network.py) uses a real loopback server. A Node client accessed the Python gateway. A [standalone Node server](../examples/http_provider.mjs) with no Python dependency served a Unicode-scoped grant, accepted a write and provided native, inventory and mixed reads. The Python gateway denied incorrect scope binding.
- A clean environment retrieved the example wheel from the authenticated catalog, verified its digest, installed it and completed the compatibility check. The first bare SDK test lacked httpx. Remote discovery and installation require the router extra. Local plugins need no HTTP library.
- [Console check](../examples/verify_router_ui.py) ran Chromium at 1,240 and 360 pixels, verified connection, query rendering, escaped markup, empty browser storage and clearing the view on disconnect.
- Official Mem0 2.2.1 with Qdrant and LangGraph InMemoryStore both worked by name and through the new live CMA view. A Mem0 page migrated into an independent CMA store. The earlier [three-provider checks](verification-0.22.md) document Hindsight, EverOS and MemCog on the previous release. No fresh model-backed run on those three is claimed here.
- CI installs an additional generated package, runs the independent network test, verifies packaging and upgrade behavior, and tests the two browser interfaces. The native job uses local embeddings. Automatic selection tests use configured priors and controlled transport failures. No paid model was involved.
