<img align="right" src="website/ferry.svg" alt="MemoFerry" width="32%">

# MemoFerry

**A Git-style Agent Context Runtime for multiple memory engines.** Carry project context across agents and sessions. Branch a workspace, inspect what changed, merge selected decisions, or restore a checkpoint.

[Website](https://memoferry.charlesli2002.chatgpt.site/) · [简体中文](README.zh-CN.md) · [Python SDK](docs/sdk.md) · [Studio](docs/studio-en.md) · [Provider guide](docs/provider-guide.md) · [Changelog](CHANGELOG.md)

- **Across agents and sessions** · Share selected project facts with Claude Code and Codex. Resume work in a new session with the approved context.
- **Version control** · Use [Studio](docs/studio-en.md) to compare branches and review conflicts before a three-way merge. Branches and merges operate on local workspaces.
- **Multiple engines** · Connect Mem0, Hindsight, EverMemOS or a [provider plugin](docs/provider-guide.md). Choose native retrieval or add CMA. Switching engines leaves the original data in place.

## Quickstart

Use Python 3.10+ with SQLite. The local example runs without a model, API key or database server. The shell examples use macOS or Linux.

Install the GitHub wheel in a fresh virtual environment. The short command `pip install memoferry` will be available after the first PyPI upload.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install https://raw.githubusercontent.com/haichangcharles/MemoFerry/main/packages/0.32.0/memoferry-0.32.0-py3-none-any.whl
memoferry --version
```

To run Studio and the provider examples from source, use a separate checkout.

```bash
git clone https://github.com/haichangcharles/MemoFerry.git MemoFerry
cd MemoFerry
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
python examples/quickstart.py
```

### Read the right revision

A designer changes a poster from red to black. Store both decisions under the same key in the same thread. The agent can follow the latest decision and still answer a question about the original brief.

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
```

Replace `":memory:"` with a path such as `"project.sqlite3"` to keep the history across restarts. Use separate thread IDs for independent drafts.

### Try a second engine

Install the [Otter example provider](examples/otter) in the same environment with `python -m pip install ./examples/otter`. It runs locally. Compare its native results with a context compiled from the same provider.

```python
from memoferry import Client

with Client(engine="otter", user_id="alice") as m:
    m.add("The Atlas poster is black.")
    print(m.search("Atlas")["results"])
    print(m.search("Atlas", engine="otter/cma")["context"])
```

A route change leaves the source store in place. The `/cma` suffix applies CMA to a retrieved page. To keep an independent copy, [review the export and restore options](docs/verification-0.29.md). A provider can only export the records and metadata its API exposes.

## Evaluate your chat history

Install [Personal Memory Benchmark](https://github.com/haichangcharles/Personal-Memory-Benchmark) in the same environment to compare MemoFerry, Recent and Keyword on one frozen dataset. The default run stays local. [Results and limitations](docs/pmb.md)

```bash
python -m pip install git+https://github.com/haichangcharles/Personal-Memory-Benchmark.git
memoferry benchmark -i conversations.json -d runs/personal --budget 1024
```

## Use Studio

[Download and unzip the repository](https://github.com/haichangcharles/MemoFerry/archive/refs/heads/main.zip) or use the checkout above. Run `python3 start_studio.py` at the project root. On macOS you can also open **Start.command**. The first launch installs dependencies in a separate environment.

Select **Otter**, save a note and search for it. Turn on **CMA 混合** and repeat the query. Use **引擎对比** for side-by-side results or **历史迁移与恢复点** to inspect what a transfer will retain.

| Task | Guide |
| --- | --- |
| Run Mem0 locally or connect a LangGraph store | [Mem0 setup](docs/verification-0.28.md) · [Client adapters](docs/engines.md) |
| Connect Hindsight, EverMemOS or MemCog | [Provider requirements](docs/providers-native.md) · [Local deployment](docs/verification-0.29.md) |
| Add a provider or map a JSON endpoint | [Provider guide](docs/provider-guide.md) · [Studio](docs/studio.md) |
| Share selected facts with coding agents | [Agent setup and isolation](docs/bridges.md) · [Handoff](docs/verification-0.29.md) |
| Extend retrieval or writes | [Reader API](docs/reader-api.md) · [Writer API](docs/writer-api.md) |
| Run an HTTP gateway, MCP server or container | [Routing](docs/router.md) · [Service](docs/service.md) · [Deployment](docs/deployment.md) |

Use Python 3.12, Git and a running local model for managed Hindsight or EverMemOS. Install trusted plugins only. Keep local tokens, archives and service logs private. [Back up before upgrading](docs/upgrade.md).

## Development

Run `python -m unittest discover -s tests` in the installed environment. Some integrations require extras. See the [compatibility workflow](.github/workflows/compatibility.yml) for the full matrix. When [reporting an issue](https://github.com/haichangcharles/MemoFerry/issues), include the Python version, provider version and a minimal example with private content removed.

**0.32.0** · [Wheel](packages/0.32.0/memoferry-0.32.0-py3-none-any.whl) · [Source archive](packages/0.32.0/memoferry-0.32.0.tar.gz) · [Checksums](packages/0.32.0/SHA256SUMS) · [Website source](website/)

[Apache License 2.0](LICENSE) · © 2026 Haichang Li. Website fonts retain their [SIL Open Font Licenses](website/fonts/). See [component attribution](docs/sdk.md#components-and-attribution) and the [release checklist](docs/release.md).
