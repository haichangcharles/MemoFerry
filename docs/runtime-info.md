# Checking a framework installation

Run this in the same Python environment as the application.

```bash
python -m cma.info
python -m cma.info --require-builtin r33
```

The second command returns 0 when that built-in policy is available and
1 when it is absent. Both print JSON without opening SQLite, running a model
or reading any conversation. A custom reader belongs to its own handle and
does not satisfy a built-in requirement.

- `distribution_version` identifies matching distribution metadata. It can
  be null for an unpacked source tree or unrecognized installation layout.
- `sdk_files_sha256` covers the names, sizes and bytes of top-level package
  Python files and ranker.json on disk. Compare fresh interpreter runs.
  The digest excludes dependencies, plugins, the model, and user data.
- `reader_api` is the contract expected by trusted reader entry points. The plugin distribution version and revision must be pinned separately.
- `writer_api` and `context_plan_api` identify independent proposal contracts.
- `sqlite_target_schema` describes ordinary records. `managed_schema` identifies the schema used by the optional lifecycle and index features. Inspect backups
  separately before a migration.
- `memory_default` and `project_memory_default` describe two entry points.
  `builtin_policies` lists available readers. A higher number does not
  establish quality or benchmark completion.

For a running application, pass its existing handle.

```python
from cma.info import runtime_info

print(runtime_info(memory)["handle_policy"])
```

The CLI has no handle, so this field is null. In Python a registered plugin
is reported as `custom` to avoid exposing arbitrary registration names.
Keep the tested source commit, experiment ID and release approval in your
own deployment record. Matching SDK fingerprints do not establish that two
processes share a machine, database or experimental configuration.
