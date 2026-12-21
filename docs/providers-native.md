# Native backends and managed retrieval

Tested source revisions are fixed for reproducibility. The SDK does not vendor server code. Applications must supply trusted, isolated clients and load only reviewed checkouts. The client does not discover endpoints, fetch weights or read API credentials.

| Provider | Source used | Write | Search |
| --- | --- | --- | --- |
| Hindsight | [1.3.3](https://github.com/hindsightai/hindsight/tree/924e61eedfd0086c6031fd62fbd7c25cdfb15da4) | SDK retain in a scoped bank | recall with strict tags and a 1,500-token recall budget |
| EverOS | [1.8.0](https://github.com/EverMind-AI/EverOS/tree/d38fcd236bfe5c548220ccfcb9c4d9e0dc42bf27) | API v2 add and flush | keyword search over episodes |
| MemCog | [official source](https://github.com/WeAgentAI/MemCog/tree/fff97b2d419039f083a0f27802e62e650d3b0fdc) | process_session in a separate process | mem_search_name and mem_read_batch, plus optional answer_question_with_agent |

```python
from cma import Memory, open_engine, external_retriever

# Supply a configured hindsight_client.Hindsight instance
native = open_engine("hindsight", client=client)
s = dict(user_id="alice", thread_id="poster")
receipt = native.add("My Atlas poster is black.", **s)
print(native.search("Atlas", **s))
with Memory(":memory:", retriever=external_retriever(native)) as m:
    m.import_external(native, "Atlas", ttl=3600, **s)
    print(m.search("Atlas", **s)["context"])
```

For EverOS, construct `open_engine("everos", client=httpx.Client(base_url="http://127.0.0.1:8000", timeout=600))` with a trusted server. Use a context manager to close that client. A successful flush receipt sets search_visibility to unverified because the search index can lag. Poll search for visibility without repeating the write. An uncertain flush requires checking the original session.

For MemCog use a clean local clone at the exact revision above. Use Python 3.12+ with the memcog extra on Linux or macOS. The worker uses a POSIX file lock, a separate per-scope directory and a loopback OpenAI-compatible model. Its file guards are defense in depth. Run trusted sources only in an isolated account with no unrelated data. The upstream model provider returns an empty dictionary. The worker binds that single transport in process without editing the checkout. The official storage, prompts, tools and navigation logic execute from the clone. There is a configurable per-call generation cap of 1,200 by default. A failed multi-step write can leave partial pages. Inspect the store before retrying. Use a supported English session for this adapter.

```python
from cma import MemCogClient, open_engine
client = MemCogClient("../MemCog", "./stores", base_url="http://127.0.0.1:8080/v1",
                      model="qwen-local", timeout=1200)
native = open_engine("memcog", client=client)
native.add("I chose black for the Atlas poster.", user_id="alice")
print(native.search("Atlas", user_id="alice"))
print(native.answer("What color is my Atlas poster?", user_id="alice"))
```

## Evidence and storage

The stable namespace is derived from both user and thread with an unambiguous encoding. Authentication remains with the host. Each Hindsight bank carries the same restrictive tag. EverOS checks app, project and owner. MemCog has a separate store root for every pair. Bind identity before invoking the SDK. Supply distinct instance values to both import_external and external_retriever for multiple servers of the same provider.

Import is explicit, scoped and atomic for the returned page. It records derived text as tool evidence. The external retriever intersects live results with locally eligible versions and requires identical source ID and text. It can withhold evidence if the upstream changes, disappears, omits a result, or returns a different ranking window. Use on_conflict="replace" only after checking upstream freshness. A disappearing hit never deletes the local copy automatically. Choose a retention period and propagate deletions in your application. Other local policies can read imported records until local invalidation or deletion. Neither a shared transaction across providers nor full historical replay of a live provider is available.

For a combined pool pass `local=bm25_retriever()` to external_retriever. Local and external lists merge by reciprocal rank, with k=60. The local component sees only local records, so it cannot reinstate a missing external hit. The default compiler is R33 and the SDK context budget applies after upstream retrieval. Native methods have different score scales and cost models. Native retrieval, verified intersection, and fusion are separate experimental conditions.

## Live verification

Run [verify_backends.py](../examples/verify_backends.py) only on disposable stores. Each --write call can incur provider cost. Omit it to verify a previously seeded store. Use a different --user per trial. The default wait for visibility is 180 seconds. The script checks the expected decision, two unauthorized scopes, idempotent re-import, compiled output, deactivation, and persistence at the native source.

```bash
python examples/verify_backends.py hindsight --url http://127.0.0.1:8888 --write
python examples/verify_backends.py everos --url http://127.0.0.1:8000 --write
python examples/verify_backends.py memcog --checkout ../MemCog --storage ./stores --model-url http://127.0.0.1:8080/v1 --model qwen-local --write --agent
```

## Unified gateway verification

Install the client extras in a separate Python 3.12+ environment. Deploy the upstream servers in their own environments. Place MemCog outside the SDK checkout.

```bash
python -m pip install '.[router,server,hindsight,everos,memcog]'
git clone https://github.com/WeAgentAI/MemCog.git ../MemCog
git -C ../MemCog checkout --detach fff97b2d419039f083a0f27802e62e650d3b0fdc
```

Use the actual clone location for --checkout in every command. After seeding all three providers with the same test user and thread, run the following command with those endpoints. It imports only the selected page into temporary SQLite stores and issues six real HTTP searches through [RouterClient](router.md). The gateway checks capabilities, reported route, expected text, read-only enforcement and per-route counts. The MemCog route in this read-only test has no model access.

```bash
python examples/verify_router.py --hindsight http://127.0.0.1:8888 --everos http://127.0.0.1:8000 --checkout ../MemCog --storage ./stores
```

Use the same store path for both scripts. Choose a single --user across providers. A new user needs a fresh seed. The release checks and limitations are in the [verification record](verification-0.22.md).
