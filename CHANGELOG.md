# Changelog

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
