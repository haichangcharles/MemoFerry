# Bridge and project checks for 0.25

These are framework integration tests. They measure interoperability and failure handling. They do not measure comparative retrieval quality. The research engine, R33 reader default and database formats are unchanged.

## Choosing a path

| Existing system | First integration | Work for the user | Limits |
|---|---|---|---|
| Local trial | CMA or Otter in Studio | Select a card | CMA has its own store. Otter supports both views. |
| Hindsight and EverOS | Reviewed client or service preset | Start the existing service, enter the endpoint and credentials | [Previous live checks](verification-0.24.md) covered specific versions. Asynchronous acceptance can precede search visibility. |
| MemCog | Pinned source adapter | Select source and provide local inference for writes | Uses its own worker and integration code. It does not inherit the new sandbox. |
| Mem0 and LangGraph | Python integration | Supply a compatible SDK client | [SDK evidence](verification-0.22.md). No automatic service installation. |
| Compatible HTTP service | Studio JSON form | Map POST fields and verify response scope | Read-only by default. Writes require a same-origin path and an identifiable receipt. |
| agmem | Reviewed source preset | Confirm a fixed GitHub revision on a supported Linux host | Creates independent repositories. No existing client is taken over. |
| Another local Python library | Standalone offline adapter | Maintainer or coding tool supplies one handle function | Synchronous add and search only, pure Python dependencies and the system standard library. |
| Arbitrary MCP server, paper script or unsupported protocol | Assess the contract before enabling | An integration may still need to be written | No automatic tool authorization. The existing server exposes OpenCMA to clients. It cannot import every memory server. |

## Evidence

The Linux test host used Python 3.12 for the SDK, Python 3.13 for isolated workers and headless Chromium. A separate browser run was performed at each of 1230 and 360 px. No provider credentials or model calls were required for the new agmem tests.

| Scenario | Observed | Limit |
|---|---|---|
| D1 first use | Fresh Studio downloaded the pinned agmem source, ran probes, connected, wrote twice, retrieved one matching note in both views and reconnected. Setup filters and JSON POST mappings were exercised. | The first automation attempt tried to type into the collapsed editor after a write. The test now explicitly reopens it. A shared browser callback argument regression was also fixed and the JSON flow rerun. |
| D3 upstream without an OpenCMA interface | A separate folio workspace ran unchanged [agmem 473becb](https://github.com/vivek-tiwari-vt/agmem/tree/473becb938a9f800ea632aa3ee8584876fd5e471) Repository and SearchIndex. Native and mixed reads succeeded after a write. Reopen preserved the selected view. Other scopes saw no record. Both Python source trees matched their pre-test hashes. | The reproduction submits a reviewed editor script, simulating the handoff. No separate autonomous agent with elevated permissions was run. |
| D3 scope and isolation | Editor writes to the read-only adapter, system directory and a hidden host sentinel were rejected. A sentinel environment key was absent. Two generated dependencies sharing a module name with incompatible version assertions ran side by side. | Only controlled proposals and workers use this boundary. A trusted wheel, an unrestricted external agent or a process launched directly by the operator remains outside it. |
| D4 switch and rollback | Old handles rejected writes after pin changes. Failed checks preserved the previous route. Explicit restore revalidated a retained snapshot. Switching to CMA did not copy records into its local store. | Code rollback does not restore a data schema or migrate between providers. |
| D5 overlap and cleanup | Synthetic project with two copies of one server and one duplicate hook reported one extra entry each. Private fixture values were absent from reports and project bytes were unchanged. Removing executable snapshots left three scope directories and the search index intact. | Client config checks are advisory. No live event tracing, automatic hook removal or proof of process and port cleanup. |
| D2, D6, D7 | No new live cross-client handoff, branch merge or benchmark evidence in this round. | No claims about these tasks. |

## Repeat

Run from an installed checkout on a Linux host that supports the [isolation requirements](bridges.md). The optional browser exercise needs the Studio dependencies and Playwright. Run with a disposable root. The first two commands fetch a fixed upstream commit.

```bash
git clone https://github.com/vivek-tiwari-vt/agmem.git ../agmem-check
git -C ../agmem-check checkout --detach 473becb938a9f800ea632aa3ee8584876fd5e471
python examples/verify_bridge.py ../agmem-check
CMA_REQUIRE_BRIDGE=1 python -m unittest discover -s tests -v
python examples/verify_studio.py --agmem --browser /path/to/chromium
python examples/verify_json_form.py --browser /path/to/chromium
```

[Worker lifecycle tests](../tests/test_bridge.py) · [Project checks](../tests/test_doctor.py) · [Offline operator guide](bridges.md)
