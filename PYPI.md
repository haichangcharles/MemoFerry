# MemoFerry

Route agent memory across engines and keep a local record of revisions. Use SQLite for a single project or connect a provider to compare its native search with CMA.

[Website](https://memoferry.charlesli2002.chatgpt.site/) · [Python API](https://github.com/haichangcharles/MemoFerry/blob/main/docs/sdk.md) · [中文指南](https://github.com/haichangcharles/MemoFerry/blob/main/README.zh-CN.md)

## Install

Use a clean Python 3.10+ virtual environment with SQLite. Local storage needs no model, server or API key.

```sh
python -m pip install memoferry
memoferry --version
```

## Read the current decision or the original brief

```python
from memoferry import Memory

scope = dict(user_id="alice", thread_id="poster", key="color")
with Memory(":memory:") as m:
    m.add("Use red for the poster.", **scope)
    m.add("Use black for the poster.", **scope)

    current = m.search("Poster color?", version="current", **scope)["context"]
    original = m.search("Poster color?", version="original", **scope)["context"]
    assert "black" in current and "red" not in current
    assert "red" in original and "black" not in original
print(current)
```

Use a path such as `"poster.sqlite3"` to keep the history across runs. Assign distinct thread IDs to independent drafts.

The SDK also exposes `Client`, `AsyncMemory` and `MemoryRouter`. See the [provider guide](https://github.com/haichangcharles/MemoFerry/blob/main/docs/provider-guide.md) and [Studio walkthrough](https://github.com/haichangcharles/MemoFerry/blob/main/docs/studio-en.md) for additional setup.

Use a separate virtual environment from other distributions providing the `cma` module. Read the [upgrade guide](https://github.com/haichangcharles/MemoFerry/blob/main/docs/upgrade.md) before opening an existing database.

With [Personal Memory Benchmark](https://github.com/haichangcharles/MemoFerry/blob/main/docs/pmb.md) installed, run `memoferry benchmark -i conversations.json -d runs/personal` to compare local retrieval strategies.
