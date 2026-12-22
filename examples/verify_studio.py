"""Browser acceptance test. --live reads three pre-seeded, disposable Atlas stores."""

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

from playwright.sync_api import expect, sync_playwright


def exercise(page, url, token, services, agmem=False):
    page.set_default_timeout(30000)
    page.goto(url + "/#" + token)
    expect(page.locator("#workspace")).to_be_visible()
    assert "#" not in page.url
    assert page.evaluate("localStorage.length+sessionStorage.length") == 0
    if not services:
        expect(page.locator("#healthTitle")).to_contain_text("重复 Hook 1")
        page.click("#healthTitle")
        for label, count in [("移除 1 个", 0), ("撤销修复", 1), ("移除 1 个", 0)]:
            page.once("dialog", lambda d: d.accept())
            page.locator("#healthBody button").filter(has_text=label).click()
            expect(page.locator("#healthTitle")).to_contain_text(
                "重复 Hook " + str(count)
            )
        page.click("#rescan")
        expect(page.locator("#notice")).to_contain_text("诊断已更新")
        assert "PRIVATE-FIXTURE" not in page.content()
        page.click("#healthTitle")
    page.select_option("#goal", "local")
    expect(page.locator("[data-provider=otter]")).to_be_visible()
    expect(page.locator("[data-provider=cma]")).to_be_visible()
    expect(page.locator("[data-provider=mem0]")).to_be_visible()
    page.select_option("#goal", "service")
    expect(page.locator("[data-provider=hindsight]")).to_be_visible()
    expect(page.locator("[data-provider=otter]")).to_have_count(0)
    page.select_option("#goal", "all")
    page.locator("[data-provider=otter] button.primary").click()
    expect(page.locator("#route")).to_have_text("otter/native")
    page.locator("#save summary").click()
    page.fill("#text", "Atlas black <b>literal</b>")
    page.locator("#write button").click()
    expect(page.locator("#notice")).to_contain_text("接受")
    page.fill("#query", "Atlas")

    def search(route):
        expect(page.locator("#route")).to_have_text(route)
        page.click("#submit")
        expect(page.locator("#receipt")).to_contain_text(route, timeout=30000)
        evidence = page.inner_text("#evidence")
        assert "black" in evidence.casefold(), (route, evidence[:100])
        assert page.locator("#evidence b").count() == 0
        receipt = json.loads(page.locator("#trace").text_content())
        assert len(receipt["attempts"]) == 1 and receipt["engine"] == route
        print(
            page.viewport_size["width"], route, page.inner_text("#receipt"), flush=True
        )

    search("otter/native")
    page.click("#hybrid")
    search("otter/cma")
    page.click("#no")
    expect(page.locator("#scores")).to_contain_text("0/1")
    page.check("#smart")
    page.click("#submit")
    expect(page.locator("#receipt")).to_contain_text("otter/native")
    page.uncheck("#smart")
    for name, settings in services.items():
        page.locator(f"[data-provider={name}] button.primary").click()
        for key, value in settings.items():
            page.locator(f"#settings input[name={key}]").fill(value)
        page.click("#connect")
        expect(page.locator("#modal")).not_to_be_visible(timeout=30000)
        search(name + "/native")
        page.click("#hybrid")
        search(name + "/cma")
    for name in services:
        page.locator(f"[data-name={name}]").click()
        search(name + "/native")
    if services:
        for name in services:
            card = page.locator(f"[data-provider={name}]")
            card.get_by_role("button", name="断开").click()
            expect(card.locator("button.primary")).to_be_visible()
        page.click("#batch")
        for name, settings in services.items():
            pick = page.locator(f"[data-pick={name}]")
            pick.check()
            group = pick.locator("xpath=../following-sibling::div[1]")
            for key, value in settings.items():
                group.locator(f"input[name={key}]").fill(value)
        page.check("#mix")
        page.click("#connect")
        expect(page.locator("#modal")).not_to_be_visible(timeout=30000)
        search("hindsight/cma")
        for name in ("everos", "memcog"):
            page.locator(f"[data-name={name}]").click()
            expect(page.locator("#route")).to_have_text(name + "/native")
            page.click("#hybrid")
            search(name + "/cma")
    page.locator("[data-name=otter]").click()
    expect(page.locator("#route")).to_have_text("otter/native")
    page.locator("#transfer > summary").click()
    with page.expect_download() as dl:
        page.click("#download")
    assert json.loads(dl.value.path().read_text())["format"] == "opencma.facts.v1"
    page.locator("[data-name=cma]").click()
    expect(page.locator("#route")).to_have_text("cma/local")
    page.locator("#transfer > summary").click()
    page.locator("#archive").set_input_files(dl.value.path())
    page.once("dialog", lambda d: d.accept())
    page.locator("#load button").click()
    expect(page.locator("#notice")).to_contain_text("导入完成")
    search("cma/local")
    with page.expect_download() as archive:
        page.click("#download")
    assert (
        json.loads(archive.value.path().read_text())["payload"]["format"]
        == "opencma.workspace.v1"
    )
    if not services:
        exercise_pmm(page)
    if agmem:
        page.once("dialog", lambda d: d.accept())
        page.select_option("#goal", "source")
        card = page.locator("[data-provider=agmem]")
        card.locator("button.primary").click()
        expect(page.locator("#route")).to_have_text("agmem/native", timeout=130000)
        for i in range(2):
            if i:
                page.once("dialog", lambda d: d.accept())
            page.locator("#save summary").click()
            page.fill("#text", "Atlas black with agmem")
            page.locator("#write button").click()
            expect(page.locator("#notice")).to_contain_text("接受")
            expect(page.locator("#text")).to_have_value("")
        page.fill("#query", "Atlas")
        search("agmem/native")
        page.click("#hybrid")
        search("agmem/cma")
        assert "with agmem" in page.inner_text("#evidence")
        card.get_by_role("button", name="断开").click()
        expect(page.locator("#route")).to_have_text("未选择")
        card.locator("button.primary").click()
        search("agmem/native")
    width = page.viewport_size["width"]
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    page.click("#logout")
    assert not page.text_content("#evidence")
    print("Studio passed", width, flush=True)


def exercise_pmm(page):
    scope = "alpha <i>literal</i>"
    header = dict(pmm_version=1, source_provider="mem0", scope={"user_id": scope})
    records = [
        dict(id=str(i), scope_key=scope, content=f"Cedar {i}") for i in range(130)
    ]

    def choose():
        data = "\n".join(json.dumps(r) for r in [header, *records])
        page.locator("#manifest").set_input_files(
            {
                "name": "source.jsonl",
                "mimeType": "application/x-ndjson",
                "buffer": data.encode(),
            }
        )
        page.click("#inspect button")

    page.locator("#pmm > summary").click()
    page.fill("#instance", "desktop")
    choose()
    expect(page.locator("#report")).to_contain_text("新增 130")
    assert page.locator("#report i").count() == 0
    page.fill("#instance", "changed")
    expect(page.locator("#applyPmm")).to_be_hidden()
    page.fill("#instance", "desktop")
    choose()
    expect(page.locator("#applyPmm")).to_be_disabled()
    expect(page.locator("#report")).to_contain_text("run_id")
    page.check("#acceptScope")
    page.click("#applyPmm")
    expect(page.locator("#notice")).to_contain_text("已导入 130")
    choose()
    expect(page.locator("#report")).to_contain_text("已存在 130")
    expect(page.locator("#applyPmm")).to_be_hidden()
    records[0]["content"] = "changed"
    choose()
    expect(page.locator("#report")).to_contain_text("冲突 1")
    expect(page.locator("#applyPmm")).to_be_hidden()
    page.fill("#bank", "new-bank")
    page.once("dialog", lambda d: d.accept())
    with page.expect_download() as dl:
        page.click("#outgoing button")
    pmm = json.loads(dl.value.path().read_text())
    assert len(pmm["records"]) == 130 and {r["scope_key"] for r in pmm["records"]} == {
        "new-bank"
    }
    assert {r["content"] for r in pmm["records"]} == {f"Cedar {i}" for i in range(130)}
    print(
        "PMM preview, import, replay, conflict and export passed",
        page.viewport_size["width"],
        flush=True,
    )


def main(scenario=None, *, with_python=False):
    scenario = scenario or exercise
    p = argparse.ArgumentParser()
    p.add_argument("--python", default=sys.executable)
    p.add_argument("--browser")
    p.add_argument("--live", action="store_true")
    p.add_argument(
        "--agmem",
        action="store_true",
        help="Fetch and run pinned agmem in disposable stores",
    )
    p.add_argument("--root", type=Path)
    p.add_argument("--memcog", type=Path)
    p.add_argument("--hindsight")
    p.add_argument("--everos")
    p.add_argument("--user", default="iris")
    p.add_argument("--thread", default="launch")
    args = p.parse_args()
    if args.live and args.agmem:
        p.error("Use --agmem with disposable roots only")
    if args.live and not all([args.root, args.memcog, args.hindsight, args.everos]):
        p.error("Supply root, memcog, hindsight and everos for seeded checks")
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=args.browser, headless=True)
        for width in [1230] if args.live else [1230, 360]:
            with tempfile.TemporaryDirectory() as d, socket.socket() as sock:
                token = secrets.token_urlsafe(32)
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
                sock.close()
                root = Path(d)
                services = {}
                project = root / "test-project"
                settings = project / ".claude" / "settings.json"
                settings.parent.mkdir(parents=True)
                action = {"command": "memory-store PRIVATE-FIXTURE"}
                settings.write_text(
                    json.dumps({"hooks": {"Stop": [{"hooks": [action, action]}]}})
                )
                extra = ["--project", str(project)]
                if args.live:
                    root = args.root
                    extra = ["--memcog", str(args.memcog)]
                    services = {
                        "hindsight": {"url": args.hindsight},
                        "everos": {"url": args.everos},
                        "memcog": {},
                    }
                url = f"http://127.0.0.1:{port}"
                server = subprocess.Popen(
                    [
                        args.python,
                        "-m",
                        "cma.pdk" if args.live else "memoferry",
                        "studio",
                        "--root",
                        str(root),
                        "--user",
                        args.user,
                        "--thread",
                        args.thread,
                        "--no-browser",
                        "--port",
                        str(port),
                        *extra,
                    ],
                    env={**os.environ, "OPENCMA_STUDIO_TOKEN": token},
                )
                try:
                    opener = urllib.request.build_opener(
                        urllib.request.ProxyHandler({})
                    )
                    for _ in range(150):
                        try:
                            with opener.open(url, timeout=1):
                                break
                        except OSError:
                            if server.poll() is not None:
                                raise RuntimeError("Studio failed to start") from None
                            time.sleep(0.1)
                    page = browser.new_page(viewport=dict(width=width, height=860))
                    page.on("pageerror", lambda e: print("Page error", e))
                    try:
                        options = {"python": args.python} if with_python else {}
                        if args.agmem:
                            options["agmem"] = True
                        scenario(page, url, token, services, **options)
                    except Exception:
                        if not page.is_closed():
                            print(
                                "Status",
                                page.locator("#notice, #err").all_text_contents(),
                            )
                        raise
                    finally:
                        page.close()
                finally:
                    server.terminate()
                    server.wait(timeout=20)
        browser.close()


if __name__ == "__main__":
    main()
