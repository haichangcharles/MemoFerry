"""No dependencies beyond the basic SDK. A client can change its route per search."""

from cma import Memory, MemoryRouter, Route

with Memory(":memory:") as m:
    router = MemoryRouter(
        {"local/default": m, "team/read": Route(m, writable=False)},
        default="local/default",
    )
    app = router.bind(user_id="alice", thread_id="poster", write=True)
    print(app.catalog())
    app.add("Atlas poster color is black")
    hit = app.search("Atlas", engine="team/read")
    assert "black" in hit["context"]
    print(hit["context"], hit["routing"])
    print(app.usage())
