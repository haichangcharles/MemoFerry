"""Install pinned Mem0 and local Qdrant through the Studio UI. Uses disposable roots."""

import time
from playwright.sync_api import expect
from verify_studio import main


def scenario(page, url, token, services):
    if services:
        raise ValueError("Use a disposable Studio")
    page.set_default_timeout(30000)
    page.on("dialog", lambda d: d.accept())
    page.goto(url + "/#" + token)
    tile = page.locator("[data-provider=mem0]")

    def write(value):
        page.click("#save summary")
        page.fill("#text", value)
        page.click("#write button")
        expect(page.locator("#text")).to_have_value("", timeout=20000)

    def check():
        page.fill("#query", "Atlas")
        page.click("#submit")
        expect(page.locator("#evidence")).to_contain_text("black", timeout=20000)
        assert "red" not in page.inner_text("#evidence")

    write("Atlas.color=red")
    start = time.monotonic()
    tile.get_by_text("安装并启用", exact=True).click()
    expect(page.locator("#route")).to_have_text("mem0/native", timeout=450000)
    write("Atlas.color=black")
    check()
    elapsed = time.monotonic() - start
    page.click("#hybrid")
    expect(page.locator("#route")).to_have_text("mem0/cma")
    check()
    page.click("#healthTitle")
    expect(page.locator("#healthBody")).to_contain_text("受管进程")
    page.click("#move > summary")
    page.select_option("#to", "cma/local")
    page.click("#previewMove")
    expect(page.locator("#previewCounts")).to_contain_text("冲突 1")
    page.locator("#choices label", has_text="black").locator("input").check()
    page.check("#permitMove")
    page.click("#applyMove")
    expect(page.locator("#current")).to_contain_text("副本")
    check()
    page.locator("#undoPane button", has_text="回退至").click()
    expect(page.locator("#route")).to_have_text("mem0/cma")
    tile.get_by_text("断开", exact=True).click()
    expect(page.locator("#healthBody")).not_to_contain_text("受管进程")
    tile.get_by_text("启用", exact=True).click()
    expect(page.locator("#route")).to_have_text("mem0/native", timeout=30000)
    check()
    page.click("[data-name=cma]")
    expect(page.locator("#route")).to_have_text("cma/local")
    page.fill("#query", "Atlas")
    page.click("#submit")
    expect(page.locator("#evidence")).to_contain_text("red")
    assert "black" not in page.inner_text("#evidence")
    tile.get_by_text("断开", exact=True).click()
    tile.get_by_text("卸载运行包", exact=True).click()
    expect(tile).to_contain_text("已移除运行包")
    tile.get_by_text("安装并启用", exact=True).click()
    expect(page.locator("#route")).to_have_text("mem0/native", timeout=450000)
    check()
    tile.get_by_text("断开", exact=True).click()
    expect(tile).to_contain_text("卸载运行包")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    print(
        "Mem0 managed install, read, hybrid, transfer, rollback, reconnect passed",
        page.viewport_size["width"],
        round(elapsed, 2),
        flush=True,
    )


if __name__ == "__main__":
    main(scenario)
