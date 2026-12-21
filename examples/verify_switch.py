"""Exercise a JSON config, scoped endpoint, native/managed switching and evaluation."""

import json
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory

from gateway_demo import loopback

from cma import OpenCMAMemory, RouterClient, leaderboard
from cma.gateway import create_gateway


def main():
    with TemporaryDirectory() as tmp:
        config = json.loads(Path(__file__).with_name("engine_config.json").read_text())
        for provider, field in [("otter", "path"), ("cma", "storage")]:
            options = config["providers"][provider]
            options[field] = str(Path(tmp) / options[field])
        token = secrets.token_urlsafe(32)
        with (
            OpenCMAMemory.from_config(config, user_id="demo") as hub,
            loopback(create_gateway({token: hub})) as url,
        ):
            with RouterClient(url, token=token, engine="otter/native") as app:
                app.add("Atlas poster red")
                app.add("Atlas poster black")
                app.add("Orbit cover green")
                hit = app.search("Atlas", engine="auto")
                assert hit["routing"]["engine"] == "otter/cma"
                assert len(hit["routing"]["attempts"]) == 1
                print("Selected", hit["routing"]["engine"])
                cases = [
                    dict(
                        id="revision",
                        query="Atlas",
                        required=["black"],
                        forbidden=["red"],
                    ),
                    dict(id="independent", query="Orbit", required=["green"]),
                ]
                results = leaderboard(app, cases, engines=["otter/native", "otter/cma"])
                assert all(
                    row["failures"] == 0 and row["cases"] == 2
                    for row in results["results"]
                )
                print(json.dumps(results))


if __name__ == "__main__":
    main()
