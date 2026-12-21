"""Run after installing the SDK and ./examples/engine_plugin."""

from importlib.metadata import version

from cma import Memory, load_component, load_engine

pins = dict(distribution="opencma-example-engine", version="0.1.0")
engine = load_engine("hybrid", revision="example.1", **pins)
stage = load_component(
    "rank-bm25-plus", kind="retriever", revision=version("rank-bm25"), **pins
)
assert engine.retriever is stage
scope = dict(user_id="demo", thread_id="poster")
with Memory(":memory:", engines=[engine]) as m:
    m.upsert("poster color red", key="color", **scope)
    m.upsert("poster color black", key="color", **scope)
    before = m.export(**scope)
    comparison = m.compare_engines("poster color", engines=["cma", "hybrid"], **scope)
    for name, run in comparison.items():
        context = run["result"]["context"]
        assert "black" in context and "red" not in context
        print(name, context, run["manifest"]["stages"])
    m.set_engine("hybrid")
    assert m.search("poster color", **scope)["policy"] == "ordered"
    m.set_engine("cma")
    assert m.search("poster color", **scope)["policy"] == "r33"
    assert m.export(**scope) == before
