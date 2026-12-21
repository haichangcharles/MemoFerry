# Deployment and release checks

## Local UI and API

Follow [service setup](service.md) to create an access file owned by your user. Back up existing databases before enabling managed features. The minimal SDK does not start a service.

## Docker Compose

Use a private grants file outside the checkout, a non-root user, Docker Engine and Compose v2. The service listens on host loopback. The build argument matches the container UID to the grants file owner on Linux. Choose a free non-root UID in the base image. Keep the same UID for the lifetime of the data volume.

```bash
export OPENCMA_ACCESS_FILE="$HOME/.cma/grants.json"
export OPENCMA_UID="$(id -u)"
docker compose config --quiet
docker compose up --build -d --wait
curl --fail http://127.0.0.1:8765/health
docker compose down
```

The named volume stores the database. The grants file mounts read-only. Compose down leaves the named volume intact. For upgrades, stop writes and back up the database or volume. Verify the image, read/write operation and authorization on a disposable copy before switching. The image contains the server extra and local SQLite only. Other hosts can install optional providers from the Python distribution.

## Build and check locally

```bash
python -m pip install build twine
python -m build
python -m twine check --strict dist/*
python -m venv .venv-test
.venv-test/bin/python -m pip install dist/*.whl
.venv-test/bin/python examples/quickstart.py
.venv-test/bin/python -m unittest discover -s tests
.venv-test/bin/python -m pip install ./examples/reader_plugin ./examples/writer_plugin
.venv-test/bin/python examples/verify_reader.py
.venv-test/bin/python examples/verify_writer.py
.venv-test/bin/python examples/context_plan.py
```

Use a clean checkout and Python 3.12 for the full integration suite. An optional temporary PostgreSQL test requires a compatible Linux host, psycopg, pgserver and a non-root account. The UI smoke test uses Playwright. For a cross-version replay, install the earlier distribution in a separate environment and run examples/verify_upgrade.py with its Python path. This checks ordinary records. Managed schema 4 deliberately blocks legacy readers.

## Package registry

Release artifacts and SHA-256 hashes are distributed through GitHub. CI only validates them. Registry publication is separate and irreversible for a given version. Verify control of the context-map-agent project name, licensing and release approval before using TestPyPI or PyPI. Keep registry credentials outside the source tree. Prefer [trusted publishing](https://docs.pypi.org/trusted-publishers/) and an explicitly approved release environment. No API token is bundled.
