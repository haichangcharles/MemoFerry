"""Offline example. The database in this example is temporary."""

from pathlib import Path
from tempfile import TemporaryDirectory

from cma import Memory

scope = {"user_id": "alice", "thread_id": "poster"}
with TemporaryDirectory() as directory:
    db = Path(directory) / "demo.sqlite3"
    with Memory(db) as memory:
        first = memory.add("我想要一个红色的海报", **scope)["results"][0]
        update = memory.add("还是黑色更好", **scope)["results"][0]
        assert first["id"] == update["id"] and update["revision"] == 2
        memory.add("我想要一个蓝色的海报", user_id="alice", thread_id="draft")
    with Memory(db) as memory:
        current = memory.search("海报是什么颜色？", **scope)
        print("当前", current["context"])
        print("选择依据", memory.explain())
        assert "黑色" in current["context"] and "红色" not in current["context"]
        assert "蓝色" not in current["context"]
        previous = memory.search("最初的海报是什么颜色？", **scope)
        print("最初", previous["context"])
        assert "红色" in previous["context"] and "黑色" not in previous["context"]
        snapshot = memory.export(**scope)
        for policy in ("r26", "r33"):
            memory.set_policy(policy)
            print(policy, memory.messages("海报是什么颜色？", **scope))
        assert snapshot == memory.export(**scope)
    with Memory(":memory:") as restored:
        assert restored.restore(snapshot, **scope) == 2
        assert restored.export(**scope) == snapshot
