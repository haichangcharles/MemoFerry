"""Run against a new disposable Studio per viewport. Add --agmem for the official checkout."""

from playwright.sync_api import expect
from verify_studio import main


def exercise(page, url, token, services, agmem=False):
    assert not services
    page.set_default_timeout(14000)
    page.goto(url + "/#" + token)
    expect(page.locator("#workspace")).to_be_visible()
    width = page.viewport_size["width"]

    def write(message):
        page.locator("#save summary").click()
        page.fill("#text", message)
        page.locator("#write button").click()
        expect(page.locator("#text")).to_have_value("")
        expect(page.locator("#notice")).to_contain_text("接受")

    def search(expected, excluded):
        page.fill("#query", "Atlas")
        page.click("#submit")
        expect(page.locator("#result")).to_be_visible()
        expect(page.locator("#evidence")).to_contain_text(expected)
        assert excluded not in page.inner_text("#evidence")

    def move(target, color):
        if not page.locator("#move").evaluate("(x)=>x.open"):
            page.click("#move > summary")
        page.select_option("#to", target)
        if agmem and (
            target == "agmem/native" or page.inner_text("#route").startswith("agmem/")
        ):
            page.fill("#subset", "Atlas")
        page.click("#previewMove")
        expect(page.locator("#selection")).to_be_visible()
        print(width, target, page.inner_text("#previewCounts"), flush=True)
        expect(page.locator("#previewCounts")).to_contain_text("冲突 1")
        page.locator("#choices label").filter(has_text="Atlas.color=" + color).locator(
            "input"
        ).check()
        page.check("#permitMove")
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        page.click("#applyMove")
        expect(page.locator("#current")).to_contain_text("副本")
        expect(page.locator("#undoPane")).to_be_visible()
        return page.inner_text("#route")

    def rollback(route):
        page.once("dialog", lambda d: d.accept())
        page.locator("#undoPane button").click()
        expect(page.locator("#route")).to_have_text(route)

    write("Atlas.color=red")
    write("Atlas team Iris")
    page.locator("[data-provider=otter] button.primary").click()
    expect(page.locator("#route")).to_have_text("otter/native")
    write("Atlas.color=black")
    write("Atlas team Iris")
    page.click("#hybrid")
    expect(page.locator("#route")).to_have_text("otter/cma")
    write("Atlas team Iris")
    expect(page.locator("#healthTitle")).to_contain_text("重复提交 1")
    assert "PRIVATE-FIXTURE" not in page.content()
    page.once("dialog", lambda d: d.accept())
    page.locator("#healthBody button").filter(has_text="移除").click()
    expect(page.locator("#healthTitle")).to_contain_text("重复 Hook 0")
    trial = move("cma/local", "black")
    search("black", "red")
    write("Atlas signed after migration")
    expect(page.locator("#undoPane")).to_contain_text("新增写入 1")
    page.click("#handoff summary")
    page.fill("#agent", "Codex")
    page.click("#reviewShare")
    expect(page.locator("#grant")).to_be_disabled()
    page.locator("#shareChoices label").filter(has_text="signed").locator(
        "input"
    ).check()

    def send():
        page.once("dialog", lambda d: d.accept())
        page.click("#grant")
        expect(page.locator("#pass")).to_be_visible()
        return page.input_value("#ticket")

    key = send()
    assert key and key not in page.url and key not in page.content()
    from subprocess import run
    import json
    import sys

    def receive(token):
        return run(
            [
                sys.executable,
                "-m",
                "cma.handoff",
                "--port",
                url.rsplit(":", 1)[-1],
                "--agent",
                "Codex",
            ],
            input=token + "\n",
            capture_output=True,
            text=True,
            timeout=12,
        )

    result = receive(key)
    assert result.returncode == 0, result.stderr[-120:]
    assert [r["memory"] for r in json.loads(result.stdout)["results"]] == [
        "Atlas signed after migration"
    ]
    assert receive(key).returncode != 0
    page.click("#refreshPass")
    expect(page.locator("#ticket")).to_have_value("")
    page.click("#reviewShare")
    expect(page.locator("#delta")).to_contain_text("未领取 2 · 已领取 1")
    page.click("#deltaOnly")
    expect(page.locator("#shareChoices input:checked")).to_have_count(2)
    key = send()
    page.click("#grants button")
    expect(page.locator("#ticket")).to_have_value("")
    assert receive(key).returncode != 0
    print(
        width,
        "Independent CLI claim, delta, replay rejection and revocation passed",
        flush=True,
    )
    rollback("otter/cma")
    search("black", "signed")
    page.locator("#past button").first.click()
    expect(page.locator("#route")).to_have_text(trial)
    search("signed", "red")
    rollback("otter/cma")
    page.click("[data-name=cma]")
    expect(page.locator("#route")).to_have_text("cma/local")
    search("red", "black")
    move("otter/native", "black")
    search("black", "red")
    page.click("#hybrid")
    expect(page.locator("#hybrid")).to_have_attribute("aria-pressed", "true")
    search("black", "red")
    rollback("cma/local")
    if agmem:
        page.once("dialog", lambda d: d.accept())
        page.locator("[data-provider=agmem] button.primary").click()
        expect(page.locator("#route")).to_have_text("agmem/native", timeout=140000)
        write("Atlas.color=blue")
        move("otter/native", "blue")
        search("blue", "black")
        rollback("agmem/native")
        page.click("[data-name=cma]")
        expect(page.locator("#route")).to_have_text("cma/local")
        move("agmem/native", "red")
        search("red", "blue")
        rollback("cma/local")
        page.click("[data-name=agmem]")
        expect(page.locator("#route")).to_have_text("agmem/native")
        search("blue", "red")
    print(
        "Verified conflict choice, isolation, rollback and reopening", width, flush=True
    )
    page.click("#logout")
    assert not page.text_content("#choices") and not page.text_content("#past")


if __name__ == "__main__":
    main(exercise)
