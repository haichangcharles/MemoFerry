"""Optional, local ranking stages. Install the ranking extra for both adapters."""

from importlib.metadata import version

from ._store import terms
from .engines import Component
from .readers import ReadDecision, ReaderSpec, ReadResult


def bm25_retriever():
    """BM25Plus scoring with CMA tokenization, zero delta and a positive-match cutoff."""
    from rank_bm25 import BM25Plus

    def retrieve(request):
        corpus = [terms((r.key or "") + " " + r.text) for r in request.records]
        query = terms(request.query)
        if not any(corpus) or not query:
            return ()
        scores = BM25Plus(corpus, delta=0).get_scores(query)
        hits = [(r.id, float(s)) for r, s in zip(request.records, scores) if s > 0]
        return tuple(sorted(hits, key=lambda pair: -pair[1]))

    return Component("retriever", "rank-bm25-plus", version("rank-bm25"), retrieve)


def fuzzy_reranker():
    """Rank the preceding stage's records by RapidFuzz WRatio. No query rewriting."""
    from rapidfuzz import fuzz

    def rerank(request):
        hits = [
            (r.id, float(fuzz.WRatio(request.query.casefold(), r.text.casefold())))
            for r in request.records
        ]
        return tuple(sorted(hits, key=lambda pair: -pair[1]))

    return Component("reranker", "rapidfuzz-wratio", version("rapidfuzz"), rerank)


def _pack(request):
    lines, ranked, decisions = [], [], []
    for i, r in enumerate(request.records):
        line = f"{r.role}: {r.text}"
        text = "\n".join([*lines, line])
        if request.count_tokens(text) <= request.budget:
            lines.append(line)
            ranked.append((r.id, 1.0 / (i + 1)))
            decisions.append(ReadDecision(r.id, "include", "fits"))
        else:
            decisions.append(ReadDecision(r.id, "exclude", "budget"))
    return ReadResult("\n".join(lines), tuple(ranked), "ordered", tuple(decisions))


def ordered_compiler():
    """Preserve supplied order, skip whole turns that do not fit. Scores are reciprocal ranks."""
    return ReaderSpec("ordered", "1", _pack, 1, requires=("text", "role", "id"))
