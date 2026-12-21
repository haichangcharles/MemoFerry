"""A fixed example of the boundary. The application supplies the authorized scopes."""

from cma import Memory

scope = dict(user_id="alice", thread_id="poster_design")
auth = dict(user_id="alice", allowed_threads=["poster_design", "NVIDIA_research"])
plan = {
    "operations": [
        {"action": "RESUME_THREAD", "thread": "poster_design"},
        {"action": "SUPERSEDE", "key": "poster.color", "value": "black"},
        {"action": "INVALIDATE_DEPENDENTS", "source": "poster.color.v1"},
        {"action": "CREATE_THREAD", "topic": "NVIDIA_research"},
        {"action": "DEACTIVATE_THREAD", "thread": "poster_design"},
    ]
}

if __name__ == "__main__":
    with Memory(":memory:") as m:
        m.upsert("red", key="poster.color", **scope)
        m.add({"role": "assistant", "content": "red design"}, **scope)
        preview = m.preview_plan(plan, **auth)
        receipt = m.apply_plan(preview["plan"], token=preview["token"], **auth)
        print(receipt["results"])
        assert not m.search("poster", **scope)["context"]
        assert m.graph(user_id="alice", thread_id="NVIDIA_research")["active"]
        assert m.export(**scope)["records"][-1]["memory"] == "black"
