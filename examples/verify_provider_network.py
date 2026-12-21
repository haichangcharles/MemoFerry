"""Run a disposable gateway and optional cross-language / plugin delivery checks."""

import argparse
import os
import secrets
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from gateway_demo import loopback

from cma import Marketplace, OpenCMAMemory, RouterClient
from cma.gateway import create_gateway


def test_foreign_server():
    token = secrets.token_urlsafe(32)
    server = subprocess.Popen(
        ["node", str(Path(__file__).with_name("http_provider.mjs")), "alice", "海报"],
        stdout=subprocess.PIPE,
        text=True,
        env={**os.environ, "OPENCMA_TOKEN": token},
    )
    try:
        base = server.stdout.readline().strip()
        config = {
            "engine": "edge/cma",
            "providers": {
                "edge": {
                    "remote": {
                        "base_url": base,
                        "engine": "notebook/native",
                        "token": token,
                    }
                }
            },
        }
        with OpenCMAMemory.from_config(
            config, user_id="alice", thread_id="海报"
        ) as app:
            key = app.add("Atlas black")["results"][0]["id"]
            assert app.get_all(engine="edge")["results"][0]["id"] == key
            assert app.search("Atlas", engine="edge")["results"][0]["id"] == key
            assert "black" in app.search("Atlas")["context"]
        print("Independent Node provider passed native, inventory and CMA calls")
    finally:
        server.terminate()
        server.wait(timeout=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument(
        "--install-into",
        type=Path,
        help="An empty disposable virtualenv Python with the SDK installed",
    )
    parser.add_argument("--node", action="store_true")
    args = parser.parse_args()
    if args.node:
        test_foreign_server()
    scope = dict(user_id="test", thread_id="design")
    token = secrets.token_urlsafe(32)
    with (
        TemporaryDirectory() as tmp,
        OpenCMAMemory(providers={"cma": {"storage": ":memory:"}}, **scope) as source,
    ):
        market = Marketplace(tmp)
        package = market.publish(args.wheel)
        with loopback(create_gateway({token: source}, marketplace=market)) as url:
            with RouterClient(url, token=token, engine="cma/local") as c:
                assert c.search("missing")["routing"]["engine"] == "cma/local"
                assert c.marketplace(package["name"]) == [package]
                assert c.fetch_wheel(package["sha256"])[1] == args.wheel.read_bytes()
            options = {
                "remote": {"base_url": url, "token": token, "engine": "cma/local"}
            }
            with OpenCMAMemory(engine="lab", providers={"lab": options}, **scope) as m:
                m.add("Atlas black")
                assert "black" in m.search("Atlas", engine="lab/cma")["context"]
                assert len(m.get_all()["results"]) == 1
            try:
                OpenCMAMemory(engine="lab", providers={"lab": options}, user_id="other")
            except PermissionError:
                pass
            else:
                raise AssertionError("Scope mismatch accepted")
            print(
                "Remote provider, mixed search, scope mismatch and verified download passed"
            )
            env = {**os.environ, "OPENCMA_TOKEN": token, "OPENCMA_URL": url}
            if args.node:
                subprocess.run(
                    [
                        "node",
                        "-e",
                        """(async()=>{
                const headers={Authorization:'Bearer '+process.env.OPENCMA_TOKEN,'Content-Type':'application/json'}
                const request=async (path,data)=>{
                  const r=await fetch(process.env.OPENCMA_URL+'/v1/'+path,{headers,method:data?'POST':'GET',body:JSON.stringify(data)})
                  if(!r.ok) throw Error(r.status)
                  return r.json()
                }
                const catalog=await request('engines')
                if(!catalog.engines['cma/local']) throw Error('missing route')
                const r=await request('search',{engine:'cma/local',query:'Atlas'})
                if(!r.context.includes('black'))throw Error('missing evidence')
                console.log('Node HTTP client passed')
                })().catch(e=>{console.error(e);process.exitCode=1})""",
                    ],
                    env=env,
                    check=True,
                )
            if args.install_into:
                python = str(args.install_into)
                subprocess.run(
                    [
                        python,
                        "-I",
                        "-m",
                        "cma.pdk",
                        "install",
                        package["name"],
                        "--version",
                        package["version"],
                        "--registry",
                        url,
                        "--sha256",
                        package["sha256"],
                    ],
                    env=env,
                    check=True,
                )
                subprocess.run(
                    [
                        python,
                        "-I",
                        "-m",
                        "cma.pdk",
                        "check",
                        package["name"],
                        "--disposable",
                    ],
                    check=True,
                )


if __name__ == "__main__":
    main()
