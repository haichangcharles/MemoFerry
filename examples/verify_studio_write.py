"""Write exactly once per test source. Only for disposable stores and local inference."""

import os
import time
from urllib.parse import urlsplit
from uuid import uuid4

import verify_studio
from playwright.sync_api import expect


def fresh(page, url, token, services):
    if set(services) != {"hindsight", "everos", "memcog"}:
        raise ValueError("Use --live with disposable services")
    services["memcog"] = {
        "url": os.environ["CMA_TEST_MODEL_URL"],
        "model": os.environ["CMA_TEST_MODEL"],
    }
    if any(urlsplit(s["url"]).hostname != "127.0.0.1" for s in services.values()):
        raise ValueError("Disposable loopback servers required")
    page.set_default_timeout(30000)
    page.goto(url + "/#" + token)
    expect(page.locator("#workspace")).to_be_visible()
    page.click("#batch")
    for name, settings in services.items():
        pick = page.locator(f"[data-pick={name}]")
        pick.check()
        group = pick.locator("xpath=../following-sibling::div[1]")
        for key, value in settings.items():
            group.locator(f"input[name={key}]").fill(value)
    page.click("#connect")
    expect(page.locator("#modal")).not_to_be_visible(timeout=30000)
    for name in ("memcog", "hindsight", "everos"):
        page.locator(f"[data-name={name}]").click()
        expect(page.locator("#route")).to_have_text(name + "/native")
        page.click("#hybrid")
        expect(page.locator("#route")).to_have_text(name + "/cma")
        page.locator("#save summary").click()
        page.fill(
            "#text",
            "I am planning the Cedar exhibition. My final decision for the Cedar exhibition poster is a purple background. Remember that the Cedar poster must stay purple for all future print runs.",
        )
        start = time.monotonic()
        print(name, "writing", flush=True)
        with page.expect_response(
            lambda r: r.url.endswith("/v1/memories"), timeout=1300000
        ) as result:
            page.locator("#write button").click()
        r = result.value
        assert r.status == 200 and r.json()["routing"]["engine"] == name + "/cma", (
            "Inspect the source before retrying"
        )
        print(name, "accepted", round(time.monotonic() - start, 1), flush=True)
        expect(page.locator("#notice")).to_contain_text("接受")
        page.fill("#query", "Cedar")
        end = time.monotonic() + 270
        for mode in ("cma", "native"):
            if mode == "native":
                page.click("#hybrid")
            expect(page.locator("#route")).to_have_text(name + "/" + mode)
            while True:
                page.click("#submit")
                expect(page.locator("#receipt")).to_contain_text(
                    name + "/" + mode, timeout=30000
                )
                if "purple" in page.inner_text("#evidence").casefold():
                    print(
                        name,
                        mode,
                        "verified",
                        page.inner_text("#receipt"),
                        round(time.monotonic() - start, 1),
                        flush=True,
                    )
                    break
                if time.monotonic() > end or name == "memcog":
                    raise AssertionError("Write accepted but no usable result")
                time.sleep(5)


if __name__ == "__main__":
    import sys

    if "--user" in sys.argv or any(x.startswith("--user=") for x in sys.argv):
        raise SystemExit("Test uses a new random user")
    sys.argv.extend(["--user", "operator-" + uuid4().hex])
    verify_studio.exercise = fresh
    verify_studio.main()
