"""Offline author exercise using a clean agmem checkout supplied by the operator."""

import argparse
import hashlib
import subprocess
import tempfile
from pathlib import Path

from cma import bridge
from cma.provision import AGMEM_REV
from cma.studio import Studio


def snapshot(folder):
    return {
        path.relative_to(folder): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in folder.rglob("*.py")
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("checkout", type=Path)
    root = parser.parse_args().checkout.resolve()

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root).decode().strip()

    if git("rev-parse", "HEAD") != AGMEM_REV or git(
        "status", "--porcelain", "--", "memvcs"
    ):
        parser.error("Expected clean agmem commit " + AGMEM_REV)
    sdk = Path(bridge.__file__).parent
    package = root / "memvcs"
    original = (snapshot(sdk), snapshot(package))
    with tempfile.TemporaryDirectory() as d:
        b = bridge.Bridge(d, "folio")
        b.init([package])
        # Reuse the reviewed proposal, submitted as an external editor would.
        proposal = (sdk / "_agmem_bridge.py").read_bytes()
        edit = f"""from pathlib import Path
assert not Path('/data').exists()
assert Path('/app/vendor/memvcs/core/repository.py').exists()
Path('adapter.py').write_bytes({proposal!r})"""
        b.edit(edit.encode())
        pin = b.verify()["sha256"]
        print(b.verify(pin))
        with Studio(d, user_id="alpha") as s:
            s.configure("folio", {})
            ids = [s.add("Cedar poster is black")["results"][0]["id"] for _ in range(2)]
            assert ids[0] == ids[1]
            assert [row["id"] for row in s.search("Cedar")["results"]] == ids[:1]
            s.select("folio/cma")
            assert "black" in s.search("Cedar")["context"]
            assert not s.search("Cedar", engine="cma/local")["results"]
        with Studio(d, user_id="alpha") as s:
            assert "black" in s.search("Cedar")["context"]
            s.disconnect("folio")
        for user, thread in [("beta", "default"), ("alpha", "other")]:
            with Studio(d, user_id=user, thread_id=thread) as s:
                s.configure("folio", {})
                assert not s.search("Cedar")["results"]
        result = b.disable(remove_code=True)
        assert not result["versions"] and result["retained_scopes"] == 3
        assert list(b.data.rglob("search_index.db"))
        with Studio(d) as s:
            assert "folio" not in s.cards
    assert original == (snapshot(sdk), snapshot(package))
    print("Unofficial provider passed. SDK and upstream Python files unchanged.")


if __name__ == "__main__":
    main()
