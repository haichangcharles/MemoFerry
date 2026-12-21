# Otter provider

Independent sample package, created in a separate checkout with `cma-provider init otter otter`. It ranks Unicode-normalized SQLite text by exact phrase then token overlap and uses stable record IDs. This directory is a copy for reproduction. The SDK has no imports of Otter.

Install the SDK from the repository root, then run `python -m pip install ./examples/otter` in that environment. Use `cma-provider list` and `cma-provider check otter --disposable` to verify plugin discovery and conformance. The default store lives in memory. To persist it, supply a path when configuring the provider.
