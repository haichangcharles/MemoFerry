"""Self-hosted plugin catalog. Publishing and discovery never import wheel contents."""

from __future__ import annotations

import configparser
import hashlib
import io
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from email.parser import BytesParser
from pathlib import Path

from .provider_api import BUILTINS, GROUP, _dist, provider_name

MAX_SIZE = 32 * 1024 * 1024


def _digest(value):
    if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{64}", value):
        raise ValueError("Supply an independently verified SHA-256 digest")
    return value


def _filename(value):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.+-]{1,210}\.whl", value):
        raise ValueError("Invalid wheel name")
    return value


def wheel_info(filename, raw):
    _filename(filename)
    if len(raw) > MAX_SIZE:
        raise ValueError("Wheel exceeds 32 MiB")
    with zipfile.ZipFile(io.BytesIO(raw)) as wheel:
        paths = wheel.namelist()
        if len(paths) != len(set(paths)) or any(
            path.startswith("/") or ".." in path.split("/") or "\\" in path
            for path in paths
        ):
            raise ValueError("Invalid wheel paths")
        meta = [p for p in paths if re.fullmatch(r"[^/]+\.dist-info/METADATA", p)]
        if len(meta) != 1:
            raise ValueError("Expected one distribution")

        def read(path):
            if path not in paths or wheel.getinfo(path).file_size > 256 * 1024:
                raise ValueError("Missing or oversized provider metadata")
            return wheel.read(path)

        pkg = BytesParser().parsebytes(read(meta[0]))
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.optionxform = str
        cfg.read_string(read(meta[0].rsplit("/", 1)[0] + "/entry_points.txt").decode())
        if GROUP not in cfg or len(cfg[GROUP]) != 1:
            raise ValueError("Publish one provider per wheel")
        name = provider_name(next(iter(cfg[GROUP])))
        fields = filename.split("-")
        if (
            name in BUILTINS
            or len(fields) < 5
            or not pkg["Name"]
            or not pkg["Version"]
            or _dist(pkg["Name"]) != _dist(fields[0])
            or pkg["Version"] != fields[1]
        ):
            raise ValueError("Invalid or reserved package identity")
        return dict(
            name=name,
            distribution=pkg["Name"],
            version=pkg["Version"],
            description=pkg.get("Summary", "")[:300],
            requires=pkg.get_all("Requires-Dist", []),
            filename=filename,
            sha256=hashlib.sha256(raw).hexdigest(),
        )


def _read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_SIZE:
        raise ValueError("Expected regular wheel up to 32 MiB")
    return path.read_bytes()


class Marketplace:
    """The catalog directory is controlled by the publisher. Clients see only wheels."""

    def __init__(self, directory):
        self.root = Path(directory).resolve()

    def publish(self, wheel):
        path = Path(wheel)
        raw = _read(path)
        info = wheel_info(path.name, raw)
        self.root.mkdir(parents=True, exist_ok=True)
        # One immutable file per wheel name. Never overwrite a reviewed version.
        dest = self.root / path.name
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            pending = Path(tmp) / "package"
            pending.write_bytes(raw)
            try:
                os.link(pending, dest)
            except FileExistsError:
                if _read(dest) != raw:
                    raise ValueError(
                        "Wheel name already published with different contents"
                    ) from None
        return info

    def search(self, query=""):
        items = [wheel_info(p.name, _read(p)) for p in sorted(self.root.glob("*.whl"))]
        return [
            v
            for v in items
            if query.casefold()
            in " ".join((v["name"], v["distribution"], v["description"])).casefold()
        ]

    def fetch(self, sha256):
        _digest(sha256)
        for path in self.root.glob("*.whl"):
            raw = _read(path)
            if hashlib.sha256(raw).hexdigest() == sha256:
                return wheel_info(path.name, raw), raw
        raise ValueError("Unknown wheel digest")


def install_wheel(name, version, sha256, filename, raw):
    """Explicit admin command. Recheck bytes, identity and installed dependencies."""
    if hashlib.sha256(raw).hexdigest() != _digest(sha256):
        raise ValueError("Wheel digest mismatch")
    info = wheel_info(filename, raw)
    if info["name"] != provider_name(name) or info["version"] != version:
        raise ValueError("Wheel identity mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / filename
        dest.write_bytes(raw)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "--isolated",
                "install",
                "--no-index",
                "--no-deps",
                "--disable-pip-version-check",
                str(dest),
            ],
            check=True,
        )
    subprocess.run([sys.executable, "-m", "pip", "check"], check=True)
    return info
