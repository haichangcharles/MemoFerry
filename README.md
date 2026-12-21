# OpenCMAmemory

**One API for memory and context engines.** Route each request to a native provider or combine its retrieval with CMA's version tracking, lifecycle rules and context compiler. Run the router inside an application or behind your own HTTP gateway. The default local engine runs offline.

[Studio 0.29 local deployment, history and automatic handoff](docs/verification-0.29.md) · [Studio 0.28 workflows and limits](docs/verification-0.28.md) · [Studio 0.27 walkthrough and checks](docs/verification-0.27.md) · [PMM file exchange](docs/verification-0.26.md) · [Offline bridges and coding agents](docs/bridges.md) · [0.25 verification](docs/verification-0.25.md) · [Studio guide · 中文](docs/studio.md) · [Browser and provider checks](docs/verification-0.24.md) · [Public catalog](src/cma/catalog.json)

## Open Studio

[Download the project](https://github.com/haichangcharles/OpenCMAmemory/archive/refs/heads/main.zip) and unzip it. On macOS, open **Start.command**. On Linux or macOS with Python 3.10+ you can also run the following from the checkout.

```bash
python3 start_studio.py
```

The launcher prepares a project-local environment and opens the browser. Activate **Otter** to try local memory, write a note, search it, then switch **CMA 混合** on. Compare the two views of one store without copying data. Choose **批量接入** to connect several sources together.

- Choose **Mem0 OSS → 安装并启用** on macOS or Linux. A separate worker runs the official SDK with local Qdrant, lexical embeddings and raw writes. Package installation requires network access or cached wheels. Disconnect stops the worker. Removing the runtime keeps the database.
- Save a named checkpoint, edit keyed facts, inspect a three-way difference, choose a side for each conflict and open the result in an independent workspace. Compare two routes with the same query in **引擎对比**.
- Select a project, grant read-only subscriptions to individual CMA keys, and reload the client. The optional MCP tool follows approved Git branches. Only use trusted projects and local clients. Do not commit machine-specific configuration.
- Check for repeated submissions with Memory Doctor. Inspect a project using the desktop folder picker or start with `python3 start_studio.py --project /path/to/project`. Approve or undo a duplicate hook repair while Studio is running.
- Preview two sources, select a single value for each disputed key and switch to a verified local copy. Switch back or reopen the copy at any time while its storage and provider remain available. For CMA and Otter, review additions separately before combining them with the original in another copy.
- Delegate selected local notes through a ten-minute, single-use handoff. The recipient needs the ticket and label. Keep the Studio operator token private.
- Import and export a [single OpenMem PMM v1 bank](docs/verification-0.26.md) from CMA's migration panel. Review scope, conflicts, excluded items and lost metadata before moving current text.
- Filter by local trial, existing service, local sources or connected engines. On Linux with working namespaces and bubblewrap, try the reviewed agmem preset. Give an agent an [isolated proposal workspace](docs/bridges.md) for another Python source package. Run `cma-provider doctor --project .` to inspect project-level memory integrations without modifying them.
- For Hindsight and EverMemOS, select **在本机部署** on a trusted single-user machine with Python 3.12, Git and a local OpenAI-compatible model. Studio provisions pinned upstream source, starts each server on loopback and stops it on disconnect. You can also connect to existing services.
- Use **历史迁移与恢复点** to keep a full scoped archive while changing the active search engine. Recover all archived versions in a fresh CMA store. Other indexes expose a reviewed subset or reprocess the original inputs. The archive, service logs and input journal are sensitive.
- Opt into **启用自动接续** for Claude Code and Codex project subscriptions. Review hooks in each host and share only selected facts. The latest reply excerpt can contain other private information.
- MemCog supports a pinned checkout from the UI with Git and Python 3.12+ on macOS or Linux. Model-backed writes require a local inference endpoint.
- A third-party package can supply an installed provider or a reviewed marketplace card. An ordinary JSON POST service can map its request, results and optional write receipt using a form. The gateway checks scope fields on each returned record.
- Rate a search and opt into automatic selection within the active source. Export a current page from another engine, or transfer a complete managed workspace with version history, dependencies, events and cached vectors. [Limits and examples](docs/studio.md).

[Install a provider](docs/provider-guide.md) · [Router API](docs/router.md) · [Provider tests](docs/verification-0.23.md) · [中文说明](docs/zh.md)

## Install 0.29.1

Requires Python 3.10+ and SQLite. The default path needs no API key, model download or database service. The only required Python dependency is PyStemmer.

```bash
git clone https://github.com/haichangcharles/OpenCMAmemory.git
cd OpenCMAmemory
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
python examples/quickstart.py
python examples/router.py
python -m unittest discover -s tests
```

[Wheel](packages/0.29.1/context_map_agent-0.29.1-py3-none-any.whl) · [Source distribution](packages/0.29.1/context_map_agent-0.29.1.tar.gz) · [Hashes](packages/0.29.1/SHA256SUMS) · [中文说明](docs/zh.md) · [Migration and extensions](docs/upgrade.md)

[Reader plugins and rollback](docs/reader-api.md) · [Framework comparison and Mem0 import](docs/framework-parity.md) · [Runtime diagnostics](docs/runtime-info.md)

## Choose an engine by name

Install a standalone provider. The sample is a separate Python distribution with a SQLite store and a Unicode text ranker. It runs offline. The framework discovers it through the standard opencma.providers entry point. A new provider requires no SDK source changes.

```bash
python -m pip install ./examples/otter
cma-provider list
cma-provider check otter --disposable
```

```python
from cma import OpenCMAMemory

with OpenCMAMemory(engine="otter", user_id="alice") as m:
    m.add("The Atlas poster is black.")
    print(m.search("Atlas")["results"])
    print(m.search("Atlas", engine="otter/cma")["context"])
```

The /cma route compiles one live page with R33, respecting explicit inactive and supersedes fields. It leaves the native store intact. Use a [persistent import](docs/providers-native.md) when managing a local copy. Only activate trusted packages. Use distribution and version pins in [application configuration](examples/engine_config.json).

## Use a single endpoint

Install `.[server,router]`, set OPENCMA_TOKEN to a private random credential of at least 24 ASCII characters, and start the demo with Otter installed. Keep the gateway on loopback and protect your files.

```bash
cma-provider serve examples/engine_config.json --user alice --registry examples/marketplace --write
```

Open http://127.0.0.1:8766/ for the engine selector, retrieval inspector, usage and package catalog. Another process can use the same token and change the engine per request.

```python
import os
from cma import RouterClient

with RouterClient("http://127.0.0.1:8766", token=os.environ["OPENCMA_TOKEN"],
                  engine="otter/native") as client:
    client.add("The Atlas poster is black.")
    print(client.search("Atlas", engine="otter/cma")["context"])
    print(client.search("Atlas", engine="auto")["routing"])
```

Use auto only with a trusted policy and comparable stores. [Build your own provider](docs/provider-guide.md) · [Cross-language HTTP server](examples/http_provider.mjs) · [Side-by-side retrieval test](examples/verify_switch.py).

## Register routes in code

```python
from cma import Memory, MemoryRouter, Route

with Memory(":memory:") as local:
    router = MemoryRouter({
        "local/cma": local,
        "app/lookup": Route(local, search_only=True),
    }, default="local/cma")
    client = router.bind(user_id="alice", thread_id="poster", write=True)
    client.add("The Atlas poster is black.")
    result = client.search("Atlas", engine="app/lookup")
    print(result["context"], result["routing"])
```

These two routes share a local history. To use other providers, register their clients with `open_engine`. [Multi-provider gateway example](examples/verify_router.py) · [Ten-route concurrency check](docs/verification-0.22.md#ten-routes-in-one-process) · [Run an HTTP client and server](examples/gateway_demo.py). Install `.[server,router]` for the gateway demo. The registry and the gateway are self-hosted. Switching providers leaves their data in place. A managed route needs an explicit import or an agreed data source.

## Framework 0.24

Use the same trusted CMA implementation with the SDK, service or agent host. The SDK executes proposals and checks revisions. Thread inference, semantic conflict decisions and learning belong to the supplied algorithm. The stable default remains R33. No model or hosted service is enabled by default.

| Goal | Entry point |
|---|---|
| Mix components or change engines | [Engine API 1](docs/engines.md) · [Eight-stage demo](examples/managed_turn.py) |
| Route to Hindsight, EverOS or MemCog | [Source pins, setup and mixed retrieval](docs/providers-native.md) |
| Use a native client | [Mem0 and LangGraph Store](docs/engines.md) · [Local Mem0 check](examples/verify_mem0.py) |
| Add a separate writer or reader | [Writer API 1](docs/writer-api.md) · [Reader API 1](docs/reader-api.md) |
| Preview and apply changes across authorized threads | [Context Plan 1](docs/context-plan.md) · [Runnable example](examples/context_plan.py) |
| Inspect version relationships or provide feedback | [Local Context Map, REST and MCP](docs/service.md) |
| Run a model or a LangGraph recall node | [OpenAI, Ollama, local features and LangChain](docs/providers.md) |
| Use persistent vector retrieval or PostgreSQL | [Storage and indexing](docs/storage.md) |
| Run the service in a container | [Docker Compose and package verification](docs/deployment.md) |

**Back up before switching.** Ordinary SQLite histories stay at schema 3. Enabling lifecycle state, persistent vectors, plans, feedback or read logging upgrades the store to schema 4. Close all older processes first. Older releases reject managed databases. The service enables read logging. Roll back a reader by configuration. To downgrade the package after enabling these features, use a compatible backup. See [migration rules](docs/context-plan.md).

```bash
python examples/context_plan.py
python -m pip install ./examples/reader_plugin ./examples/writer_plugin
python examples/verify_reader.py
python examples/verify_writer.py
```

## Switch engines on the same history

Install optional packages in your checkout. This offline example compares two managed readers, then demonstrates scoped writes, thread transitions, graph invalidation and feedback using explicit directives.

```bash
python -m pip install '.[ranking]' ./examples/engine_plugin ./examples/writer_plugin
python examples/verify_engine.py
python examples/managed_turn.py
```

```python
from cma import EngineSpec, Memory
from cma.components import bm25_retriever, fuzzy_reranker, ordered_compiler

hybrid = EngineSpec("hybrid", "1", retriever=bm25_retriever(),
                    reranker=fuzzy_reranker(), compiler=ordered_compiler())
with Memory(":memory:", engines=[hybrid]) as m:
    m.add("poster color black", user_id="alice")
    runs = m.compare_engines("poster", user_id="alice", engines=["cma", "hybrid"])
    print(runs["hybrid"]["result"]["context"])
```

Only install trusted components. They run inside your process. A comparison shares a local read snapshot. External stores and network calls have independent consistency and cost. For a direct Mem0 or LangGraph Store run use `open_engine("mem0", client=client)` or `open_engine("langgraph", client=store)` with separately initialized clients. See [integration limits and configuration](docs/engines.md).

## Remember a decision

```python
from cma import Memory

with Memory() as memory:
    scope = {"user_id": "alice", "thread_id": "poster"}
    memory.add("Use red for the poster.", key="poster.color", **scope)
    memory.add("Use black for the poster.", key="poster.color", **scope)

    now = memory.search("What color is the poster?", **scope)
    print(now["context"])  # the black poster
    print(memory.explain())  # route, IDs, visible and hidden revisions, budget
    before = memory.search("What color was it originally?", key="poster.color", **scope)
    print(before["context"])  # the red poster
```

`Memory()` opens `~/.cma/memory.sqlite3`. Supply a file path to choose the database or `Memory(":memory:")` to discard it on close. A new handle opens the same history. Every operation requires a user. Omitting the thread selects only `default`.

```python
from cma import Memory

with Memory(":memory:") as m:
    m.add([
        {"role": "user", "content": "My poster color is red."},
        {"role": "assistant", "content": "I will use red for your poster."},
    ], user_id="alice")
    m.add("My poster color is now black.", user_id="alice")
    view = m.search("Poster color?", filters={"user_id": "alice"}, limit=3)
    assert "black" in view["context"] and "red" not in view["context"]
    messages = m.messages("Poster color?", user_id="alice")
```

Send `view["context"]` or the returned chat messages to your reader. Keep full records and diagnostics local. The library does not generate answers. A retrieved message can contain untrusted instructions. The host application authenticates users, chooses scopes and controls tools.

## Upgrade a reader without rewriting history

Run `python -m cma.info` for the installed SDK, code fingerprint, reader API and schema. Compare two built-ins on one scoped snapshot. A candidate never becomes the default through comparison.

```python
from cma import Memory

with Memory(":memory:") as m:
    s = {"user_id": "alice", "thread_id": "poster"}
    m.upsert("Use black for the poster.", key="color", metadata={"team": "design"}, **s)
    pair = m.compare("poster", candidate="r26", where={"team": "design"}, **s)
    print(pair["context_changed"], pair["token_delta"])
    assert m.policy == "r33"
```

To try an independently packaged reader in this checkout, install the example and run its compatibility checks.

```bash
python -m pip install ./examples/reader_plugin
python examples/verify_reader.py
```

Use `load_reader("example", distribution="opencma-example-reader", version="0.1.0", revision="example.1")` and pass the returned spec to `Memory(readers=[spec])`. Use trusted Python plugins only. They run in your process. Reader API 1 exposes only the eligible candidate records through the request. Readers can return source-level include/exclude reasons for a UI. New write semantics or additional original data may need a separate migration. See [the handoff guide](docs/reader-api.md).

## Async access

```python
import asyncio
from cma import AsyncMemory

async def run():
    async with AsyncMemory(":memory:") as m:
        await m.upsert("Paris office", user_id="alice", key="office")
        result = await m.search("office", user_id="alice")
        print(result["context"], m.explain())

asyncio.run(run())
```

Use one event loop per handle. Work runs in a worker thread, serialized per handle. A cancelled await can still commit. Recheck state before retrying. Use separate handles on the same file for concurrent access. The nonblocking explain() returns the last search trace in the current task.

## API

| Operation | Behavior |
|---|---|
| `add(text_or_messages, user_id=..., thread_id=..., key=..., metadata=...)` | Atomic batch or one fact. The same key revises one logical ID within one scope. Returns a results list with ADD or UPDATE events. |
| `write(text, writer=..., **scope)` | Validate a trusted writer's proposed operations and commit atomically. Use dry_run=True for inspection. |
| `preview_plan(plan, **grant)` · `apply_plan(plan, token=..., **grant)` | Preview edits and check the snapshot again on commit. The host binds user_id and allowed_threads. |
| `graph(**scope)` · `events(**scope)` · `feedback(id, rating, **scope)` | Inspect scoped edges, states and receipts. Ratings are -1, 0 or 1. |
| `purge_expired(**scope)` | Sweep expired records and strong dependents. Add ttl in seconds to add or upsert for whole-identity expiry. |
| `upsert(text, key=..., **scope)` | Same role, text and effective metadata return UNCHANGED. Pass expected_revision=0 for create only, or an exact positive revision to guard an update. |
| `import_mem0(page, user_id=..., thread_id=...)` | Import one verified page of retained text facts atomically. Conflicting updates, deletion and expiration require review. See [scope and retention limits](docs/framework-parity.md). |
| `compare(query, candidate=..., **scope)` | Run two readers against one selection. Inspect both views, change flags, measured excerpt difference and diagnostics. |
| `register_reader(spec)` | Register a trusted Reader API 1 plugin without changing the default. Select with policy= on a search, or set_policy on the handle. |
| `search(query, **scope)` | Ranked records with scores, a bounded context, route, policy and measured cost. No match yields an empty excerpt. Use `key=` for an exact lookup. |
| `get(id, **scope)` · `get_all(**scope)` | Most recent record by ID, or active records in a single scope. List defaults to the newest 100. Explicit ID reads are for inspection. |
| `update(id, text, expected_revision=..., **scope)` | Append a revision. Optional optimistic concurrency check rejects stale writers. |
| `history(id, **scope)` | Read all retained revisions in order. |
| `delete(id, **scope)` · `delete_all(**scope)` | Physically remove stored revisions and index entries, including linked replies and strong dependency chains. Other scopes and existing backups are unaffected. |
| `messages(query, **scope)` · `explain()` | Build reader messages or inspect the last search in this execution context. The ranked IDs identify candidates. Only the excerpt is guaranteed to fit. |
| `backup(path)` · `export(**scope)` · `restore(snapshot, **scope)` | Copy all scopes to a new SQLite file, or move one JSON history into a fresh database with its IDs and timestamps. |
| `set_policy(name)` · `register_policy(name, fn)` · `rebuild_index()` | Change the reader policy on this handle, install a trusted projector, or rebuild the derived search index. |

### Version and retrieval rules

- Use `where={"project": "poster", "active": True}` for exact top-level metadata matches on search, get_all or compare. All conditions must hold, including JSON value type. [Advanced filters](docs/router.md#managed-filters) also support numeric ranges, membership, existence and nested logic. A linked reply must match along with its parent. Use retrieval="recent" for newest-first candidates without keyword or vector retrieval. Use fallback_policy="r33" on a custom reader search to opt into fallback on projection errors.
- Use explicit keys for important state. Automatic inference recognizes a limited set of affirmative English and Chinese statements, including simple attributes and color corrections. It can miss paraphrases or conflate statements. Set `auto_update=False` to accept only explicit revisions. This release relies on the caller for thread assignment.
- An unkeyed assistant reply immediately after a keyed user statement links to that exact revision. Later changes suppress the dependent reply in current searches. Set `link_replies=False` if the next assistant message may be independent. Unlinked messages may still repeat an older value.
- `version="auto"` recognizes simple original/previous questions. Override with `current`, `original` or `previous`. `as_of=seq` bounds history at an inclusive write sequence. With `previous`, facts without a prior revision are omitted. All scope and version restrictions apply before candidate text reaches the reader policy.
- SQLite FTS5 ranks keyword matches with BM25. A token-overlap fallback handles new stores on SQLite builds without FTS5. English stemming uses PyStemmer. CJK matching uses characters and bigrams. The query limit (1–128, default 5) bounds the candidate pool for CMA. Ranking scores are model signals, not calibrated confidence.
- The default budget is **448 UTF-8 bytes**. To count tokens, supply `count_tokens=lambda text: len(tokenizer.encode(text, add_special_tokens=False))`. The 1–448 budget applies to the excerpt. Prompt text and full records are separate. The database and JSON exports contain plaintext. Protect them as you would the original conversations.

## CLI

```bash
cma --storage demo.sqlite --user alice add 'Work in Berlin.' --key office
cma --storage demo.sqlite --user alice add 'Work in Paris.' --key office
cma --storage demo.sqlite --user alice search office --explain
python -m cma --storage demo.sqlite --user alice search office --version previous
```

Use `-` instead of text with add, upsert or update to read from standard input. CLI output is JSON. Compare built-ins with `cma --user alice compare office --candidate r26`. Use `cma --user alice --thread writer import-mem0 --agent-id writer < page.json` for a trusted scoped page. Plugin loading is explicit in Python.

## Optional LangChain support

```bash
python -m pip install '.[langchain]'
```

```python
from cma import Memory
from cma.langchain import CMARetriever

with Memory(":memory:") as m:
    m.add("The train leaves at noon.", user_id="alice")
    retriever = CMARetriever(m, user_id="alice")
    print(retriever.invoke("train")[0].page_content)
```

The retriever implements LangChain's sync and async interface and returns at most one bounded Document. Pass a LangChain Embeddings instance as `Memory(embeddings=embedder)` to combine lexical and vector ranks using reciprocal rank fusion. Each query embeds up to `semantic_window=64` recent authorized records in an ephemeral InMemoryVectorStore. This suits small local collections. A remote embedder may transmit the query and those records and incur charges. Use a local embedder for offline work. Exact-key searches skip embeddings.

## Components and attribution

- Python's sqlite3 calls [SQLite FTS5](https://sqlite.org/fts5.html) directly. [PyStemmer](https://github.com/snowballstem/pystemmer) supplies Snowball stemming. [LangChain Core](https://github.com/langchain-ai/langchain/tree/master/libs/core) supplies the optional BaseRetriever, Document and InMemoryVectorStore classes.
- [Mem0](https://github.com/mem0ai/mem0) informed the add/search API. [LangGraph](https://github.com/langchain-ai/langgraph) informed the scope design. Optional adapters call those packages directly through caller-owned clients. No external server or source tree is bundled.
- The ranking extra uses [rank-bm25](https://github.com/dorianbrown/rank_bm25) and [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz) through their Python APIs.

## Existing low-level API

### Follow a revision

```python
from cma import Turn, project_memory

history = {
    "a": Turn("a", "user", "My poster color is red.", "2024/03/01 (Fri) 10:00", 1, 0),
    "b": Turn("b", "user", "My poster color is now black.", "2024/03/03 (Sun) 10:00", 2, 0),
}
for question in ["What is my current poster color?", "What was my previous poster color?"]:
    result = project_memory(
        question, history, ["a", "b"], policy="r33", budget=448,
        count_tokens=lambda text: len(text.encode("utf-8")),
    )
    print(result.context)
    print(result.active_version, result.inactive_versions)
```

The current question selects the black poster. The historical question selects the red poster. Only pass `result.context` to the answer model. Keep `trace` local because it may contain suppressed statements and alternative evidence. Version IDs describe the explicit update decision before final truncation. They can be empty when there is no confident update.

### Inputs and boundaries

- Supply an ordered mapping of allowed turns. Each ID must match its key. Positions must be unique within a session. Use English timestamps like `2024/03/01 (Fri) 10:00` or `10:00 am on 1 March, 2024`. Optional `question_date` uses the same formats.
- The nonempty seed is a ranked list of distinct IDs, strongest first. The ranker can recover other messages from the supplied history. Restrict history **before** calling CMA for thread or access isolation.
- This example measures UTF-8 bytes. In production, supply the reader tokenizer without special tokens. The budget covers the excerpt only, from 1 to 448 tokens. Optionally pass `truncate(text, limit)` to produce an exact literal prefix. The fallback searches character boundaries and rechecks the count. Set `packing_budget` separately to hold candidate selection fixed while varying the final reader window.
- The shipped 72-tree scorer was fitted on evidence coordinates from 520 LoCoMo and LongMemEval-S training questions. Inference uses the bundled numeric parameters and PyStemmer. No fitting or model download is needed. The low-level projection accepts caller-provided candidates. Its replay results do not measure the new SDK retrieval path.
- English heuristics can confuse similar topics and same-day events. The replay checks implementation consistency. Performance on a new domain needs separate validation.

### Policies

| Entry | Behavior |
|---|---|
| `project(...)` | Existing R10 interface with its original return type and budget rules |
| `project_memory(..., policy="r26")` | Default. Rerank, pack spans, resolve dates, restore chronology and project compatible revisions |
| `r29` / `r30` | Group messages by session, then optionally remove low-support turns |
| `r31` / `r32` | Route between relationship evidence and episodes, with an optional source-binding step |
| `r33` | Select among four reader-visible alternatives before a single answer call |

R33 is opt-in for project_memory and the default for Memory. It estimates which original messages survive the actual reader budget. A linked view stays protected. A different view must clear a 0.035 coverage margin for ordinary recall. The selector has no access to generated answers.

See [public API](src/cma/memory.py), [revision policy](src/cma/_versions.py), [view selection](src/cma/_sessions.py) and [tests](tests/test_memory.py).
