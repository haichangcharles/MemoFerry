"""Offline integration example. Explicit #thread and key=value syntax, no model."""

from dataclasses import replace

from cma import Component, Memory, ThreadRoute, load_engine, load_writer


def route(request):
    topic = request.text.splitlines()[0].removeprefix("#")
    view = next(t for t in request.threads if t.thread_id == topic)
    actions = []
    if not view.active:
        action = "CREATE_THREAD" if view.active is None else "RESUME_THREAD"
        actions.append(dict(action=action, thread=topic))
    for t in request.threads:
        if t.active and t.thread_id != topic:
            actions.append(dict(action="DEACTIVATE_THREAD", thread=t.thread_id))
    return ThreadRoute(topic, tuple(actions))


def extract(request):
    return tuple(request.text.splitlines()[1:])


def dependencies(request):
    actions = []
    for op in request.proposal.to_dict()["operations"]:
        if op["action"] == "SUPERSEDE":
            actions.append(
                dict(
                    action="INVALIDATE_DEPENDENTS",
                    thread=request.thread_id,
                    source=f"{op['key']}.v{op['expected_revision']}",
                )
            )
    # Our example treats the artwork as depending on the chosen color.
    added = {
        op.get("key")
        for op in request.proposal.to_dict()["operations"]
        if op["action"] == "PUT"
    }
    if {"color", "artwork"} <= added:
        actions.append(
            dict(
                action="LINK",
                thread=request.thread_id,
                source="color.v1",
                target="artwork.v1",
            )
        )
    return tuple(actions)


def reflect(request):
    # Only suggest retirement when explicit negative feedback identifies
    # exactly one version in a prior read and it is still current.
    events = {e["id"]: e["details"] for e in request.events}
    rating = next((v for v in events.values() if v["action"] == "feedback"), None)
    if not rating or rating["rating"] != -1:
        return ()
    prior = events.get(rating["target"], {})
    ids = prior.get("ranked_ids", [])
    if len(ids) != 1:
        return ()
    for r in request.threads[0].records:
        if r.id == ids[0] and r.revision == prior["revisions"][r.id]:
            return (
                dict(
                    action="DEACTIVATE",
                    thread=request.thread_id,
                    source=dict(id=r.id, revision=r.revision),
                    reason="negative_feedback",
                ),
            )
    return ()


def main():
    base = load_engine(
        "hybrid",
        distribution="opencma-example-engine",
        version="0.1.0",
        revision="example.1",
    )
    writer = load_writer(
        "example",
        distribution="opencma-example-writer",
        version="0.1.0",
        revision="example.1",
    )
    engine = replace(
        base,
        name="workflows",
        revision="example.1",
        writer=writer,
        thread_manager=Component("thread_manager", "explicit", "1", route),
        extractor=Component("extractor", "lines", "1", extract),
        graph_manager=Component("graph_manager", "artwork", "1", dependencies),
        reflector=Component("reflector", "review", "1", reflect),
    )
    scope = dict(user_id="alice", allowed_threads=["poster", "travel"])
    poster = dict(user_id="alice", thread_id="poster")
    with Memory(":memory:", engine=engine, record_reads=True) as m:
        for message in (
            "#poster\ncolor=poster red\nartwork=poster draft red",
            "#travel\ncity=Paris",
            "#poster\ncolor=poster black",
        ):
            preview = m.plan_turn(message, **scope)
            print([op["action"] for op in preview["results"]])
            # In this isolated demo all three messages are pre-approved.
            m.apply_plan(preview["plan"], token=preview["token"], **scope)
        context = m.search("poster", **poster)["context"]
        assert context == "user: poster black", context
        m.feedback(m.explain()["event_id"], -1, **poster)
        proposal = m.reflect(**poster)
        assert proposal["results"][0]["action"] == "DEACTIVATE"
        assert not proposal["applied"]
        assert m.search("poster", **poster)["context"] == context
        print(
            "Current", context, "Feedback proposal awaiting review", proposal["results"]
        )
        m.set_engine("cma")
        assert "black" in m.search("poster", **poster)["context"]
        assert (
            "red"
            in m.search("poster", key="color", version="previous", **poster)["context"]
        )


if __name__ == "__main__":
    main()
