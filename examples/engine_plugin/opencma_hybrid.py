"""Third-party distribution example, installed separately from the core package."""

from cma import EngineSpec
from cma.components import bm25_retriever, fuzzy_reranker, ordered_compiler

RETRIEVER = bm25_retriever()
ENGINE = EngineSpec(
    "hybrid",
    "example.1",
    retriever=RETRIEVER,
    reranker=fuzzy_reranker(),
    compiler=ordered_compiler(),
)
