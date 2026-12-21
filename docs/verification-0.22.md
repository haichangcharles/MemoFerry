# Integration record for OpenCMAmemory 0.22.0

Run date 2026-12-21. These tests establish that calls reach the selected provider and that managed reads enforce the local lifecycle. The input was a disposable English decision about using black for the Atlas poster. This is a functional check with one example per seed. It does not measure retrieval quality, benchmark accuracy, model cost or superiority over another system.

## Shared gateway

[verify_router.py](../examples/verify_router.py) seeded three independent in-memory stores from the existing provider data, bound one read-only grant, started a loopback Uvicorn server, and issued requests with RouterClient. Each route returned a result containing the requested decision. Every managed route also had to include the decision in its compiled context.

| Official provider | Native route | Native hits | Managed route | Managed hits | Completed HTTP searches |
| --- | --- | ---: | --- | ---: | ---: |
| Hindsight | hindsight/native | 2 | hindsight/cma | 2 | 2/2 |
| EverOS | everos/native | 1 | everos/cma | 1 | 2/2 |
| MemCog | memcog/native | 3 | memcog/cma | 3 | 2/2 |

Each provider returns a different unit, respectively facts, episodes and pages. Scores and counts across rows cannot be compared. The authorization check rejected a seventh request to write through a read-only grant. All six authorized calls were recorded once. The six searches did not report model token totals. No remote paid model was used.

## Fresh writes in independent scopes

The successful fresh-store [provider checks](../examples/verify_backends.py) used the same decision and new user identifiers. Each check called the provider's actual write path, polled native search without writing again, checked a different user and a different thread, imported the returned page twice, compiled with R33, then deactivated the imported records. The native records were still accessible in the original scope after this local deactivation.

| Provider | Native / mixed hits | Other user / thread hits | After deactivation | Compiled UTF-8 bytes | Reported write tokens | Time until first positive search after write returned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Hindsight | 1 / 1 | 0 / 0 | 0 | 166 | 3,850 | 0.02 s |
| EverOS | 1 / 1 | 0 / 0 | 0 | 229 | unknown | 54.39 s |
| MemCog | 3 / 3 | 0 / 0 | 0 | 448 | 2,404 | 1.02 s |

These are single observations, including polling granularity, with generation and service startup excluded from the last column. They are not comparable latency estimates. Hindsight returned a different number of facts across two initializations. MemCog's six reported generation calls in the successful fresh write used 271, 515, 858, 139, 374 and 247 total tokens. Its separate agent run invoked mem_read_batch twice and answered black. One earlier fresh MemCog write produced only a source page and failed before a usable context page appeared. The failing scope was left alone. The successful check used another scope. No success rate is inferred from these trials.

## Configuration and limitations

- [Official revisions and commands](providers-native.md). All three provider checkouts remained clean. Server and model dependencies ran outside the SDK. Model-backed steps used Qwen3.5-4B GGUF on CPU via a loopback llama.cpp server with reasoning disabled. The first server used a 16,384-token context. The independent fresh runs used 8,192 to reduce memory pressure. Upstream prompts and generation settings differ.
- Hindsight used the official Python client and API, PostgreSQL with pgvector, local 384-dimensional hashed character n-grams for embeddings, reciprocal rank fusion, and no background worker. It tested retain and recall. A real cross-thread HTTP failure prompted the introduction of HindsightSession. A missing bank is treated as empty only for the exact upstream missing-bank response.
- EverOS used the official v2 server with keyword search. Embedding and reranking services were disabled. The test configuration disabled extract_user_profile, split_episode_by_owner and summarize_episode. An extracted session can remain temporarily absent from keyword search. A positive hit is separate from flush acceptance.
- MemCog ran from the exact pinned source in its own Python process. The upstream model function was empty. The worker attached a local OpenAI-compatible transport in process with a 1,200-token cap per call. The official session builder, file store, search, page reader and agent ran unchanged. The gateway's read-only page search and the separate model-backed agent call are distinct operations.
- [Mem0 test](../examples/verify_mem0.py) used mem0ai 2.2.1 and qdrant-client 1.20.1. Direct and mixed routes, foreign scopes and local deactivation passed with nine loopback embedding requests and no generation. Optional spaCy and fastembed features were absent. The test used infer=False. LangGraph Store is covered by the native adapter tests.
- Automated compatibility jobs cover the SDK, offline HTTP demo, local Mem0, LangGraph and container. The live Hindsight, EverOS and MemCog checks are opt-in and require separately provisioned services and data. Integration fixtures and counts above must stay separate from LoCoMo or LongMemEval results.
