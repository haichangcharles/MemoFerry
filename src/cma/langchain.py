"""Optional LangChain integration. Install context-map-agent[langchain]."""

from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import Field, PrivateAttr

from .client import Memory


class CMARetriever(BaseRetriever):
    """Expose a single bounded reader excerpt, never the revision archive."""

    _memory: Memory = PrivateAttr()
    _user_id: str = PrivateAttr()
    _thread_id: str = PrivateAttr()
    _where: dict | None = PrivateAttr()
    _policy: str | None = PrivateAttr()
    limit: int = Field(default=5, ge=1, le=128)

    def __init__(
        self,
        memory: Memory,
        *,
        user_id: str,
        thread_id: str = "default",
        where=None,
        policy=None,
        **options,
    ):
        super().__init__(**options)
        self._memory = memory
        self._user_id = user_id
        self._thread_id = thread_id
        self._where = None if where is None else dict(where)
        self._policy = policy

    def _get_relevant_documents(self, query: str, *, run_manager):
        view = self._memory.search(
            query,
            user_id=self._user_id,
            thread_id=self._thread_id,
            limit=self.limit,
            where=self._where,
            policy=self._policy,
        )
        if not view["context"]:
            return []
        return [
            Document(
                page_content=view["context"],
                metadata={k: view[k] for k in ("policy", "route", "token_count")},
            )
        ]


def hybrid(query, lexical, recent, embeddings, limit):
    """Fuse lexical and vector ranks over pre-authorized, version-filtered rows."""

    from langchain_core.vectorstores import InMemoryVectorStore

    if not recent:
        return lexical
    # The index lives for one query. Do not retain a second plaintext memory
    # archive or keep stale vectors when another writer updates the SQLite DB.
    index = InMemoryVectorStore(embeddings)
    index.add_documents([Document(id=r["mid"], page_content=r["body"]) for r in recent])
    matches = index.similarity_search_with_score(query, k=limit)
    dense = [doc.id for doc, score in matches if score > 0]
    return fuse(lexical, recent, dense, limit)


def fuse(lexical, recent, dense, limit):
    from collections import Counter

    by_id = {r["mid"]: r for r in [*lexical, *recent]}
    score = Counter()
    for ranking in ([r["mid"] for r in lexical], dense):
        for position, mid in enumerate(ranking, 1):
            score[mid] += 1 / (60 + position)
    return [by_id[k] for k, _ in score.most_common(limit)]


def memory_node(memory, *, user_id, thread_id="default", **options):
    """LangGraph node for a state containing query and context. Bind identity outside state."""

    def recall(state):
        result = memory.search(
            state["query"], user_id=user_id, thread_id=thread_id, **options
        )
        return {"context": result["context"]}

    return recall
