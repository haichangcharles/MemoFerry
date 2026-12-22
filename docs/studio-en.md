# MemoFerry Studio

[Quickstart](../README.md) · [中文](studio.md) · [SDK](sdk.md)

## Open Studio

From the project to share, run:

```bash
pip install memoferry
memoferry studio
```

The packaged launcher detects the Git root, opens a loopback browser session and creates private project-specific data under `~/.opencma/projects/`. To open legacy shared data, explicitly add `--root ~/.opencma`. The repository launcher and macOS **Start.command** remain available. Activate **Otter** to try local memory, write a note, search it, then switch **CMA 混合** on. Compare the two views of one store without copying data. Choose **批量接入** to connect several sources together.

- Choose **Mem0 OSS → 安装并启用** on macOS or Linux. A separate worker runs the official SDK with local Qdrant, lexical embeddings and raw writes. Package installation requires network access or cached wheels. Disconnect stops the worker. Removing the runtime keeps the database.
- Save a named checkpoint, edit keyed facts, inspect a three-way difference, choose a side for each conflict and open the result in an independent workspace. Compare two routes with the same query in **引擎对比**.
- Select a project, grant read-only subscriptions to individual CMA keys, and reload the client. The optional MCP tool follows approved Git branches. Only use trusted projects and local clients. Do not commit machine-specific configuration.
- Check for repeated submissions with Memory Doctor. Inspect a project using the desktop folder picker or start with `memoferry studio --project /path/to/project`. Approve or undo a duplicate hook repair while Studio is running.
- Preview two sources, select a single value for each disputed key and switch to a verified local copy. Switch back or reopen the copy at any time while its storage and provider remain available. For CMA and Otter, review additions separately before combining them with the original in another copy.
- Delegate selected local notes through a ten-minute, single-use handoff. The recipient needs the ticket and label. Keep the Studio operator token private.
- Import and export a [single OpenMem PMM v1 bank](verification-0.26.md) from CMA's migration panel. Review scope, conflicts, excluded items and lost metadata before moving current text.
- Filter by local trial, existing service, local sources or connected engines. On Linux with working namespaces and bubblewrap, try the reviewed agmem preset. Give an agent an [isolated proposal workspace](bridges.md) for another Python source package. Run `cma-provider doctor --project .` to inspect project-level memory integrations without modifying them.
- For Hindsight and EverMemOS, select **在本机部署** on a trusted single-user machine with Python 3.12, Git and a local OpenAI-compatible model. Studio provisions pinned upstream source, starts each server on loopback and stops it on disconnect. You can also connect to existing services.
- Use **历史迁移与恢复点** to keep a full scoped archive while changing the active search engine. Recover all archived versions in a fresh CMA store. Other indexes expose a reviewed subset or reprocess the original inputs. The archive, service logs and input journal are sensitive.
- Opt into **启用自动接续** for Claude Code and Codex project subscriptions. Review hooks in each host and share only selected facts. The latest reply excerpt can contain other private information.
- MemCog supports a pinned checkout from the UI with Git and Python 3.12+ on macOS or Linux. Model-backed writes require a local inference endpoint.
- A third-party package can supply an installed provider or a reviewed marketplace card. An ordinary JSON POST service can map its request, results and optional write receipt using a form. The gateway checks scope fields on each returned record.
- Rate a search and opt into automatic selection within the active source. Export a current page from another engine, or transfer a complete managed workspace with version history, dependencies, events and cached vectors. [Limits and examples](studio.md).

[Install a provider](provider-guide.md) · [Router API](router.md) · [Provider tests](verification-0.23.md) · [中文说明](zh.md)

## Verification by version

[Studio 0.29 local deployment, history and automatic handoff](verification-0.29.md) · [Studio 0.28 workflows and limits](verification-0.28.md) · [Studio 0.27 walkthrough and checks](verification-0.27.md) · [PMM file exchange](verification-0.26.md) · [Offline bridges and coding agents](bridges.md) · [0.25 verification](verification-0.25.md) · [Studio guide · 中文](studio.md) · [Browser and provider checks](verification-0.24.md) · [Public catalog](../src/cma/catalog.json)

[Fresh install and agent journey verification](verification-0.33.md).
