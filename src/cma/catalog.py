"""Release-pinned or operator-approved offline provider packages for Studio."""

import hashlib
import importlib.util
import json
import re
import tempfile
import zipimport
from pathlib import Path

from .market import Marketplace, _digest, _filename, _read, wheel_info
from .provider_api import BUILTINS, ProviderRegistry, provider_name


def field(name, label, default="", *, secret=False, required=False):
    return {
        "name": name,
        "label": label,
        "default": default,
        "secret": secret,
        "required": required,
    }


def _validate(item):
    if not isinstance(item, dict) or set(item) != {
        "name",
        "title",
        "summary",
        "filename",
        "version",
        "sha256",
        "database",
        "fields",
    }:
        raise ValueError("Invalid catalog row")
    name = provider_name(item["name"])
    if (
        name in BUILTINS
        or name in ("http", "remote")
        or not re.fullmatch("[a-z][a-z0-9]{0,39}", name)
    ):
        raise ValueError("Reserved or unsupported studio provider")
    _digest(item["sha256"])
    _filename(item["filename"])
    if not all(
        isinstance(item[k], str) and 0 < len(item[k]) <= 300
        for k in ("title", "summary", "version")
    ):
        raise ValueError("Invalid provider text")
    fields = item["fields"]
    if not isinstance(fields, list) or len(fields) > 16:
        raise ValueError("Invalid form size")
    seen = {"client", "remote", "registry", "pin", "hybrid", "name"}
    for f in fields:
        if (
            not isinstance(f, dict)
            or set(f) != set(field("x", "x"))
            or not all(isinstance(f[k], str) for k in ("name", "label", "default"))
            or not all(type(f[k]) is bool for k in ("secret", "required"))
            or (f["secret"] and f["default"])
        ):
            raise ValueError("Invalid catalog field")
    for key in [f["name"] for f in fields] + (
        [item["database"]] if item["database"] is not None else []
    ):
        if not re.fullmatch("[a-z][a-z_0-9]{0,48}", key) or key in seen:
            raise ValueError("Invalid or duplicate factory option")
        seen.add(key)
    return name


def _bytes(path, item):
    raw = _read(path / item["filename"])
    if hashlib.sha256(raw).hexdigest() != item["sha256"]:
        raise ValueError("Wheel changed since review")
    info = wheel_info(item["filename"], raw)
    if not all(item[k] == info[k] for k in ("name", "version")):
        raise ValueError("Provider identity changed")
    return raw


def approve(directory, sha256, *, title=None, summary=None, database=None, fields=None):
    """Record an operator-reviewed hash. The browser cannot approve code."""
    root = Path(directory)
    info, _ = Marketplace(root).fetch(sha256)
    row = {k: info[k] for k in ("name", "filename", "version", "sha256")}
    row.update(
        title=title or info["name"],
        summary=summary or info["description"] or info["distribution"],
        database=database,
        fields=[] if fields is None else fields,
    )
    _validate(row)
    path = root / "catalog.json"
    data = (
        json.loads(path.read_text("utf8"))
        if path.exists()
        else {"format": "opencma.catalog.v1", "providers": []}
    )
    if data["format"] != "opencma.catalog.v1":
        raise ValueError("Unsupported catalog")
    data["providers"] = [i for i in data["providers"] if i["name"] != info["name"]] + [
        row
    ]
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        file = Path(tmp) / "catalog.json"
        file.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", "utf8")
        file.replace(path)
    return row


class Catalog:
    """No wheel code executes on discovery. Only load a chosen, reviewed package."""

    def __init__(self, directory=None):
        self.items = {}
        self.roots = {}
        for path in [Path(__file__).parent] + ([Path(directory)] if directory else []):
            data = json.loads((path / "catalog.json").read_text("utf8"))
            if data["format"] != "opencma.catalog.v1":
                raise ValueError("Unsupported catalog")
            for item in data["providers"]:
                name = _validate(item)
                if name in self.items:
                    raise ValueError("Catalog name collision")
                self.items[name] = item
                self.roots[name] = path

    def registry(self, name):
        # This is a trusted in-process extension, not a sandbox. Never add the
        # archive to sys.path or execute .pth files. Use just the verified bytes.
        item = self.items[name]
        raw = _bytes(self.roots[name], item)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / item["filename"]
            path.write_bytes(raw)
            loader = zipimport.zipimporter(str(path))
            spec = loader.find_spec("opencma_" + name)
            if spec is None or spec.submodule_search_locations is not None:
                raise ValueError("Studio requires a standalone opencma_NAME module")
            module = importlib.util.module_from_spec(spec)
            loader.exec_module(module)
            if module.PROVIDER.name != name:
                raise ValueError("Unexpected provider identity")
            return ProviderRegistry(discover=False).register(module.PROVIDER)
