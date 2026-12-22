"""Verify the installed console command from a disposable real Git project."""
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import urllib.request


def main():
    with tempfile.TemporaryDirectory(prefix="memoferry-onboarding-") as d:
        home = Path(d) / "home"
        home.mkdir()
        project = home / "project"
        project.mkdir()
        subprocess.run(["git", "init", "-qb", "main", str(project)], check=True)
        nested = project / "src"
        nested.mkdir()
        env = dict(os.environ, HOME=str(home), OPENCMA_STUDIO_TOKEN=secrets.token_urlsafe(32))
        for _ in range(2):
            server = subprocess.Popen(
                [sys.executable, "-I", "-m", "memoferry", "studio", "--no-browser"],
                cwd=nested, env=env, text=True, stdout=subprocess.PIPE,
            )
            try:
                line = server.stdout.readline()
                assert line.startswith("MemoFerry Studio http://127.0.0.1:"), line
                url = line.split()[-1]
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                import time
                for attempt in range(100):
                    try:
                        with opener.open(url, timeout=1) as response:
                            assert "MemoFerry" in response.read().decode()
                        break
                    except OSError:
                        if server.poll() is not None or attempt == 99:
                            raise
                        time.sleep(0.1)
                roots = list((home / ".opencma/projects").iterdir())
                assert len(roots) == 1 and roots[0].is_dir()
                assert not any(p.name.startswith(".opencma") for p in project.iterdir())
            finally:
                server.terminate()
                server.wait(timeout=20)
        print("Fresh installed entry point, nested Git discovery and persistent project root passed")


if __name__ == "__main__":
    main()
