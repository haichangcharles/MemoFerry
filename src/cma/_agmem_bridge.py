"""agmem 473becb. Use the upstream commit API and its FTS5 search index."""

from contextlib import closing
from hashlib import sha256
from pathlib import Path


def handle(request):
    from memvcs.core.repository import Repository
    from memvcs.core.search_index import SearchIndex

    root = Path("/data")
    repo = Repository(root)
    if not repo.is_valid_repo():
        if request["op"] == "search":
            return []
        repo = Repository.init(root)

    with closing(SearchIndex(repo.mem_dir)) as index:
        if request["op"] == "add":
            text = request["text"]
            # The upstream index deduplicates equal content. Match its identity semantics.
            path = (
                repo.current_dir
                / "semantic"
                / (sha256(text.encode()).hexdigest() + ".md")
            )
            path.write_text(text, encoding="utf8")
            repo.stage_directory()
            repo.commit("Store scoped note")
            index.index_file(path, text)
            return [{"id": path.stem}]

        query = request["query"].replace('"', '""')
        return [
            {
                "id": Path(row.path).stem,
                "memory": Path(row.path).read_text(encoding="utf8"),
            }
            for row in index.search_index(
                query, memory_type="semantic", limit=request["limit"]
            )
        ]
