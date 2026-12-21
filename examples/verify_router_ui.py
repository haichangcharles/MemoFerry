"""Test the optional router console in Chromium. The browser receives no external URL."""

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--browser")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        token = secrets.token_urlsafe(32)
        config = root / "config.json"
        config.write_text(
            json.dumps(
                {"engine": "cma", "providers": {"cma": {"storage": str(root / "m.db")}}}
            )
        )
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        server = subprocess.Popen(
            [
                args.python,
                "-m",
                "cma.pdk",
                "serve",
                str(config),
                "--user",
                "demo",
                "--write",
                "--port",
                str(port),
                "--registry",
                str(Path(__file__).resolve().parent / "marketplace"),
            ],
            env={**os.environ, "OPENCMA_TOKEN": token},
        )
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for _ in range(80):
                try:
                    with opener.open(url, timeout=1):
                        break
                except OSError:
                    time.sleep(0.15)
            payload = json.dumps({"text": "Atlas black <b>unsafe</b>"}).encode()
            req = urllib.request.Request(
                url + "/v1/memories",
                payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer " + token,
                },
            )
            with opener.open(req, timeout=5) as r:
                assert r.status == 200
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=args.browser, headless=True)
                for width in [1240, 360]:
                    page = browser.new_page(viewport=dict(width=width, height=800))
                    page.set_default_timeout(6000)
                    page.goto(url)
                    page.fill("#token", token)
                    page.click("#connect button")
                    page.wait_for_selector("#packages")
                    page.fill("#query", "Atlas")
                    page.click("#submit")
                    page.wait_for_selector("#output")
                    assert "black" in page.inner_text("#evidence")
                    assert not page.locator("#evidence b").count()
                    assert page.input_value("#token") == ""
                    assert (
                        page.evaluate("document.documentElement.scrollWidth") <= width
                    )
                    assert (
                        page.evaluate("localStorage.length+sessionStorage.length") == 0
                    )
                    page.click("#disconnect")
                    assert not page.text_content("#evidence")
                    page.close()
                    print("Router console passed", width)
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=15)


if __name__ == "__main__":
    main()
