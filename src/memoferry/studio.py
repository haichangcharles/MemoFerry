"""Start the packaged local workbench in the current project."""

from hashlib import sha256
from pathlib import Path


def project_root(cwd):
    cwd = cwd.resolve()
    for parent in (cwd, *cwd.parents):
        if (parent / ".git").exists():
            return parent
    return cwd


def defaults(args):
    if args.project is None:
        cwd = Path.cwd().resolve()
        # A launch from the home directory can use the project picker.
        if cwd != Path.home().resolve() and cwd != cwd.parent:
            args.project = project_root(cwd)
    else:
        args.project = args.project.expanduser().resolve()
    if args.root is None:
        base = Path.home() / ".opencma"
        if args.project is None:
            args.root = str(base)
        else:
            # Never leak another project's default scope into this project.
            key = sha256(str(args.project).encode("utf8")).hexdigest()[:24]
            args.root = str(base / "projects" / key)
    if args.project is not None:
        path = Path(args.root).expanduser().resolve()
        if path.is_relative_to(args.project):
            raise SystemExit(
                "Choose --root outside the project directory to keep memory and grants private."
            )


def main(argv=None):
    from cma.pdk import main as provider

    return provider(["studio", *(argv or [])], prog="memoferry", studio_defaults=defaults)
