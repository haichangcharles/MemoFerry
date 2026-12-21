"""Exercise OpenMem's MCP tool functions against a loopback adapter over the Mem0 SDK.

Use disposable stores only. No production REST server or MCP client is involved.
"""

import json
import shutil
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit

from verify_mem0 import local_mem0

from cma import Memory
from cma.pmm import export_pmm, import_pmm, preview_pmm

RUN = """
import {pathToFileURL} from "node:url";
import {readFileSync} from "node:fs";
const [source,baseUrl] = process.argv.slice(1);
const {callUnifiedTool}=await import(pathToFileURL(source).href);
const {name,args}=JSON.parse(readFileSync(0,"utf8"));
const result=await callUnifiedTool({provider:"mem0",mem0:{baseUrl}},name,args);
if(result.isError) throw Error("OpenMem failed");
process.stdout.write(result.content[0].text);
"""


def main(repo):
    repo = Path(repo).resolve()
    assert (
        subprocess.check_output(
            ["git", "-C", repo, "rev-parse", "HEAD"], text=True
        ).strip()
        == "c6a90b3b72f38fbe4230876742ea640ddace4666"
    )
    assert not subprocess.check_output(
        ["git", "-C", repo, "status", "--porcelain", "--", "cli"]
    )
    node = shutil.which("node")
    calls = []

    class LocalAPI(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, value):
            raw = json.dumps(value, default=str).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            u = urlsplit(self.path)
            assert u.path == "/memories"
            q = parse_qs(u.query)
            user = q["user_id"][0]
            assert user in {"alpha", "destination", "combined"}
            calls.append(("list", user))
            self.send(sdk.get_all(filters={"user_id": user}, top_k=int(q["top_k"][0])))

        def do_POST(self):
            assert self.path == "/memories"
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert (
                body["user_id"] in {"alpha", "destination", "combined"}
                and body["infer"] is False
            )
            calls.append(("add", body["user_id"]))
            self.send(sdk.add(**body))

    with (
        tempfile.TemporaryDirectory() as home,
        local_mem0() as sdk,
        ThreadingHTTPServer(("127.0.0.1", 0), LocalAPI) as server,
    ):
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()

        def run(name, **args):
            return subprocess.check_output(
                [
                    node,
                    "--input-type=module",
                    "-e",
                    RUN,
                    repo / "cli/mcp/memory-facade.mjs",
                    f"http://127.0.0.1:{server.server_port}",
                ],
                env={"HOME": home, "NO_PROXY": "127.0.0.1"},
                input=json.dumps(dict(name=name, args=args)),
                text=True,
                timeout=45,
            )

        try:
            notes = ["Cedar is black", "Review on Thursday", "Plan A was dropped"]
            for note in notes:
                run("memory_add", content=note, bank="alpha")
            sdk.add("Other user's text", user_id="outside", infer=False)
            raw = run("memory_export", bank="alpha", format="jsonl")
            assert "Other user's text" not in raw
            with Memory(":memory:") as m:
                scope = dict(user_id="alice", thread_id="studio")
                opts = dict(**scope, instance="sdk")
                review = preview_pmm(m, raw, **opts)
                assert (
                    import_pmm(
                        m,
                        raw,
                        **opts,
                        bank="alpha",
                        accept_flatten=True,
                        review_id=review["review_id"],
                    )["imported"]
                    == 3
                )
                assert sorted(
                    r["memory"] for r in m.get_all(**scope)["results"]
                ) == sorted(notes)
                out = export_pmm(m, **scope, bank="destination")
            for count in (3, 0):
                stats = json.loads(
                    run(
                        "memory_import",
                        data=out["archive"],
                        merge_strategy="skip_duplicates",
                    )
                )
                assert stats["imported_count"] == count, stats
            dest = sdk.get_all(filters={"user_id": "destination"}, top_k=10)["results"]
            assert sorted(r["memory"] for r in dest) == sorted(notes)
            assert calls.count(("add", "destination")) == 3
            print(
                "Mem0 -> OpenMem -> CMA -> OpenMem -> Mem0 verified; 3 distinct notes, 0 replay writes"
            )
            for thread in ("a", "b"):
                sdk.add(
                    "Synthetic thread " + thread,
                    user_id="combined",
                    run_id=thread,
                    infer=False,
                )
            shared = json.loads(run("memory_export", bank="combined"))
            print(
                "Two run IDs in one Mem0 user",
                len(shared["records"]),
                "rows. Per-record fields",
                sorted(shared["records"][0]),
                "run_id in PMM",
                "run_id" in json.dumps(shared),
            )
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    main(sys.argv[1])
