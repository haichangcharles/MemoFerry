"""Exercise two installed SDK versions on a temporary database in both directions."""

import json
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from tempfile import TemporaryDirectory

POLICIES = ("r26", "r29", "r30", "r31", "r32", "r33")
SCOPES = [
    dict(user_id=user, thread_id=thread)
    for user in ("alice", "bob")
    for thread in ("work", "home")
]


def exercise(action, db):
    from cma import Memory

    if action == "guard":
        try:
            with Memory(db):
                return {"rejected": False}
        except ValueError as exc:
            if "newer memory database" not in str(exc):
                raise
            return {"rejected": True}
    with Memory(db) as m:
        if action == "managed":
            m.add("temporary", key="managed", ttl=60, **SCOPES[0])
            return {"format": m.export(**SCOPES[0])["format"]}
        if action == "seed":
            for i, scope in enumerate(SCOPES):
                for color in ("red", "blue", "black"):
                    m.add(
                        f"poster color {color} {i}",
                        key="color",
                        metadata={"test": i},
                        **scope,
                    )
                    m.add(
                        {"role": "assistant", "content": f"poster draft {color} {i}"},
                        **scope,
                    )
                m.add("会议周五举行", key="day", **scope)
                gone = m.add("discard this", **scope)["results"][0]
                m.delete(gone["id"], **scope)
        elif action == "write":
            for scope in SCOPES:
                m.upsert(
                    "poster color green", key="color", expected_revision=3, **scope
                )
                m.import_mem0(
                    [dict(id="item", user_id=scope["user_id"], memory="book tickets")],
                    **scope,
                )
        elif action != "read":
            raise ValueError(action)
        exports, views = [], []
        for scope in SCOPES:
            data = m.export(**scope)
            exports.append(data)
            for policy in POLICIES:
                m.set_policy(policy)
                for query, options in [
                    ("poster", {}),
                    ("poster", {"key": "color", "version": "previous"}),
                    ("poster", {"version": "original"}),
                    ("poster", {"as_of": data["records"][1]["seq"]}),
                    ("poster", {"budget": 8}),
                    ("会议", {}),
                    ("discard", {}),
                    ("tickets", {}),
                ]:
                    views.append(m.search(query, **scope, **options))
        try:
            sdk = version("memoferry")
        except PackageNotFoundError:
            sdk = version("context-map-agent")
        return dict(sdk=sdk, exports=exports, views=views)


def verify(old_python):
    with TemporaryDirectory() as tmp:

        def run(python, action):
            command = [
                python,
                "-I",
                str(Path(__file__).resolve()),
                "--worker",
                action,
                str(Path(tmp) / "test.db"),
            ]
            return json.loads(subprocess.check_output(command))

        old = run(old_python, "seed")
        new = run(sys.executable, "read")
        if old["sdk"] == new["sdk"]:
            raise ValueError("Install different SDK versions in separate environments")
        if any(old[k] != new[k] for k in ("exports", "views")):
            raise RuntimeError("Upgrade changed scoped history or reader output")
        written = run(sys.executable, "write")
        rollback = run(old_python, "read")
        if any(written[k] != rollback[k] for k in ("exports", "views")):
            raise RuntimeError("Rollback changed scoped history or reader output")
        guarded = None
        if old["sdk"].startswith(("0.18.", "0.19.")):
            if run(sys.executable, "managed")["format"] != "cma.history.v2":
                raise RuntimeError("Missing managed export")
            guarded = run(old_python, "guard")["rejected"]
            if not guarded:
                raise RuntimeError("Old store ignored managed lifecycle")
        return dict(
            managed_downgrade_blocked=guarded,
            old=old["sdk"],
            new=new["sdk"],
            scopes=len(SCOPES),
            policies=list(POLICIES),
            exact_upgrade=len(old["views"]),
            exact_rollback=len(rollback["views"]),
        )


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--worker":
        print(json.dumps(exercise(sys.argv[2], sys.argv[3])))
    elif len(sys.argv) == 2:
        print(json.dumps(verify(sys.argv[1])))
    else:
        sys.exit("Usage: python examples/verify_upgrade.py /path/to/old/python")
