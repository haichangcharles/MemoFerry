"""Explicit opt-in. Deploy two official services, run local inference, remove test data."""

import os
import time
from playwright.sync_api import expect
from verify_studio import main


def scenario(page, url, token, services):
    if services:
        raise ValueError("Run on a disposable project only")
    if page.viewport_size["width"] != 1230:
        return
    model = os.environ["OPENCMA_TEST_MODEL"]
    base = os.environ["OPENCMA_TEST_URL"]
    page.on("dialog", lambda d: d.accept())
    page.goto(url + "/#" + token)

    def wait():
        expect(page.locator("#workspace")).not_to_have_attribute(
            "aria-busy", "true", timeout=1200000
        )
        expect(page.locator("#notice")).not_to_have_class("bad")

    def query():
        page.fill("#query", "Atlas")
        for _ in range(80):
            page.click("#submit")
            wait()
            if "black" in page.inner_text("#evidence").casefold():
                return
            time.sleep(3)
        raise ValueError("Expected Atlas black in recall")

    points = {}
    for name in ["everos", "hindsight"]:
        card = page.locator("[data-provider=" + name + "]")
        card.locator("summary").click()
        card.get_by_label("本机模型地址").fill(base)
        card.get_by_label("模型 ID").fill(model)
        card.get_by_text("安装并启动").click()
        wait()
        expect(page.locator("#route")).to_have_text(name + "/native")
        page.click("#save summary")
        page.fill(
            "#text",
            "For the Atlas launch, I chose a black poster background and gold title. Review the print proof tomorrow.",
        )
        page.click("#write button")
        wait()
        expect(page.locator("#notice")).to_contain_text("接受")
        query()
        page.click("#hybrid")
        wait()
        query()
        if not page.locator("#vault").evaluate("(e)=>e.open"):
            page.click("#vault summary")
        page.fill("#vaultLabel", name + " launch")
        page.click("#vaultSave")
        wait()
        points[name] = page.input_value("#checkpoint")
        page.click("#vaultPlan")
        wait()
        page.click("#vaultApply")
        wait()
        assert page.inner_text("#route").endswith("/local")
        query()
        print(name, "installed, retained, recalled, hybrid and restored")
    for source, target in [("everos", "hindsight"), ("hindsight", "everos")]:
        page.click("[data-name=" + source + "]")
        wait()
        page.click("#vaultList")
        wait()
        page.select_option("#checkpoint", points[source])
        page.select_option("#vaultTarget", target)
        page.click("#vaultPlan")
        wait()
        page.click("#vaultApply")
        wait()
        expect(page.locator("#save")).to_be_hidden()
        query()
        page.click("#hybrid")
        wait()
        query()
        if not page.locator("#move").evaluate("(e)=>e.open"):
            page.click("#move > summary")
        page.locator("#undoPane button", has_text="回退至").click()
        wait()
        expect(page.locator("#route")).to_have_text(source + "/native")
        print(source, "to", target, "and back")
    for name in points:
        card = page.locator("[data-provider=" + name + "]")
        card.get_by_text("断开", exact=True).click()
        wait()
        card.get_by_text("卸载运行包", exact=True).click()
        wait()
        expect(card.get_by_text("卸载运行包", exact=True)).to_have_count(0)


if __name__ == "__main__":
    main(scenario)
