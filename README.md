<img align="right" src="website/ferry.svg" alt="MemoFerry" width="32%">

# MemoFerry

**A Git-style Agent Context Runtime for multiple memory engines.** Carry project context across agents and sessions. Branch a workspace, inspect what changed, merge selected decisions, or restore a checkpoint.

[Website](https://memoferry.charlesli2002.chatgpt.site/) · [简体中文](README.zh-CN.md) · [Python SDK](docs/sdk.md) · [Studio](docs/studio-en.md) · [Provider guide](docs/provider-guide.md) · [Changelog](CHANGELOG.md)

- **Across agents and sessions** · Share selected project facts with Claude Code and Codex. Resume work in a new session with the approved context.
- **Version control** · Use [Studio](docs/studio-en.md) to compare branches and review conflicts before a three-way merge. Branches and merges operate on local workspaces.
- **Multiple engines** · Connect Mem0, Hindsight, EverMemOS or a [provider plugin](docs/provider-guide.md). Choose native retrieval or add CMA. Switching engines leaves the original data in place.

## Quickstart

Use Python 3.10+ with SQLite. The local example runs without a model, API key or database server. The shell examples use macOS or Linux.

Install [MemoFerry from PyPI](https://pypi.org/project/memoferry/) in a fresh virtual environment.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install memoferry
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

Install MemoFerry and launch Studio from the project you want to share.

```bash
pip install memoferry
cd /path/to/your/project
memoferry studio
```

Save a keyed fact, select **连接 Agent**, then approve the Claude Code or Codex configuration. Use the peer shortcut to share the same selected keys with the other client. Approve automatic handoff separately in Studio and trust each client's hooks. Start a new session in the same project. Only authorized current facts and the latest eligible reply are shared. Existing subscriptions stay pinned to their original source when you change the Studio route.

The launcher detects the Git root and isolates data per project. To open an older shared workspace, add `--root ~/.opencma`. [User journey and verification](docs/verification-0.33.md).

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

[PyPI releases and hashes](https://pypi.org/project/memoferry/#files) · [GitHub builds](packages/) · [Website source](website/)

[Apache License 2.0](LICENSE) · © 2026 Haichang Li. Website fonts retain their [SIL Open Font Licenses](website/fonts/). See [component attribution](docs/sdk.md#components-and-attribution) and the [release checklist](docs/release.md).
