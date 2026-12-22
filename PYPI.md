# MemoFerry

**A Git-style Agent Context Runtime for multiple memory engines.** Keep project context across agents and sessions. Branch a local workspace, review differences, merge decisions and restore earlier checkpoints.

Share selected project facts between Claude Code and Codex. Use local SQLite or connect providers such as Mem0, Hindsight and EverMemOS. Studio manages local branches and three-way merges. Each provider controls which records it can export.

[Website](https://memoferry.charlesli2002.chatgpt.site/) · [Python API](https://github.com/haichangcharles/MemoFerry/blob/main/docs/sdk.md) · [中文指南](https://github.com/haichangcharles/MemoFerry/blob/main/README.zh-CN.md)

## Install

Use a clean Python 3.10+ virtual environment with SQLite. Local storage needs no model, server or API key.

```sh
python -m pip install memoferry
memoferry --version
```

## Resume a project in a new session

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from memoferry import Memory

scope = dict(user_id="alice", thread_id="poster", key="color")
with TemporaryDirectory() as workspace:
    db = str(Path(workspace) / "poster.sqlite3")
    with Memory(db) as designer:
        designer.add("Use red for the poster.", **scope)
        designer.add("Use black for the poster.", **scope)

    with Memory(db) as reviewer:
        current = reviewer.search("Poster color?", version="current", **scope)["context"]
        original = reviewer.search("Poster color?", version="original", **scope)["context"]
    assert "black" in current and "red" not in current
    assert "red" in original and "black" not in original
print(current)
```

Use a permanent database path in place of the temporary directory to keep history across runs. Assign distinct thread IDs to independent drafts.

The SDK also exposes `Client`, `AsyncMemory` and `MemoryRouter`. See the [provider guide](https://github.com/haichangcharles/MemoFerry/blob/main/docs/provider-guide.md) and [Studio walkthrough](https://github.com/haichangcharles/MemoFerry/blob/main/docs/studio-en.md) for additional setup.

Use a separate virtual environment from other distributions providing the `cma` module. Read the [upgrade guide](https://github.com/haichangcharles/MemoFerry/blob/main/docs/upgrade.md) before opening an existing database.

With [Personal Memory Benchmark](https://github.com/haichangcharles/MemoFerry/blob/main/docs/pmb.md) installed, run `memoferry benchmark -i conversations.json -d runs/personal` to compare local retrieval strategies.

## License

[Apache License 2.0](https://github.com/haichangcharles/MemoFerry/blob/main/LICENSE) · © 2026 Haichang Li. [Component credits](https://github.com/haichangcharles/MemoFerry/blob/main/docs/sdk.md#components-and-attribution).


## Local Studio

After installation, run `memoferry studio` from your project. Create a keyed fact, connect Claude Code, then use the peer shortcut to connect Codex to the same keys. Approve each configuration and separately enable automatic handoff. The coding clients must already be installed and trusted. Git branch and engine transfers are reviewed explicitly. No model credentials are needed for local Studio itself.

Existing workspaces can be opened with `memoferry studio --root ~/.opencma`. See the [verified workflow](https://github.com/haichangcharles/MemoFerry/blob/main/docs/verification-0.33.md).
