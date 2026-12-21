# Studio integration record · 2026-12-21

The tests below measure connectivity, lifecycle behavior and portability. They do not estimate LoCoMo or LongMemEval accuracy. No hosted model or paid inference was used.

## Official backends

The upstream checkouts remained at the revisions in [backends.py](../src/cma/backends.py). See [provider setup](providers-native.md) for service requirements. The disposable API servers, database, embedding service and model process were separate from Studio.

| Backend | Revision | Configuration |
|---|---|---|
| [Hindsight](https://github.com/hindsightai/hindsight) | 924e61eedfd0086c6031fd62fbd7c25cdfb15da4 | Official client 1.3.3, API, PostgreSQL, pgvector, local 384-dimensional hashed embeddings and RRF |
| [EverOS](https://github.com/EverMind-AI/EverOS) | d38fcd236bfe5c548220ccfcb9c4d9e0dc42bf27 | Official v2 local server, keyword retrieval, without remote embedding or reranking |
| [MemCog](https://github.com/WeAgentAI/MemCog) | fff97b2d419039f083a0f27802e62e650d3b0fdc | Pinned upstream store builder, file store, navigation and agent. The worker attaches a local model transport for the upstream placeholder |

The inference server ran Qwen3.5-4B GGUF on CPU with an 8,192-token context and reasoning disabled. Upstream extraction methods and prompts differ. EverOS used the local lightweight configuration from the prior integration. The UI tests use real HTTP and Chromium.

### Fresh writes through the adapters

[verify_backends.py](../examples/verify_backends.py) wrote a decision about a black Atlas poster to each independent store. The checks polled native retrieval, tried a second user and a second thread, imported twice and deactivated local records. All three native stores still returned the decision after local deactivation.

| Source | Native results | Managed results | Other user or thread results | Managed after deactivation |
|---|---:|---:|---:|---:|
| Hindsight | 1 | 1 | 0 | 0 |
| EverOS | 1 | 1 | 0 | 0 |
| MemCog | 3 | 3 | 0 | 0 |

MemCog also answered black through its independent question-answering agent with a mem_read_batch call. The retrieval UI does not invoke that agent automatically.

### Browser writes to new stores

In a separate scope, a single batch connected all three services. Chromium selected each engine, enabled the CMA view, wrote one decision about a purple Cedar poster, searched that view and switched back to native. The table records the first browser write trial in seconds since the start of each write. The interface polled reads after acceptance. Background indexing, polling and unrelated test load contribute to these observations. The three backends return different units. Latencies and counts should not be ranked.

| Source | Write acknowledged | First verified mixed read | Verified native read | Mixed / native result counts |
|---|---:|---:|---:|---:|
| Hindsight | 82.1 s | 82.3 s | 82.5 s | 1 / 1 |
| EverOS | 114.2 s | 166.4 s | 166.5 s | 1 / 1 |
| MemCog | 77.5 s | 78.4 s | 79.3 s | 3 / 3 |

[Browser write reproduction](../examples/verify_studio_write.py) requires a disposable empty Studio root, three provisioned sources, a model endpoint and Playwright Chromium. The script creates a new user. Only run this test on disposable systems. It can trigger inference.

```bash
export CMA_TEST_MODEL_URL=http://127.0.0.1:18569/v1 CMA_TEST_MODEL=qwen-local
python examples/verify_studio_write.py --live --root ./empty-studio --memcog ../MemCog --hindsight http://127.0.0.1:18570 --everos http://127.0.0.1:18571
```

[The independent switching test](../examples/verify_studio.py) supports --live for pre-seeded Atlas stores. It expects an empty Studio profile and the seeded MemCog storage directory at ROOT/memcog. A rapid selection test initially observed the previous route. The UI now disables controls during reconfiguration and the browser test waits for the new route to be acknowledged before switching modes. Single connections, disconnection, a three-source batch and all six routes passed.

## Distribution, form mapping and routing

- The first-run launcher built an isolated Python 3.12 environment on Linux. The MemCog card fetched the pinned GitHub source after confirmation and performed a clean empty-store search. The production-style adapter checks above used another pinned checkout. A physical Mac was not used.
- A fresh independent Kiwi project was generated outside the checkout and built as a wheel. It was first loaded via an approved local catalog without installing Kiwi into the interpreter. The second run installed Kiwi into the Studio interpreter and started without the catalog. Both runs verified a single native write and native and mixed reads through Chromium.
- [The nonstandard JSON service](../examples/verify_json_form.py) implements POST /find and /notes with nested keys and no framework client. The UI entered the mappings, wrote a record once and recovered it in both modes at 1,230 and 360 pixels. Separate tests reject foreign scopes, unsafe write paths and mismatched write receipts.
- A negative rating changed the next automatic Otter read from mixed to native. Tests cover replay, grant separation, disabled learning, persistence in Studio and cost constraints. These are routing invariants. They establish no quality gain on unseen user tasks.
- [Workspace migration tests](../tests/test_archive.py) used three grants across two users, preserved revisions, dependency edges, expiry state, audit events and vector data through SQLite, PostgreSQL and SQLite, and compared the exported data after each transfer. Separate tests cover 158 records, rollback on an unauthorized second scope, expiration and nonempty destinations. Native services can only expose the data their interfaces provide.
