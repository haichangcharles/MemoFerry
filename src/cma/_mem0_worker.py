"""Model-free personal store. This worker imports only its dedicated wheel directory."""

import contextlib
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import version
import json
import math
from pathlib import Path
import secrets
import sys
from threading import Thread


def vector(text):
    # Signed character n-grams, independent of Python's per-process hash seed.
    bins = [0] * 512
    words = " " + " ".join(text.casefold().split()) + " "
    for size in (2, 3, 4):
        for i in range(len(words) - size + 1):
            h = int.from_bytes(
                hashlib.blake2s(words[i : i + size].encode(), digest_size=2).digest(),
                "big",
            )
            bins[h % 512] += 1 if h & 512 else -1
    norm = math.sqrt(sum(x * x for x in bins)) or 1
    return [x / norm for x in bins]


class Local(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        size = int(self.headers.get("Content-Length", 0))
        if (
            self.path != "/v1/embeddings"
            or self.headers.get("Authorization") != "Bearer " + self.server.key
            or not 0 < size < 2**20
        ):
            self.send_error(403)
            return
        inputs = json.loads(self.rfile.read(size))["input"]
        texts = [inputs] if isinstance(inputs, str) else inputs
        items = [
            dict(index=i, object="embedding", embedding=vector(x))
            for i, x in enumerate(texts)
        ]
        body = json.dumps(
            dict(
                data=items,
                object="list",
                model="cma-char-v1",
                usage=dict(prompt_tokens=0, total_tokens=0),
            )
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(output):
    sys.path.append(sys.argv[1])
    if version("mem0ai") != "2.2.1" or version("qdrant-client") != "1.20.1":
        raise ValueError("Version drift")
    from mem0 import Memory

    root = Path(sys.argv[2])
    with ThreadingHTTPServer(("127.0.0.1", 0), Local) as server:
        server.key = secrets.token_hex(32)
        Thread(target=server.serve_forever, daemon=True).start()
        options = dict(
            api_key=server.key,
            openai_base_url=f"http://127.0.0.1:{server.server_port}/v1",
            model="cma-char-v1",
        )
        sdk = Memory.from_config(
            dict(
                vector_store=dict(
                    provider="qdrant",
                    config=dict(
                        collection_name="notes",
                        path=str(root / "index"),
                        embedding_model_dims=512,
                    ),
                ),
                history_db_path=str(root / "history.db"),
                embedder=dict(
                    provider="openai", config=dict(options, embedding_dims=512)
                ),
                llm=dict(provider="openai", config=options),
            )
        )
        try:
            for line in sys.stdin.buffer:
                try:
                    req = json.loads(line)
                    method = {
                        "search": sdk.search,
                        "get_all": sdk.get_all,
                        "add": sdk.add,
                    }[req["op"]]
                    result = method(*req["args"], **req["options"])
                    if req["op"] == "add" and not result.get("results"):
                        raise ValueError("No receipt")
                    msg = json.dumps(
                        dict(ok=True, data=result), default=str, allow_nan=False
                    )
                except Exception:
                    msg = '{"ok":false}'
                print(msg, file=output, flush=True)
        finally:
            sdk.close()
            sdk.vector_store.client.close()
            server.shutdown()


if __name__ == "__main__":
    with contextlib.redirect_stdout(sys.stderr):
        serve(sys.__stdout__)
