# Offline bridges for an existing Python engine

Use a built-in provider first. Use the Studio JSON API form for a compatible POST endpoint. Use this bridge for a local, synchronous, persistent Python source package that has no OpenCMA interface. A maintainer or an agent can supply one adapter without changing the engine or the SDK. Trusted entry points and wheels still run in the host.

## Operator workflow

The offline worker requires Linux, system Python 3, bubblewrap, util-linux and working user and network namespaces. Test on a disposable host first. If unavailable it refuses to run. Studio and existing providers remain independent. On macOS, run this worker on a suitable Linux host and connect through a trusted, authenticated OpenCMA gateway. Native macOS execution of this worker is unsupported.

```bash
cma-provider bridge init acorn
# For an upstream package use e.g. init acorn --vendor /path/to/package
# Optional. Hand the generated AGENTS.md and interface to the author.
# cma-provider bridge edit acorn proposal.py
cma-provider bridge check acorn
# Review the actual draft, upstream sources and SHA printed by check.
cma-provider bridge enable acorn --sha256 REVIEWED_SHA256
cma-provider studio
```

Select acorn in Studio. Both acorn/native and acorn/cma use one store. Switching to CMA only compiles retrieval results. Each call starts a fresh process. The caller supplies scope, the parent mounts a single isolated directory and stamps the results. No user or thread identifiers enter the adapter. The default draft is a local SQLite example. The only required operations are immediate add and search with stable IDs, as described in the generated AGENTS.md. For a custom workspace pass `--root DIR` between `bridge` and the verb and `studio --root DIR` when launching.

## Give a coding tool a narrow job

Leave the SDK, the live data directory and the activation command outside the tool's permissions. Give an external agent only a copy of the instructions, the interfaces it needs and a writable proposal directory. The operator runs **bridge edit** on the Python proposal. The script reads the frozen input under /app and changes /tmp/adapter.py. For example, a proposal can replace that file with a new adapter using pathlib. Only the candidate file returns to the operator's draft. No host path is writable by the editor. The editor cannot enable the bridge. Never run the proposal directly. An agent already granted general shell or filesystem rights can still operate outside this boundary. The framework cannot revoke its pre-existing rights.

Check and enable use disposable stores and three probe records. Enable checks the approved digest and repeats the probes before replacing the active pointer. Source trees accept Python files only. The draft is independent of enabled snapshots. A changed pin requires explicit reconnection after restarting Studio. Old instances refuse operations on a changed or disabled release.

```bash
cma-provider bridge status acorn
cma-provider bridge restore acorn --sha256 PREVIOUS_SHA256
cma-provider bridge disable acorn
cma-provider bridge disable acorn --remove-code
```

Disconnect in Studio to remove a saved route. Disable revokes the local bridge across scopes. Removing snapshots keeps the author draft, the lock file and all scope data. Status lists these resources. No external client configuration is edited. Restore changes the executable snapshot only. Back up the store before a schema change. There is no automatic conversion, migration or replay of failed writes.

## Trust boundary

The worker mounts system binaries and libraries read-only. It has an empty network namespace, private temporary storage, a small environment without inherited API keys, and only its scoped data directory writable on the host. No pip install, shell hook or import runs in the parent. Worker output is bounded, field-checked and tied to the mounted scope. Calls are serialized per bridge. Timeouts may occur after a write and are never automatically retried. The code under review can still modify or delete the entire mounted scope, return incorrect results, or consume resources. Use a separate VM for hostile code. This mode assumes a trusted operator, host OS, tools and operator-owned directories. It does not handle GPU jobs, network services, binary dependencies, asynchronous indexing or arbitrary benchmark scripts.

To exercise the Linux lifecycle tests, run `CMA_REQUIRE_BRIDGE=1 python -m unittest discover -s tests -p test_bridge.py -v` on a supported host.

## First-party preset for agmem

In Studio choose **本地源码与桥接 → agmem → 获取官方源码**. Confirm the fixed source revision. Studio checks out [agmem 473becb](https://github.com/vivek-tiwari-vt/agmem/tree/473becb938a9f800ea632aa3ee8584876fd5e471), copies its memvcs Python package, checks the combined source and adapter digest, tests an isolated repository, then connects. No changes to upstream, host dependencies, Git hooks or existing repositories are required. Optional YAML configuration, vectors, agents, branches and cloud functions are outside this preset.

The adapter uses Repository.init, stage_directory, commit and SearchIndex.index_file/search_index. Each scope has a new repository. The index matches a preview of the first 500 characters plus metadata. Identical content is deduplicated by the upstream index. The adapter uses a stable content ID. A successful search returns the full stored text. Indexing and commit are distinct writes. Do not assume atomic recovery or blindly replay a timed-out write.

Run `python examples/verify_studio.py --agmem --browser /path/to/chromium` with Playwright, Git, Linux isolation support and Studio dependencies to test a fresh install. This fetches the pinned project twice. The browser test selects the preset, writes identical notes, checks native and mixed reads, disconnects and reconnects at 1230 and 360 px.

## Inspect existing client integrations

Run `cma-provider doctor --project /path/to/project` for a local JSON report or `python3 start_studio.py --project /path/to/project` for a startup summary in the operator interface. Without an explicit project, client checks are off. The CLI also inventories the current root's bridge snapshots, drafts and retained scope counts.

The check reads six known project paths. It recognizes .mcp.json, .cursor/mcp.json, .vscode/mcp.json, .claude/settings.json, .claude/settings.local.json and .codex/config.toml. TOML requires Python 3.11+. Links, unreadable configurations and files over 1 MiB are reported as unverified. The check looks for memory-related names, repeated server command or URL configurations and multiple hooks on one event. It ignores server authentication fields. Different accounts can have the same command. A wrapper with an unrelated name may be missed. Repetition across clients is only a review hint. A count of zero does not guarantee a clean environment.

The CLI and scan operation are read-only. Studio also provides a separate operator-confirmed [repair action](verification-0.27.md) for a narrow subset of duplicate hooks.

The summary omits commands, endpoint values, environment values and file contents. It does not enumerate running processes, prove duplicate execution, modify configurations or stop independent services. Re-run after changes. Disconnect routes before uninstalling a bridge. Dropping versions keeps author files and stored notes.
