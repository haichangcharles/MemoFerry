# OpenCMAmemory

Context Map Agent turns a question, permitted conversation history and a ranked list of message IDs into a bounded excerpt for an answer model. The Python package runs locally. It keeps the transcript intact when a user changes a decision.

## Engineering preview 0.17.33

[Wheel](packages/0.17.33/context_map_agent-0.17.33-py3-none-any.whl) · [Source distribution](packages/0.17.33/context_map_agent-0.17.33.tar.gz) · [SHA-256](packages/0.17.33/SHA256SUMS) · [Previous R10 package](packages/0.15.10/)

Install with Python 3.10+ from this checkout. The examples need no API key.

```sh
python -m pip install .
python examples/versions.py
python examples/demo.py
python -m unittest discover -s tests
```

## Follow a revision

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

## Inputs and boundaries

- Supply an ordered mapping of allowed turns. Each ID must match its key. Positions must be unique within a session. Use English timestamps like `2024/03/01 (Fri) 10:00` or `10:00 am on 1 March, 2024`. Optional `question_date` uses the same formats.
- The nonempty seed is a ranked list of distinct IDs, strongest first. The ranker can recover other messages from the supplied history. Restrict history **before** calling CMA for thread or access isolation.
- This example measures UTF-8 bytes. In production, supply the reader tokenizer without special tokens. The budget covers the excerpt only, from 1 to 448 tokens. Optionally pass `truncate(text, limit)` to produce an exact literal prefix. The fallback searches character boundaries and rechecks the count. Set `packing_budget` separately to hold candidate selection fixed while varying the final reader window.
- The shipped 72-tree scorer was fitted on evidence coordinates from 520 LoCoMo and LongMemEval-S training questions. Inference uses the bundled numeric parameters and PyStemmer. No fitting or model download is needed. This package does not provide an upstream retriever, persistent database, or answer model.
- English heuristics can confuse similar topics and same-day events. The replay checks implementation consistency. Performance on a new domain needs separate validation.

## Policies

| Entry | Behavior |
|---|---|
| `project(...)` | Existing R10 interface with its original return type and budget rules |
| `project_memory(..., policy="r26")` | Default. Rerank, pack spans, resolve dates, restore chronology and project compatible revisions |
| `r29` / `r30` | Group messages by session, then optionally remove low-support turns |
| `r31` / `r32` | Route between relationship evidence and episodes, with an optional source-binding step |
| `r33` | Select among four reader-visible alternatives before a single answer call |

R33 is opt-in. It estimates which original messages survive the actual reader budget. A linked view stays protected. A different view must clear a 0.035 coverage margin for ordinary recall. The selector has no access to generated answers.

See [public API](src/cma/memory.py), [revision policy](src/cma/_versions.py), [view selection](src/cma/_sessions.py) and [tests](tests/test_memory.py).
