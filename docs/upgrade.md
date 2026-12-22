# Upgrading a memory policy

A package release, SQLite schema and reader policy have separate versions. Installing a new package does not select a future experiment. Pin the package and the desired policy in your application.

## MemoFerry 0.30

Install `memoferry` in a new virtual environment. Do not install alongside `context-map-agent` or the unrelated `cma` package. They share import paths, so uninstalling one can damage the others. If already mixed, recreate the environment. Back up the database, install compatible providers and verify a copy before switching. Keep the previous environment for rollback.

The `cma` API, plugin entry points, `OPENCMA_*` variables, reader policy and database schema are unchanged from 0.29.2. Update provider dependencies to `memoferry>=0.30,<1` and rebuild independent plugin wheels. Use Otter 0.2.1 with this release.

## Earlier versions

SDK 0.24 adds [Studio and workspace transfer](studio.md). Local reader defaults, SQLite and PostgreSQL versions are unchanged. The operator interface has its own scoped credentials. Keep the prior gateway for fixed multi-tenant grants. A pre-upgrade backup is still needed when reverting managed data to an older storage schema. Studio archives contain historical plaintext. Store them privately.

SDK 0.23 adds the [provider protocol](provider-guide.md), plugin marketplace and optional HTTP console. Existing SQLite schemas and default readers are unchanged. Package upgrades do not migrate third-party stores. Upgrade the gateway before mounting it as a named remote provider.

SDK 0.22 adds the optional [Router API 1](router.md), native providers and richer metadata predicates. Existing SDK histories need no conversion from 0.21. Switching databases or providers requires separate export, authorization and import. Keep using the existing service entry point for the Context Map UI.

SDK 0.21 adds [Engine API 1](engines.md) and keeps the 0.20 storage format. Switch registered engines by name without rewriting ordinary history. Keep a backup for write experiments. Changing the reader cannot undo committed edits or transfer a native store. Re-preview pending plans after an upgrade.

SDK 0.20 adds [Writer API 1](writer-api.md) and [Context Plan 1](context-plan.md). Managed schema 4 requires a pre-upgrade backup for downgrading to 0.18 or 0.19. Read logging is enabled by the supplied service.

## R33 today

```python
from cma import Memory
from tempfile import TemporaryDirectory
from pathlib import Path

with TemporaryDirectory() as tmp:
    db = Path(tmp)/"chat.db"
    with Memory(db, policy="r33") as m:
        m.add("Posters are black.", user_id="a", key="poster")
        before = m.export(user_id="a")
        snapshot = m.backup(Path(tmp)/"before-upgrade.db")
        for candidate in ("r26", "r33"):
            m.set_policy(candidate)
            print(m.search("poster", user_id="a")["context"])
            assert m.export(user_id="a") == before
    with Memory(snapshot, policy="r33") as rollback:
        assert rollback.export(user_id="a") == before
```

`set_policy` changes this handle only. Select the desired policy on every new process. It never rewrites history. Before changing package versions, keep a full backup from the earlier version, test on a copy and quiesce writes at cutover. An older package may reject a newer schema. To roll back the package, reopen the backup with the older version. Reconcile writes made after the backup separately.

## Integrate a future reader

For new code use [Reader API 1](reader-api.md). Install the reader as a separate trusted package, pin its identity, compare it on the same candidates and test rollback with the supplied scripts. SDK 0.19.0 preserves schema 3 and history v1. The example below covers the earlier callable interface.

### Legacy callable interface

A trusted projector receives a question, a mapping of permitted Turn objects and an ordered seed. It must accept the keywords policy, count_tokens and budget. It returns a MemoryView tagged with the registered name. The example delegates to an existing method to demonstrate the contract.

```python
from dataclasses import replace
from cma import Memory, project_memory

def candidate(question, history, seed, *, policy, **options):
    v = project_memory(question, history, seed, policy="r26", **options)
    return replace(v, policy=policy)

with Memory(":memory:", policies={"demo": candidate}) as m:
    m.add("Team lunch on Friday", user_id="a")
    m.set_policy("demo")
    assert m.search("lunch", user_id="a")["policy"] == "demo"
    m.set_policy("r33")
```

There is no R59 implementation in this release. Unknown names fail before changing the active policy. A compatible reader can be registered without a data migration. A new embedding representation may require rebuilding derived indexes. A new source field may need a schema migration or re-ingestion. Projectors are trusted code with access to the supplied text.

## Data compatibility

- Versions before 0.18 exposed a projection API. Continue to use that API with your Turn mapping if your application owns message IDs, original timestamps and session positions. Import original messages through add for a new managed store. It assigns fresh IDs and write times. A previously rendered excerpt cannot restore suppressed text.
- The local schema upgrader handles earlier internal source-only and index layouts transactionally. Unrecognized databases and newer schema versions fail closed. The unit tests use schema fixtures. The separate examples/verify_upgrade.py script tests two installed package versions on a temporary database.
- Keep a database backup for full recovery. Export is scoped to one user and thread. Restore accepts a new empty database so sequence numbers and references survive unchanged. Existing backup files are never overwritten.
