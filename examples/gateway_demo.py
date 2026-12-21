"""Start a disposable HTTP listener and use the remote client. Install [server,router]."""

import secrets
import socket
import threading
import time
from contextlib import contextmanager

import uvicorn

from cma import Memory, MemoryRouter, Route, RouterClient
from cma.gateway import create_gateway


@contextmanager
def loopback(app):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        addr = sock.getsockname()
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="error", ws="none", loop="asyncio")
        )
        t = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        t.start()
        try:
            until = time.monotonic() + 15
            while not server.started:
                if not t.is_alive() or time.monotonic() > until:
                    raise RuntimeError("Gateway startup failed")
                time.sleep(0.02)
            yield "http://%s:%d" % addr
        finally:
            server.should_exit = True
            t.join(15)
            if t.is_alive():
                raise RuntimeError("Gateway did not stop")


def main():
    with Memory(":memory:") as m:
        router = MemoryRouter(
            {"local/cma": m, "app/read": Route(m, writable=False)}, default="local/cma"
        )
        handle = router.bind(user_id="alice", thread_id="poster", write=True)
        token = secrets.token_urlsafe(32)
        with (
            loopback(create_gateway({token: handle})) as url,
            RouterClient(url, token=token) as client,
        ):
            assert client.catalog() == handle.catalog()
            client.add("The Atlas poster is black.")
            out = client.search("Atlas", engine="app/read")
            assert "black" in out["context"]
            assert out["routing"]["engine"] == "app/read"
            assert len(client.get_all()["results"]) == 1
            assert (
                client.get_all(where={"priority": {"$exists": True}})["results"] == []
            )
            assert client.usage() == handle.usage()
            print(out["context"], out["routing"], client.usage())


if __name__ == "__main__":
    main()
