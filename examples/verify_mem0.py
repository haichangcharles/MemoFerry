"""Exercise the official client and local Qdrant in a temporary directory."""

import json
import os
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import version
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from cma.providers import embedding_model


@contextmanager
def local_mem0():
    model = embedding_model("local", dimensions=128)
    calls = []

    class Embeddings(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            calls.append(self.path)
            if self.path != "/v1/embeddings":
                self.send_error(400)
                return
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            texts = data["input"]
            if isinstance(texts, str):
                texts = [texts]
            if not all(isinstance(t, str) for t in texts):
                self.send_error(400)
                return
            vectors = model.embed_documents(texts)
            content = json.dumps(
                dict(
                    object="list",
                    model="local",
                    data=[
                        dict(object="embedding", index=i, embedding=v)
                        for i, v in enumerate(vectors)
                    ],
                    usage=dict(prompt_tokens=0, total_tokens=0),
                )
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

    with (
        TemporaryDirectory() as tmp,
        ThreadingHTTPServer(("127.0.0.1", 0), Embeddings) as server,
    ):
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        settings = {
            "HOME": tmp,
            "MEM0_DIR": tmp,
            "MEM0_TELEMETRY": "False",
            "NO_PROXY": "127.0.0.1",
            "HF_HUB_OFFLINE": "1",
        }
        with patch.dict(os.environ, settings, clear=True):
            from mem0 import Memory

            options = dict(
                api_key="offline",
                openai_base_url=f"http://127.0.0.1:{server.server_port}/v1",
                model="local",
            )
            client = Memory.from_config(
                dict(
                    vector_store=dict(
                        provider="qdrant",
                        config=dict(
                            path=tmp + "/qdrant",
                            collection_name="facts",
                            embedding_model_dims=128,
                            on_disk=False,
                        ),
                    ),
                    history_db_path=tmp + "/history.db",
                    embedder=dict(
                        provider="openai", config=dict(options, embedding_dims=128)
                    ),
                    llm=dict(provider="openai", config=options),
                )
            )
            try:
                yield client
            finally:
                client.close()
                client.vector_store.client.close()
                server.shutdown()
                worker.join()
            assert calls and set(calls) == {"/v1/embeddings"}, calls
            print(
                "mem0ai",
                version("mem0ai"),
                "qdrant-client",
                version("qdrant-client"),
                "loopback embeddings",
                len(calls),
                "generation requests 0",
            )


def main():
    from cma import (
        EngineSpec,
        Memory,
        MemoryRouter,
        OpenCMAMemory,
        Route,
        export_facts,
        mem0_retriever,
        open_engine,
    )
    from cma.components import ordered_compiler

    s = dict(user_id="alice", thread_id="poster")
    with local_mem0() as client:
        native = open_engine("mem0", client=client)
        native.add("poster color is black", **s)
        native.add("poster color is green", user_id="bob", thread_id="poster")
        native.add("poster color is blue", user_id="alice", thread_id="private")
        hits = native.search("poster color", **s)["results"]
        assert [h["memory"] for h in hits] == ["poster color is black"]
        page = native.get_all(**s)
        assert len(page["results"]) == 1
        with OpenCMAMemory(
            engine="mem0/cma", providers={"mem0": {"client": client}}, **s
        ) as names:
            assert "black" in names.search("poster color")["context"]
            assert len(names.search("poster color", engine="mem0")["results"]) == 1
        with Memory(":memory:") as destination:
            export_facts(native, **s).restore(destination, **s)
            assert "black" in destination.search("poster color", **s)["context"]
        ext = EngineSpec(
            "hybrid", "1", retriever=mem0_retriever(client), compiler=ordered_compiler()
        )
        with Memory(":memory:", engines=[ext]) as m:
            imported = m.import_mem0(page, run_id="poster", **s)["results"][0]
            m.add("poster color is white", **s)
            native.add("poster color is yellow", **s)
            view = m.search("poster color", engine="hybrid", **s)
            assert view["context"] == "tool: poster color is black", view
            assert view["results"][0]["id"] == imported["id"]
            app = MemoryRouter(
                {
                    "mem0/native": native,
                    "mem0/managed": Route(
                        m, engine="hybrid", provider="mem0", search_only=True
                    ),
                }
            ).bind(**s)
            assert app.catalog()["engines"]["mem0/managed"]["operations"] == ["search"]
            assert (
                app.search("poster color", engine="mem0/managed")["context"]
                == view["context"]
            )
            assert len(app.search("poster color", engine="mem0/native")["results"]) == 2
            assert not m.search(
                "poster color", engine="hybrid", user_id="bob", thread_id="poster"
            )["context"]
            p = dict(
                operations=[
                    dict(
                        action="DEACTIVATE",
                        thread="poster",
                        source=dict(id=imported["id"], revision=1),
                    )
                ]
            )
            scope = dict(user_id="alice", allowed_threads=["poster"])
            preview = m.preview_plan(p, **scope)
            m.apply_plan(p, token=preview["token"], **scope)
            assert not m.search("poster color", engine="hybrid", **s)["context"]
            assert len(native.search("poster color", **s)["results"]) == 2
            assert not app.search("poster color", engine="mem0/managed")["context"]
            print(
                "Mem0 direct, scoped import, live ranking, route switching and deactivation passed"
            )


if __name__ == "__main__":
    main()
