"""Fetch only reviewed source revisions. No install scripts or arbitrary Git URLs."""

import os
import subprocess
import tempfile
from pathlib import Path

from .backends import PINS

ORIGIN = "https://github.com/WeAgentAI/MemCog.git"
AGMEM_ORIGIN = "https://github.com/vivek-tiwari-vt/agmem.git"
AGMEM_REV = "473becb938a9f800ea632aa3ee8584876fd5e471"
AGMEM_PIN = "e9893eb0b1531e7d85f03c7b5f09f875425ff756f48ee24ffa812e17611f81a5"


def memcog_path(root):
    return Path(root) / "sources" / ("MemCog-" + PINS["memcog"])


def install_memcog(root):
    destination = memcog_path(root)
    if destination.exists():
        return destination
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as work:
        path = Path(work) / "package"
        path.mkdir()

        _checkout(path, ORIGIN, PINS["memcog"], "src")
        path.rename(destination)
    return destination


def _checkout(path, origin, revision, package):
    def git(*args):
        return subprocess.run(
            [
                "git",
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "protocol.file.allow=never",
                *args,
            ],
            cwd=path,
            check=True,
            capture_output=True,
            timeout=120,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        ).stdout.strip()

    git("init", "-q")
    git("remote", "add", "origin", origin)
    git(
        "sparse-checkout",
        "set",
        "--cone",
        *([package] if isinstance(package, str) else package),
    )
    git(
        "fetch",
        "--no-tags",
        "--depth=1",
        "--filter=blob:none",
        "origin",
        revision,
    )
    git("checkout", "-q", "--detach", revision)
    if git("rev-parse", "HEAD").decode() != revision or git(
        "status",
        "--porcelain",
        "--",
        *([package] if isinstance(package, str) else package),
    ):
        raise ValueError("Unable to verify the source tree")


def install_agmem(root):
    """A reviewed combined digest covers the adapter and the exact vendor bytes."""
    from .bridge import Bridge, available

    if not available():
        raise RuntimeError("Linux isolation required")
    bridge = Bridge(root, "agmem")
    if bridge.active() is not None:
        raise ValueError("Active bridge already exists")
    if not bridge.home.exists():
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)
            _checkout(path, AGMEM_ORIGIN, AGMEM_REV, "memvcs")
            bridge.init(
                [path / "memvcs"],
                adapter=Path(__file__).with_name("_agmem_bridge.py").read_bytes(),
            )
    bridge.verify(AGMEM_PIN)
    return bridge
