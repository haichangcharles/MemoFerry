# Changelog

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
