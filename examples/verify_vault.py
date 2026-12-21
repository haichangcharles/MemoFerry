"""Probe immutable archives, trial index visibility and a two-question batch in Studio."""

from playwright.sync_api import expect
from verify_studio import main


def scenario(page, url, token, services):
    if services:
        raise ValueError("Disposable tests only")
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(url + "/#" + token)
    page.locator("[data-provider=otter] button.primary").click()
    expect(page.locator("#route")).to_have_text("otter/native")
    page.click("[data-name=cma]")
    expect(page.locator("#route")).to_have_text("cma/local")
    page.click("#versions summary")
    for value in ("red", "black"):
        page.click("#listFacts")
        expect(page.locator("#workspace")).not_to_have_attribute("aria-busy", "true")
        page.fill("#slot", "poster.color")
        page.fill("#slotValue", "Atlas " + value)
        page.click("#keyed button")
        expect(page.locator("#factRows")).to_contain_text("Atlas " + value)
    page.click("#vault summary")
    page.fill("#vaultLabel", "Review")
    page.click("#vaultSave")
    expect(page.locator("#vaultInfo")).to_contain_text("1 个恢复点")
    with page.expect_download() as transfer:
        page.click("#vaultExport")
    raw = transfer.value.path().read_text()
    assert "Atlas red" in raw and "Atlas black" in raw
    page.select_option("#vaultTarget", "otter")
    page.click("#vaultPlan")
    expect(page.locator("#vaultReport")).to_contain_text("2 条版本")
    expect(page.locator("#vaultReport")).to_contain_text("可索引 1 条")
    page.click("#vaultApply")
    expect(page.locator("#current")).to_contain_text("副本")
    expect(page.locator("#save")).to_be_hidden()
    page.fill("#query", "Atlas")
    page.click("#submit")
    expect(page.locator("#evidence")).to_contain_text("black")
    assert "red" not in page.inner_text("#evidence")
    page.click("#playground summary")
    page.select_option("#right", "cma/local")
    page.fill("#examples", "Atlas | black\nAtlas | missing")
    page.click("#batchCompare")
    expect(page.locator("#workspace")).not_to_have_attribute("aria-busy", "true")
    expect(
        page.locator("#batchRows article", has_text="命中 1/2 · 失败 0")
    ).to_have_count(2)
    page.click("#vaultList")
    expect(page.locator("#vaultTarget")).to_have_value("cma")
    page.click("#vaultPlan")
    page.click("#vaultApply")
    expect(page.locator("#save")).to_be_visible()
    page.click("#listFacts")
    expect(page.locator("#factRows")).to_contain_text("Atlas black")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    print(
        "Both revisions restored, active-only index and batch scoring passed",
        page.viewport_size["width"],
    )


if __name__ == "__main__":
    main(scenario)
