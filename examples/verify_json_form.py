"""Exercise form-only onboarding against an ordinary REST service without a provider SDK."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

import verify_studio
from playwright.sync_api import expect


class Notes(BaseHTTPRequestHandler):
    rows = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        scope = {"owner": body["principal"], "room": body["space"]}
        if self.path == "/notes":
            row = dict(**scope, uid=uuid4().hex, entry={"note": body["line"]})
            self.rows.append(row)
            response = {"receipt": {"value": row["uid"]}, **scope}
        elif self.path == "/find":
            response = {
                "data": {
                    "hits": [
                        r
                        for r in self.rows
                        if all(r[k] == v for k, v in scope.items())
                        and body["q"] in r["entry"]["note"]
                    ][: body["n"]]
                }
            }
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(response).encode())


def exercise(page, url, token, services):
    page.set_default_timeout(15000)
    page.goto(url + "/#" + token)
    page.locator("[data-provider=http] button.primary").click()
    page.locator("#fields summary").click()
    key = "Jasmine" + uuid4().hex[:6]
    for k, v in dict(
        url=api_url,
        write_path="/notes",
        query="q",
        user="principal",
        thread="space",
        count="n",
        results="data.hits",
        key="uid",
        text="entry.note",
        result_user="owner",
        result_thread="room",
        content="line",
        receipt="receipt.value",
    ).items():
        page.locator(f"#fields input[name={k}]").fill(v)
    page.click("#connect")
    expect(page.locator("#route")).to_have_text("http/native")
    page.locator("#save summary").click()
    page.fill("#text", key + " poster black")
    page.click("#write button")
    expect(page.locator("#notice")).to_contain_text("接受")
    page.fill("#query", key)
    for mode in ["native", "cma"]:
        if mode == "cma":
            page.click("#hybrid")
        expect(page.locator("#route")).to_have_text("http/" + mode)
        page.click("#submit")
        expect(page.locator("#receipt")).to_contain_text("http/" + mode)
        assert "black" in page.inner_text("#evidence")
        print(page.viewport_size["width"], page.inner_text("#receipt"))
    assert sum(key in r["entry"]["note"] for r in Notes.rows) == 1


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Notes) as server:
        api_url = f"http://127.0.0.1:{server.server_port}/find"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            verify_studio.exercise = exercise
            verify_studio.main()
        finally:
            server.shutdown()
