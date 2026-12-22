# Changelog

## 0.33.0

- Package Studio and MCP with the default installation; add `memoferry studio` with automatic Git project discovery and separate local storage per project.
- Add a first-run path to create keyed facts and share them with another coding client using a reviewed peer grant.
- Enable Codex configuration on Python 3.10 through the TOML compatibility reader. Keep legacy launcher and explicit storage paths compatible.
- Add clean-install and agent continuity acceptance tests. See [verification and boundaries](docs/verification-0.33.md).

## 0.32.0

- License MemoFerry under Apache 2.0 and include license metadata and text in both distributions.
- Document cross-agent handoffs, session continuity, local workspace branching and support for multiple memory engines. Include a two-session SQLite example on PyPI.
- Add clean-environment checks for the published wheel. No database migration is required.

## 0.31.0

- Compare the local SDK with Recent and Keyword using [Personal Memory Benchmark](docs/pmb.md). Use `memoferry benchmark` or `pmb evaluate --engine memoferry` with PMB 0.3+. The standalone `memoferry-pmb` adapter also works with PMB 0.2.
- Preserve source IDs across revisions and isolate replay in memory per query. PMB stays optional. No storage or reader migration is required.

## 0.30.0

- Package the SDK as `memoferry`. Add `memoferry --version` and `python -m memoferry`. Keep the existing CLI and Python API.
- Update the provider generator, standalone examples, bundled Otter 0.2.1 and Docker build. Use a [fresh virtual environment](docs/upgrade.md) when upgrading.
- Add a manual PyPI workflow with isolated installation checks. See [release status and setup](docs/release.md).

## 0.29.2

- Add `from memoferry import Client, Memory`. Existing `cma` imports, entry points, configuration, and stored data remain compatible. No database migration is required for this SDK entry point.
- Publish bilingual quickstarts, the static project site source, a Python reference and a Studio walkthrough. See the [release checklist](docs/release.md).

## 0.29.1

- Stop managed services during ASGI shutdown, before Uvicorn can re-raise SIGTERM. Finish independent cleanups even after a provider fails to stop.

## 0.29.0

- Provision Hindsight and EverOS from pinned upstream revisions with local model checks, private data folders, restart, shutdown and separate runtime removal.
- Add opt-in project hooks for authorized Claude Code and Codex subscriptions, reply freshness checks, revocation and configuration drift checks.
- Add scoped archive checkpoints with shared immutable records, journal capture, native inventory, replay to isolated indexes and independent CMA recovery. Back up the entire closed workspace before upgrading. Explicitly revoke hooks before downgrading.
- Compare siblings with a matching fork point, evaluate paired retrieval on up to 50 queries, and audit project Codex hook configuration in Memory Doctor.
- See [verification and limitations](docs/verification-0.29.md).

## 0.28.0

- Add on-demand local Mem0 OSS and Qdrant setup, a disposable readback test, worker monitoring and verified removal. Offline raw writes use no model.
- Fork full scoped CMA checkpoints, inspect keyed history, compare two routes and resolve divergent edits into independent copies.
- Grant project MCP subscriptions to selected record IDs and Git branches. Changes, disappearance and revocation are checked on each pull. Studio now includes the MCP dependency.
- Existing stores and provider APIs retain their formats. Back up the closed workspace before upgrading. Revoke grants before downgrading, and keep separate copies of any project configuration. An older Studio can discard the new registry when saving.

## 0.27.0

- Add Studio Memory Doctor with local folder selection, duplicate submission confirmation, rescan and reversible cleanup of exact same-group Claude hook commands.
- Build reviewed local CMA, Otter and pinned agmem copies with readback verification. Restore the source route, reopen the copy, or bring newly added and changed CMA and Otter notes into another reviewed copy.
- Add scoped handoffs with revocable one-use tickets and per-recipient progress, including a loopback CLI.
- Preserve the managed memory schema and provider API. Older Studio versions can discard the new route index when saving. Back up the entire closed workspace before downgrading. See [scope and evidence](docs/verification-0.27.md).

## 0.26.0

- Add reviewed single-bank PMM v1 file interchange for local CMA, with import preview, explicit scope acceptance, source tracking, conflict refusal and transaction rollback.
- Verify upstream OpenMem tool functions with a local Mem0 SDK, disposable SQLite and PostgreSQL storage checks and desktop and narrow browser runs. See the [compatibility limits](docs/verification-0.26.md).
- Preserve existing schemas, dependencies, archive and routing defaults. A PMM file may omit the original thread identity.

## 0.25.0

- Add offline bridge v1 with disposable verification, digest approval, per-scope workers, rollback, revocation and optional snapshot removal. This mode requires Linux with bubblewrap and working namespaces. Existing Python plugins remain trusted.
- Add a reviewed agmem source preset, setup filters and opt-in, read-only project diagnostics for overlapping memory hooks and MCP endpoints. No automatic config edits or data transfers.
- Retain existing storage schemas and CMA reader policy. [Evidence and limits](docs/verification-0.25.md).

## 0.24.0

- Add [Studio](docs/studio.md), a local interface for batch setup, source selection, native and CMA reads, explicit writes, feedback and file transfer. Ship the source launcher and a reviewed offline Otter sample with its digest.
- Discover installed packages, accept operator-reviewed extension catalogs, support an optional pinned MemCog download and map JSON POST services through a form. Service deployment and model provisioning remain independent.
- Learn from scoped search receipts when enabled. Studio limits automatic reads to the active store. Add transactional workspace interchange between SQLite and PostgreSQL with explicit access ceilings.
- Keep reader R33, existing schema versions, standalone gateway behavior and SDK defaults. [Evidence and limits](docs/verification-0.24.md).

## 0.23.0

- Add Provider API 1 with independently distributed entry points, application-local registration, optional package pins, a project generator and compatibility checks. Installed packages load only on explicit selection.
- OpenCMAMemory selects a native engine or a one-page CMA view by name. Provider-declared supersession and inactivity are honored by managed reads. Native views preserve provider behavior. Existing clients and database formats remain supported.
- Add scoped remote provider binding, a Node reference implementation, configuration-driven gateway, browser console, local registry and read-only HTTP marketplace. Installation is a separate administrative action with an exact version and digest.
- Add a limited portable fact format, search-only auto selection and a labeled retrieval leaderboard with per-case diagnostics. [Verification and limitations](docs/verification-0.23.md).

## 0.22.0

- Router API 1 adds scoped MemoryRouter grants, RouterClient and an optional HTTP gateway. Clients can inspect capabilities, select native or managed engines and see routing attempts and usage. Explicit search fallback handles selected transport failures. The router never retries a write.
- Add Hindsight, EverOS and MemCog adapters plus managed retrieval over verified imports. HindsightSession keeps the official client on one event loop. MemCog needs a pinned source checkout, a POSIX Python 3.12+ worker and a local model for generation. Track uncertain EverOS and MemCog writes by session ID.
- Add typed metadata predicates before candidate selection on SQLite and PostgreSQL. A route with a custom managed retriever hides raw inventory. New verification examples exercise actual loopback HTTP, Mem0 and optional live provider services.
- Existing storage formats, default R33 policy and required dependencies are unchanged. See [verification details](docs/verification-0.22.md) before using live engines.

## 0.21.0

- Engine API 1 adds eight replaceable stages, pinned distribution loading, isolated per-handle selection, managed comparisons and an installable example. R33 remains the default. No new required packages or schema changes.
- Add staged turn and feedback previews, scoped graph references, metadata in plan writes and optional agent tools in FastAPI and MCP. Paused threads require explicit resume before writer calls. Re-preview outstanding plans after upgrading or changing feedback.
- Add native synchronous Mem0 and LangGraph Store adapters. The optional Mem0 retrieval component checks live results against authorized imports. The ranking extra provides BM25Plus and WRatio adapters.
- Include offline checks for real Mem0 with local Qdrant, LangGraph Store, independent engine installation, plugin composition and switching back. External stores remain separate and require explicit retention management.

## 0.20.0

- Add Writer API 1 and Context Plan 1 with explicit scope binding, dry runs, revision guards and atomic changes across threads.
- Add lifecycle controls, strong and reference edges, expiry, feedback, read tracing and a browser-based Context Map. Scope exports include lifecycle data when needed. Expiring Mem0 facts require explicit opt-in and a verifiable deadline.
- Support optional native PostgreSQL storage, pgvector, sqlite-vec, OpenAI and Ollama clients, local feature embeddings and a LangGraph node.
- Supply FastAPI and stdio MCP entry points, Docker Compose, package checks and two-version replay. No required dependency change. R33 remains the default.
- Close legacy processes before upgrading. Managed features use schema 4 and cannot be read with 0.18 or 0.19. Ordinary histories remain compatible with schema 3. Review strong-dependency deletion semantics before creating graph links.

## 0.19.0

- Add versioned reader plugins, pinned entry points, scoped source revisions, optional per-source explanations, same-snapshot comparison and explicit fallback.
- Add AsyncMemory, typed metadata equality filters, transactional keyed upserts and scoped offline Mem0 imports. Extend the CLI and optional LangChain retriever.
- Add runtime checks, a separately installable reader and cross-version replay scripts. SQLite schema 3, history v1 and the built-in algorithms and defaults are unchanged.
- Projector outputs must have valid IDs, finite scores and a matching budget. Existing custom readers returning invalid output now raise before their output can reach a model.

## 0.18.0

- Add persistent Memory, a JSON CLI, transactional updates, scoped history, scoped deletion, checkpoints and backup.
- Search with FTS5, filter revisions and dependent replies before ranking, and route the excerpt through R33 by default.
- Add trusted policy extensions, optional LangChain retrieval and semantic rank fusion.
- Preserve the frozen project and project_memory interfaces. Older stateless versions had no managed database.

## 0.17.33 (engineering preview)

- Add project_memory with R26 as the default and R29–R33 as explicit options.
- Bundle the numeric reranker and expose update provenance, decisions and bounded excerpts.
- Preserve the project API and the R10 archives.
- Add an offline version-switching example and tests for scope, fallback and budgets.

## 0.15.10 (R10 engineering preview)

- Initial standalone CMA context projector with a synthetic demo and unit tests.
- Research artifacts, credentials, data, model weights, and competitor repositories are not part of the package.
