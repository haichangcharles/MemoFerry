"""First-run bootstrap for the checked-out version. No changes to global packages."""

import hashlib
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path


def main():
    if sys.version_info < (3, 10):
        raise SystemExit("Python 3.10+ required. Use Python 3.12+ for MemCog.")
    root = Path(__file__).resolve().parent
    target = root / ".venv-studio"
    python = target / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    digest = hashlib.sha256(sys.version.encode())
    for path in [
        root / "pyproject.toml",
        *sorted((root / "src" / "cma").glob("*")),
        root / "src" / "memoferry" / "__init__.py",
    ]:
        if path.is_file():
            digest.update(path.name.encode())
            digest.update(path.read_bytes())
    marker = target / ".opencma-version"
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")
    }
    if (
        not python.exists()
        or not marker.exists()
        or marker.read_text() != digest.hexdigest()
    ):
        print("Preparing MemoFerry Studio…", flush=True)
        uv = shutil.which("uv")
        if not python.exists():
            venv.create(target, with_pip=not uv)
        pip = (
            [uv, "pip", "install", "--python", str(python)]
            if uv
            else [str(python), "-I", "-m", "pip", "install"]
        )
        subprocess.run([*pip, ".[studio]"], cwd=root, env=env, check=True)
        marker.write_text(digest.hexdigest())
    os.execve(
        python, [str(python), "-I", "-m", "cma.pdk", "studio", *sys.argv[1:]], env
    )


if __name__ == "__main__":
    main()
