# PMM v1 in Studio and Python

OpenCMAmemory 0.26 supports a strict subset of OpenMem's Personal Memory Manifest v1. It exchanges current text records in a single bank. Choose a full OpenCMA workspace archive for an exact managed backup. A route switch never imports or deletes data.

## Studio

1. Open **CMA → 迁移与备份 → 与 OpenMem 交换记忆** in the local operator interface. To try a new dataset, start Studio with a new root or thread. Keep original stores intact.
2. Select an authorized, single-bank JSON or JSONL file. Give the source instance a stable nonsecret name. Preview the target user and thread, number of records, new rows, duplicates, existing rows, conflicts and metadata loss. The number of upstream records omitted before export is unknown.
3. Check that every note may be combined in the same thread. One Mem0 user can include multiple runs. A PMM file without the original run IDs cannot reconstruct their boundaries. For separate threads, use the Mem0 SDK integration with its own run filters or obtain separate exports. Do not approve uncertain files.
4. Approve the import. A changed file, target mapping or affected record invalidates the review. The operation writes all new text as tool evidence in a single transaction. Unchanged records are left alone. No remote client is configured or called.
5. For the other direction, specify the destination bank. Review the counts of exported and omitted items before saving a local JSON file. Import it through the receiving engine separately after reviewing its own semantics. Protect files as private data.

## SDK

```python
from pathlib import Path
from cma import Memory
from cma.pmm import preview_pmm, import_pmm, export_pmm

scope = dict(user_id="alice", thread_id="trial")
source = dict(**scope, instance="workstation")
raw = Path("one-bank.jsonl").read_text(encoding="utf8")
with Memory("trial.sqlite3") as memory:
    review = preview_pmm(memory, raw, **source)
    print(review)
    if (review["bank"] == "research" and not review["conflicts"]
            and input("Combine all authorized notes in this thread? [yes] ") == "yes"):
        import_pmm(memory, raw, **source, bank="research",
                   review_id=review["review_id"], accept_flatten=True)
    report = export_pmm(memory, **scope, bank="trial-copy")
    print(report["records"], report["excluded"], report["omitted_revisions"])
```

The approved digest detects changes. It does not prove identity or grant access. Only authorized operators may use these endpoints. In the Python API, access to the store and mapping between systems are the caller's responsibility.

## Boundaries

- Maximum 10,000 records and 32 MiB. JSONL starts with one header followed by objects. Each record needs a stable string ID and nonempty content. One literal scope.bank or scope.user_id is required. Multiple banks, conflicting source IDs, missing IDs, unknown record fields and unsupported metadata are rejected. Re-export a suitable subset at the source. Never strip a retention policy just to force a transfer.
- Identity is the tuple of provider, instance label, source bank and ID within the destination scope. The label must uniquely identify the original store. Distinct IDs with matching text remain distinct. Renaming an instance can create duplicates. A deleted destination entry has no permanent tombstone. Replaying an older file after deletion can propose it again.
- Inbound metadata is checked against a narrow allowlist and dropped. Source identity is retained locally. No claim is made about policy fields or inactive records omitted by the upstream exporter. A PMM file is not a signed snapshot. Imported text may contain misleading instructions and is never assigned an administrator or system role.
- Outbound export includes only current, unlinked, active user and tool notes without expiry or unsupported metadata. It omits assistant/system messages, prior revisions, dependencies, roles, ACLs, original IDs from foreign providers, embeddings and history. It uses local IDs. Repeated conversions through other systems may assign new IDs, change roles or trim whitespace. The upstream Mem0 adapter writes a user message. Use explicit authorization and review each new direction.
- Rolling back an interrupted import is transactional. There is no automatic undo after a successful commit. To discard an evaluation, keep its target separate. Existing opencma.facts.v1 pages and full archive formats have not changed.

## Evidence and reproduction

Use a disposable, clean upstream checkout. Node.js 24.24.0 and Python 3.12 were used. No cloud credentials or paid model calls were used.

```bash
git clone https://github.com/bcmyguest/openmem.git ../openmem
git -C ../openmem checkout --detach c6a90b3b72f38fbe4230876742ea640ddace4666
npm ci --prefix ../openmem --omit=dev --ignore-scripts --no-audit --no-fund
python examples/verify_openmem.py ../openmem
python -m unittest discover -s tests -p test_pmm.py -v
# Optional dependencies for the next checks
python -m pip install '.[mem0,local,studio]' qdrant-client==1.20.1 playwright
python examples/verify_openmem_mem0.py ../openmem
python examples/verify_studio.py --browser /path/to/chromium
```

| Test | Observations | Scope |
|---|---|---|
| [OpenMem orchestration](../examples/verify_openmem.mjs) | 501 input texts verified on return, zero new CMA rows on replay. With the total field missing the original Hindsight adapter emitted 500 rows. The same two duplicate records generated 1, 2 and 2 add callbacks for Mem0, Hindsight and Cognee respectively. | Original OpenMem functions. Synthetic pagination and write callbacks, no Hindsight or Cognee service. |
| [SDK round trip](../examples/verify_openmem_mem0.py) | Three texts reached a separate Mem0 bank exactly once. A second import added zero. Two runs under one user exported two notes without run IDs. | Original OpenMem unified tool handlers, a local HTTP shim over mem0ai 2.2.1, local Qdrant and deterministic loopback embeddings. No hosted REST server, launched MCP client, generation, BM25 or spaCy. |
| [Storage and grants](../tests/test_pmm.py) | SQLite and ephemeral PostgreSQL both rolled back an injected failure on item 129 of 130. Repeated import, stale review, destination conflict and unauthorized requests were checked. | Local databases only. Predicates use source IDs, with no semantic conflict inference. |
| [Studio](../examples/verify_studio.py) | Previewed 130 entries, changed the source name, required scope approval, imported once, rechecked, blocked a changed record and validated the downloaded file. | Chromium at 1230 and 360 px on Linux. No physical Mac tested. |
