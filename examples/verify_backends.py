"""Live, opt-in acceptance test. Use an isolated checkout and disposable stores."""

import argparse
import json
import time
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

from cma import EngineSpec, MemCogClient, Memory, external_retriever, open_engine
from cma.backends import PINS


def backend(args, stack):
    if args.provider == "memcog":
        if not args.checkout or not args.storage:
            raise ValueError("Provide MemCog checkout and storage directories")
        native = MemCogClient(
            args.checkout,
            args.storage,
            base_url=args.model_url,
            model=args.model,
            timeout=1200,
        )
    elif args.provider == "everos":
        import httpx

        native = stack.enter_context(
            httpx.Client(base_url=args.url, trust_env=False, timeout=600)
        )
    else:
        from hindsight_client import Hindsight

        native = Hindsight(base_url=args.url, timeout=600)
        stack.callback(native.close)
    return open_engine(args.provider, client=native)


def verify(n, scope, *, write=False, agent=False, wait=0):
    query = "Atlas"
    msg = "I decided the final color of my Atlas poster is black. Please keep it black for the exhibition."
    report = dict(provider=n.name, source_pin=PINS[n.name], write=write)
    if write:
        data = (
            msg
            if n.name != "memcog"
            else [
                dict(role="user", content=msg),
                dict(
                    role="assistant", content="I will use black for the Atlas poster."
                ),
                dict(role="user", content="Yes, the black poster is final."),
            ]
        )
        receipt = n.add(data, **scope)
        assert receipt["results"]
        report["write_usage"] = receipt.get("usage")
        print(n.name, "native write returned", flush=True)
    start = time.monotonic()
    until = start + wait
    while True:
        rows = n.search(query, **scope)["results"]
        if rows or time.monotonic() >= until:
            break
        time.sleep(3)
    report["visibility_check_s"] = round(time.monotonic() - start, 2)
    assert any("black" in r["memory"].casefold() for r in rows), (
        "Native search missed the stored decision"
    )
    report["native_hits"] = len(rows)
    for name in ("user_id", "thread_id"):
        other = {**scope, name: uuid4().hex}
        assert not n.search(query, **other)["results"]
    report["foreign_hits"] = 0
    print(n.name, "native retrieval and two scope checks passed", flush=True)
    with Memory(":memory:") as m:
        m.register_engine(EngineSpec("mixed", "1", retriever=external_retriever(n)))
        assert not m.search(query, engine="mixed", **scope)["context"]
        added = m.import_external(n, query, **scope)["results"]
        assert added and all(x["event"] == "ADD" for x in added)
        again = m.import_external(n, query, **scope)["results"]
        assert all(x["event"] == "UNCHANGED" for x in again)
        m.add("Atlas unrelated local text", **scope)
        out = m.compare_engines(query, engines=["mixed", "cma"], **scope)
        result = out["mixed"]["result"]
        report.update(
            imported=len(added),
            mixed_hits=len(result["results"]),
            compiler=result["policy"],
            mixed_bytes=result["token_count"],
        )
        assert "black" in result["context"].casefold(), result["context"][:120]
        assert result["policy"] == "r33" and result["token_count"] <= 448
        assert all(r["role"] == "tool" for r in result["results"])
        a = dict(user_id=scope["user_id"], allowed_threads=[scope["thread_id"]])
        plan = dict(
            operations=[
                dict(
                    thread=scope["thread_id"],
                    action="DEACTIVATE",
                    source=dict(id=row["id"], revision=row["revision"]),
                )
                for row in added
            ]
        )
        p = m.preview_plan(plan, **a)
        m.apply_plan(plan, token=p["token"], **a)
        assert not m.search(query, engine="mixed", **scope)["context"]
        assert n.search(query, **scope)["results"]
        report["after_local_deactivation"] = 0
    if agent:
        answer = n.answer("What color did I choose for the Atlas poster?", **scope)
        report.update(answer=answer["answer"][:160], tools=answer["tools"])
        assert "black" in answer["answer"].casefold(), report
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("provider", choices=sorted(PINS))
    p.add_argument("--url")
    p.add_argument("--checkout", type=Path)
    p.add_argument("--storage", type=Path)
    p.add_argument("--user", default="demo")
    p.add_argument("--thread", default="poster")
    p.add_argument("--model-url")
    p.add_argument("--model")
    p.add_argument("--write", action="store_true")
    p.add_argument("--agent", action="store_true")
    p.add_argument("--wait", type=int, default=180)
    args = p.parse_args()
    if args.provider != "memcog" and (not args.url or args.agent):
        p.error("Supply --url for EverOS and Hindsight. --agent is only for MemCog.")
    with ExitStack() as stack:
        report = verify(
            backend(args, stack),
            dict(user_id=args.user, thread_id=args.thread),
            write=args.write,
            agent=args.agent,
            wait=args.wait,
        )
        print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
