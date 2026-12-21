"""Fetch only the reviewed MemCog source revision. No install scripts or arbitrary Git URLs."""

import os
import subprocess
import tempfile
from pathlib import Path

from .backends import PINS

ORIGIN = "https://github.com/WeAgentAI/MemCog.git"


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
        git("remote", "add", "origin", ORIGIN)
        git("sparse-checkout", "set", "--cone", "src")
        git(
            "fetch",
            "--no-tags",
            "--depth=1",
            "--filter=blob:none",
            "origin",
            PINS["memcog"],
        )
        git("checkout", "-q", "--detach", PINS["memcog"])
        if git("rev-parse", "HEAD").decode() != PINS["memcog"] or git(
            "status", "--porcelain", "--", "src"
        ):
            raise ValueError("Unable to verify the source tree")
        path.rename(destination)
    return destination
