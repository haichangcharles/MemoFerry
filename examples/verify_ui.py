import argparse
import json
import os
import pathlib
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import sync_playwright

parser = argparse.ArgumentParser(
    description="Run a temporary loopback service against a fresh UI database"
)
parser.add_argument(
    "--python", default=sys.executable, help="Interpreter containing the server extra"
)
parser.add_argument("--browser", help="Optional local Chromium executable")
args = parser.parse_args()
with tempfile.TemporaryDirectory() as tmp:
    root = pathlib.Path(tmp)
    token = secrets.token_urlsafe(32)
    (root / "access.json").write_text(
        json.dumps(
            {token: dict(user_id="demo", threads=["poster", "research"], write=True)}
        )
    )
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(
        os.environ,
        OPENCMA_DB=str(root / "db"),
        OPENCMA_ACCESS_FILE=str(root / "access.json"),
        OPENCMA_PORT=str(port),
    )
    server = subprocess.Popen(
        [args.python, "-c", "from cma.service import main;main()"], env=env
    )
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(80):
            try:
                urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                    base + "/health", timeout=0.5
                ).read()
                break
            except Exception:
                time.sleep(0.15)
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=args.browser, headless=True)
            page = browser.new_page(viewport=dict(width=1320, height=820))
            page.set_default_timeout(4500)
            page.on("pageerror", lambda msg: print("ERROR", msg))
            page.goto(base)
            page.fill("#token", token)
            page.click("#auth button")
            page.click("#toggle")
            page.click("#commit")
            page.click("#add")
            page.fill("#key", "poster.color")
            page.fill("#value", "海报使用红色")
            page.click("#fact .primary")
            page.click("#commit")
            page.click("#nodes button")
            page.get_by_text("修改内容", exact=True).click()
            page.fill("#value", "海报使用黑色")
            page.click("#fact .primary")
            page.click("#commit")
            page.wait_for_selector("#nodes button:nth-of-type(2)")
            page.fill("#query", "海报")
            page.click("#search button")
            page.wait_for_selector("#answer pre")
            assert "黑色" in page.inner_text(
                "#answer"
            ) and "红色" not in page.inner_text("#answer")
            page.get_by_text("有帮助", exact=True).click()
            page.get_by_text("已记录反馈").wait_for()
            page.locator("#nodes button").last.click()
            for width in (390, 320):
                page.set_viewport_size(dict(width=width, height=844))
                print(width, page.evaluate("document.documentElement.scrollWidth"))
                assert page.evaluate("document.documentElement.scrollWidth") <= width
            page.get_by_text("停用这条记忆").click()
            page.click("#commit")
            page.get_by_text("0 条可用 · 2 个版本").wait_for()
            page.click("#toggle")
            page.click("#commit")
            page.get_by_text("已暂停", exact=True).wait_for()
            page.click("#toggle")
            page.click("#commit")
            page.get_by_text("活动中", exact=True).wait_for()
            page.select_option("#thread", "research")
            page.get_by_text("待创建", exact=True).wait_for()
            assert "poster.color" not in page.inner_text("#nodes")
            assert token not in page.content()
            print("browser smoke passed")
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
