# OpenCMAmemory

OpenCMAmemory is the standalone Python distribution of Context Map Agent (CMA). It selects conversation evidence and assembles it into context for an answer model. The current release preview is **0.15.10 (R10)**.

## Downloads

[Wheel](packages/0.15.10/context_map_agent-0.15.10-py3-none-any.whl) · [Source distribution](packages/0.15.10/context_map_agent-0.15.10.tar.gz) · [SHA-256 checksums](packages/0.15.10/SHA256SUMS)

## Install and try

Requires Python 3.10 or newer. [Download the source ZIP](https://github.com/haichangcharles/OpenCMAmemory/archive/refs/heads/main.zip), extract it, then from its root:

```sh
python -m pip install .
python examples/demo.py
python -m unittest discover -s tests
```

Import `Turn` and `project` from `cma`. Pass a question, the allowed conversation turns, and the ranked seed IDs. The result includes the assembled context, selected route, and source information. For a closed candidate pool, restrict both the history and the seed; with broader history, the library can recover adjacent replies outside the seed. The demo uses synthetic data and requires no model key.

This preview provides the context-selection layer, not a hosted memory service or a drop-in replacement for Mem0. It does not include a model, an embedding index, a persistent memory store, or experiment data. Date and language heuristics are primarily English-language.
