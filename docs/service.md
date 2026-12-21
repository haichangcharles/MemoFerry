# REST and MCP

Use a trusted host to assign users and threads. The default transports are loopback HTTP and local stdio. Never put bearer tokens in URLs. Store the access file outside the checkout.

```bash
python -m pip install '.[server,mcp]'
export OPENCMA_DB="$HOME/.cma/service.db"
export OPENCMA_ACCESS_FILE="$HOME/.cma/grants.json"
python - <<'PY'
import json, os, secrets
from pathlib import Path
p = Path(os.environ["OPENCMA_ACCESS_FILE"])
p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
with os.fdopen(os.open(p, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600), "w") as f:
    json.dump({secrets.token_urlsafe(32): dict(user_id="alice", threads=["poster","research"], write=True)}, f)
PY
cma-serve
```

Each file key is an access token. Generate a distinct token per grant, read it locally and pass it in the Authorization header using Bearer. Rotate by editing the private file and restarting the server. write defaults to false. Grant holders can inspect history identifiers in their assigned threads, including paused threads. Treat grant holders as trusted for that scope. Use separate credentials for each person or service. The built-in app does not terminate TLS, manage identities or rate-limit requests. Keep it local or deploy behind an authenticated reverse proxy with TLS, body limits and request throttling.

| Endpoint | Request |
|---|---|
| GET /health | Liveness without any user data |
| GET /v1/threads | Authorized thread list and write permission |
| POST /v1/threads/{thread}/memories | JSON with key, text, optional metadata, expected_revision and ttl |
| POST /v1/threads/{thread}/search | JSON with query and optional key, where, version, limit or budget |
| GET /v1/threads/{thread}/map | Scoped revision graph |
| GET /v1/threads/{thread}/events | Latest 100 events |
| POST /v1/threads/{thread}/feedback/{event_id} | JSON with rating from -1, 0, 1 |
| POST /v1/plans/preview | JSON containing plan. Bound to the grant. |
| POST /v1/plans/apply | JSON containing the same plan and its preview token |

The HTTP plan endpoints use the human actor label. The stdio tools use agent. These labels identify the adapter path, not a verified human signature. Configure the host with a Memory instance and create_app(memory, grants) to use trusted, preinstalled providers or policies. HTTP and MCP requests cannot choose arbitrary plugin packages, database locations or user identities.

The server uses record_reads=True. Each successful read stores the policy, selected revision IDs, elapsed milliseconds, budget, excerpt cost and its unit. The default is UTF-8 bytes. The elapsed time excludes writing the receipt and calling a downstream model. Use answer() provider usage to measure model requests separately. No query, excerpt or exception message is persisted in these receipts. IDs, reason codes and timings are still sensitive operational data.

## MCP

Configure the local MCP host to launch cma-mcp from the same environment. Set OPENCMA_USER, OPENCMA_THREADS (comma-separated), and OPENCMA_DB. Read-only tools are list_threads, recall and context_map. OPENCMA_WRITE=1 additionally enables remember, preview_plan and apply_plan. Grant write access only to trusted hosts. No HTTP key is used by the stdio process. Each process is bound to the identity and threads provided at startup.

## Context Map

Open http://127.0.0.1:8765/ in the browser. Enter the assigned token in the page, never in the URL. The page keeps the token in memory, does not use third-party scripts or remote fonts, and loads only the threads authorized by the service. Signing out clears the page. A read-only grant can inspect states and run a query. With write access, create or resume an authorized thread, add keyed facts, revise a fact, or pause a node. Check the exact JSON proposal and confirm to apply. Decisions and feedback appear in the event panel.

The graph shows revision identifiers and links. For privacy it does not display the entire text archive. The search panel shows the bounded reader excerpt. A candidate label is a rank, not a claim that all its text reached a model. To rerun the smoke test with a temporary database, install Playwright and Chromium and run python examples/verify_ui.py. Pass --browser for a local Chromium executable and --python for a separate server interpreter if needed.

## Opt in to a trusted planner

Construct the application in Python with a preconfigured `Memory` and host-owned grants. Use `create_app(memory, grants, enable_planning=True)` or `create_server(memory, access, enable_planning=True)`. The stock CLI leaves planning off. A write grant is required. Engine selection and plugin loading stay with the host.

| REST POST | MCP | Scope and input |
| --- | --- | --- |
| /v1/agent/plan | plan_turn | text and optional thread. Omit thread to allow routing over all granted threads. |
| /v1/agent/reflect/{thread} | reflect | One permitted thread. |
| /v1/agent/apply | apply_plan | plan, token and the exact same optional thread. For reflection always include the thread. |

Preview calls return an unapplied proposal. Skip empty proposals. Review effective operations, then apply with the original scope. A conflict requires a new preview. The existing /v1/plans endpoints retain their human actor, and their tokens cannot apply an agent preview. Restrict write grants to trusted principals. Neither a preview token nor plugin code is an access-control boundary.
