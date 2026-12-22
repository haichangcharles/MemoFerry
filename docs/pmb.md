# Personal Memory Benchmark with MemoFerry

[PMB](https://github.com/haichangcharles/Personal-Memory-Benchmark) turns conversations into frozen cases with reference answers and evidence IDs. MemoFerry supplies a local retriever. Use a new virtual environment and Python 3.10+.

## Install both tools

```bash
python -m pip install git+https://github.com/haichangcharles/MemoFerry.git git+https://github.com/haichangcharles/Personal-Memory-Benchmark.git
```

## Evaluate an export

```bash
memoferry benchmark -i conversations.json -d runs/personal --budget 1024
```

The default is a local rules run comparing `recent`, `keyword` and `memoferry`. Explicit `--engine` flags replace these defaults. Use a new output directory for each dataset. Open `runs/personal/runs/default/report.md`. Detailed candidates, selections, adapter version and timings are in `runs.jsonl` next to the report. Keep these files private.

[Input formats and review](https://github.com/haichangcharles/Personal-Memory-Benchmark/blob/main/docs/evaluation.md) cover ChatGPT and Claude JSON exports and scoped JSONL. The offline generator recognizes a limited set of patterns. Review generated questions before drawing conclusions. Model mode sends content to the chosen endpoint. Use only authorized conversations.

## Reuse frozen cases

```bash
pmb evaluate -d runs/personal --run-id smaller --budget 512 \
  --engine empty --engine recent --engine keyword --engine memoferry
pmb compare -d runs/personal --run-id smaller
```

The native plugin requires MemoFerry 0.31+ and PMB 0.3+. With PMB 0.2 use `pmb evaluate -d runs/personal --run-id adapter --adapter memoferry-pmb`. Install both commands in the same environment. The subprocess route is named `adapter`.

## What the benchmark sees

- PMB filters by scope and cutoff. The retriever receives the question, allowed messages, scope and budget. Only install trusted plugins. In-process code is not sandboxed.
- Each question starts with a fresh SQLite database in memory. MemoFerry writes the ordered messages with their roles and invokes `Memory.search`. Mapping a memory ID together with its revision back to the source ID distinguishes a corrected fact from its original.
- The retriever returns at most 128 ranked message IDs. PMB charges for whole messages using the chosen byte or token counter, then reads them in chronological order. The reader never receives MemoFerry's compiled text. Scores here measure evidence selection. Timings include rebuilding the prefix. Ordering uses message sequence, and the adapter does not backdate SQLite writes to the original timestamps.
- This route uses local MemoFerry memory. It does not write to a live provider or reuse the user's existing workspace.

## Offline smoke test

From a PMB checkout, run `memoferry benchmark -i examples/demo.jsonl -d runs/smoke --budget 145`. Then replay with `pmb evaluate -d runs/smoke --run-id wide --budget 1024 --engine recent --engine keyword --engine memoferry`.

| History budget | Recent | Keyword | MemoFerry |
| --- | ---: | ---: | ---: |
| 145 bytes | 5/6 | 4/6 | 5/6 |
| 1,024 bytes | 6/6 | 6/6 | 6/6 |

The six offline questions share rules with the reader. At 145 bytes, MemoFerry retrieved the original decision `a1` but ranked a later question `a4` ahead of it. Only `a4` fit after selection. At 1,024 bytes the original decision reached the reader. These results check the integration on the [fixture](https://github.com/haichangcharles/Personal-Memory-Benchmark/blob/8d4ad376c10f3a4c61a1246f0194f30dafb92838/examples/demo.jsonl). They do not establish performance on real conversations.
