"""Exercise isolated Studio workspaces with Chromium on desktop and mobile."""

from playwright.sync_api import expect
from verify_studio import main


def scenario(page, url, token, services):
    page.set_default_timeout(7000)
    page.on("dialog", lambda d: d.accept())
    page.goto(url + "/#" + token)
    page.click("#versions summary")

    def edit(key, value):
        page.click("#listFacts")
        expect(page.locator("#workspace")).not_to_have_attribute("aria-busy", "true")
        page.fill("#slot", key)
        page.fill("#slotValue", value)
        page.click("#keyed button")
        expect(page.locator("#factRows")).to_contain_text(value)

    edit("poster.color", "red")
    page.fill("#branchName", "Draft")
    page.click("#fork")
    expect(page.locator("#current")).to_contain_text("Draft")
    edit("poster.color", "black")
    page.click("[data-name=cma]")
    expect(page.locator("#route")).to_have_text("cma/local")
    edit("poster.color", "navy")
    page.click("#branchList button")
    expect(page.locator("#current")).to_contain_text("Draft")
    page.click("#listFacts")
    page.click("#compareBase")
    box = page.locator("#diffRows")
    for v in ("red", "navy", "black"):
        expect(box).to_contain_text(v)
    expect(page.locator("#merge")).to_be_disabled()
    box.locator("select").select_option("branch")
    page.fill("#branchName", "Final")
    page.click("#merge")
    expect(page.locator("#current")).to_contain_text("Final")
    page.click("#listFacts")
    expect(page.locator("#factRows")).to_contain_text("black")
    page.locator("#factRows button", has_text="查看历史").click()
    expect(page.locator("#revisionList")).to_contain_text("red")
    page.locator("#revisionList button", has_text="收起").click()
    page.click("#playground summary")
    page.select_option("#right", "cma/local")
    page.fill("#sameQuery", "poster.color")
    page.click("#compareNow")
    expect(page.locator("#pairs article")).to_have_count(2)
    expect(page.locator("#pairs article").first).to_contain_text("black")
    expect(page.locator("#pairs article").last).to_contain_text("navy")
    page.fill("#branchName", "Restore")
    page.click("#recover")
    expect(page.locator("#current")).to_contain_text("Restore")
    page.click("#listFacts")
    expect(page.locator("#factRows")).to_contain_text("navy")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.click("#logout")
    expect(page.locator("#factRows")).to_be_empty()
    expect(page.locator("#pairs")).to_be_empty()
    print("Versions, compare, recovery passed", page.viewport_size["width"], flush=True)


if __name__ == "__main__":
    main(scenario)
