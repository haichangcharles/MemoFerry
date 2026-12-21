import importlib.util
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TypedDict
from unittest import TestCase, skipUnless
from unittest.mock import patch

from cma import Memory
from cma.providers import answer, chat_model, embedding_model


def has(name):
    return importlib.util.find_spec(name) is not None


class Providers(TestCase):
    @skipUnless(has("langgraph") and has("langchain_core"), "langgraph extra")
    def test_langgraph(self):
        from langgraph.graph import END, START, StateGraph

        from cma.langchain import memory_node

        class State(TypedDict):
            query: str
            context: str
            user_id: str

        with Memory(":memory:") as m:
            m.add("poster black", user_id="a")
            m.add("poster secret", user_id="b")
            g = StateGraph(State)
            g.add_node("recall", memory_node(m, user_id="a"))
            g.add_edge(START, "recall")
            g.add_edge("recall", END)
            out = g.compile().invoke(dict(query="poster", user_id="b"))
            self.assertIn("black", out["context"])
            self.assertNotIn("secret", out["context"])

    @skipUnless(has("sklearn") and has("langchain_core"), "local extra")
    def test_local(self):
        e = embedding_model("local", dimensions=128)
        self.assertEqual(len(e.embed_query("color")), 128)
        with Memory(":memory:", embeddings=e) as m:
            m.add("poster black", user_id="a")
            self.assertIn("black", m.search("poster", user_id="a")["context"])

    @skipUnless(has("langchain_openai") and has("langchain_ollama"), "model extras")
    @patch.dict(
        os.environ,
        {
            "NO_PROXY": "127.0.0.1",
            "no_proxy": "127.0.0.1",
            "ALL_PROXY": "",
            "all_proxy": "",
            "HTTP_PROXY": "",
            "HTTPS_PROXY": "",
            "http_proxy": "",
            "https_proxy": "",
        },
    )
    def test_loopback_only(self):
        calls = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                calls.append((self.path, data))
                if self.path == "/v1/chat/completions":
                    out = dict(
                        id="chatcmpl-test",
                        model="test",
                        object="chat.completion",
                        created=1,
                        choices=[
                            dict(
                                index=0,
                                finish_reason="stop",
                                message=dict(role="assistant", content="ok"),
                            )
                        ],
                    )
                elif self.path == "/v1/embeddings":
                    out = dict(
                        object="list",
                        data=[dict(object="embedding", index=0, embedding=[0.5, 0.5])],
                        model="test",
                        usage=dict(prompt_tokens=1, total_tokens=1),
                    )
                elif self.path == "/api/chat":
                    out = dict(
                        model="test",
                        done=True,
                        message=dict(role="assistant", content="ok"),
                    )
                elif self.path == "/api/embed":
                    out = dict(model="test", embeddings=[[0.5, 0.5]])
                else:
                    self.send_error(404)
                    return
                body = json.dumps(out).encode() + b"\n"
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = "http://127.0.0.1:" + str(server.server_port)
        with Memory(":memory:") as m:
            m.upsert("poster red", user_id="a", key="poster")
            m.upsert("poster black", user_id="a", key="poster")
            for name, opts in [
                ("openai", dict(api_key="test", base_url=base + "/v1", max_retries=0)),
                ("ollama", dict(base_url=base)),
            ]:
                model = chat_model(name, "test", **opts)
                self.assertEqual(
                    answer(m, "poster", model=model, user_id="a")["content"], "ok"
                )
                if name == "openai":
                    opts["check_embedding_ctx_length"] = False
                embeddings = embedding_model(name, "test", **opts)
                self.assertEqual(embeddings.embed_query("poster"), [0.5, 0.5])
            for _, d in calls:
                if "messages" in d:
                    self.assertIn("black", str(d["messages"]))
                    self.assertNotIn("poster red", str(d["messages"]))
            self.assertEqual(len(calls), 4)
