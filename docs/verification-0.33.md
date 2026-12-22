# Fresh-install user journey

## Reproduction

```sh
pip install memoferry
cd /path/to/project
memoferry studio
```

At first launch, save a keyed project fact. Connect Claude Code with a reviewed grant. Use the peer shortcut to grant the same keys to Codex, and separately approve each automatic handoff. Reload the trusted project in each client. Under Versions, create a workspace fork, compare it with the original and select a value for every disputed key before merging. Under Engines, change the active route or preview a transfer; existing grants stay pinned to their original source.

A real user must install Claude Code and Codex and supply their own model access. MemoFerry itself needs no API key for a local workspace. Automatic hooks are opt-in, share only permitted current facts and up to the final 2048 characters of the eligible recent reply, and are scoped to the project, Git reference, source, and selected key set. This is not automatic capture of every turn or complete vendor session restoration. Do not commit generated machine-specific client grants.

## Why 0.33

The initial clean public PyPI 0.32.0 install could run the SDK, but the Studio command was missing and its dependencies were optional. The revised install includes Studio, MCP and TOML support. The launcher finds the Git root, creates the project-specific state outside the repository, and selects an available local port. Legacy launchers retain their prior defaults, and explicit `--root ~/.opencma` opens the previous shared data. No automatic relocation of existing data occurs.

The new onboarding controls reduce navigation and repeat-selection work. Grant previews and separate consent for automatic hooks remain intentional.

## Acceptance coverage

- `examples/verify_install.py` checks the installed entry point, nested Git root discovery and stable project storage.
- `examples/verify_subscriptions.py` checks the first-run path and peer grant in two browser viewports, two real MCP stdio sessions, generated SessionStart/Stop hooks, an unshared private fact, current-version replacement, cursors, route switching and revocation.
- `examples/verify_branches.py` verifies divergent revisions, a reviewed three-way conflict and restoration in two browser viewports.
- `examples/verify_vault.py` checks history recovery and a separate read-only Otter active-only index.
- `examples/verify_managed_mem0.py` exercises managed installation of the official Mem0 SDK, local Qdrant, native/hybrid reads, transfer, rollback and reinstallation.
- `examples/verify_agent_clients.py` runs official CLI clients against a loopback, deterministic model-protocol fixture, using disposable home directories and no credentials. It checks that the actual model requests contain authorized context, exclude a private fact, and carry the preceding client's reply. This validates integration, not model answer quality.

Observed during development: actual Claude Code 2.1.355 passed two fresh CLI sessions against the local fixture. The local Codex CLI registered the MCP server successfully, but model execution was blocked by the execution environment's network-namespace/bwrap restrictions. The compatibility workflow includes a separate official client job on the hosted runner; consult its actual result before claiming end-to-end Codex continuity. Hook and MCP protocol tests do not by themselves establish that a real agent invoked them.

Cross-vendor transfers preserve only the data exposed by each provider. Complete remote vendor-private history and automatic grants following a newly selected provider are outside this verified journey.
