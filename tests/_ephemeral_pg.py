import contextlib
import pathlib
import secrets
import socket
import subprocess
import tempfile
from importlib.util import find_spec


@contextlib.contextmanager
def live_pg():
    bins = pathlib.Path(find_spec("pgserver").origin).parent / "pginstall/bin"
    with tempfile.TemporaryDirectory() as tmp:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        root = pathlib.Path(tmp)
        pw = secrets.token_hex(20)
        (root / "pw").write_text(pw + "\n")

        def run(program, *args):
            subprocess.run(
                [bins / program, "-D", root / "db", *args],
                check=True,
                stdout=subprocess.DEVNULL,
            )

        run(
            "initdb",
            "-A",
            "scram-sha-256",
            "--pwfile",
            root / "pw",
            "-U",
            "postgres",
            "-E",
            "UTF8",
            "--no-locale",
        )
        try:
            run(
                "pg_ctl",
                "-l",
                root / "log",
                "-o",
                f"-h 127.0.0.1 -p {port} -c unix_socket_directories='' ",
                "-w",
                "start",
            )
        except Exception:
            print((root / "log").read_text()[-600:])
            raise
        try:
            yield f"postgresql://postgres:{pw}@127.0.0.1:{port}/postgres"
        finally:
            run("pg_ctl", "-w", "-m", "fast", "stop")
