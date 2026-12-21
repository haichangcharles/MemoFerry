# Storage and persistent vectors

SQLite stays the zero-service default. The optional PostgreSQL provider uses psycopg 3, native relational tables and transactional row updates. Select a dedicated schema in a trusted database. The initial connection requires schema and function creation rights. Do not share schema write access with untrusted roles. The provider serializes SDK transactions per schema with a PostgreSQL advisory lock, including expiry on reads. This favors deterministic snapshots at moderate scale. It does not implement pooling or high-throughput ingestion. PostgreSQL uses token overlap for lexical ranking. SQLite uses FTS5 when available. Retrieval rankings across backends may differ.

```bash
python -m pip install '.[postgres,vectors,local]'
```

```python
from cma import Memory, PostgresStorage
from cma.providers import embedding_model

with Memory("local.db", embeddings=embedding_model("local"),
            vector_index="local-char-v1-512", semantic_window=128) as m:
    m.upsert("poster black", key="poster", user_id="a")
    print(m.search("poster", user_id="a")["context"])
```

For PostgreSQL use PostgresStorage(dsn, schema="opencma") as the first argument. Read the DSN from private configuration. For persistent similarity on PostgreSQL, have the database operator install pgvector into public. SQLite uses sqlite-vec and requires a Python build that supports loading extensions. Loading is enabled only while installing the trusted extension on the SDK connection. Keep vectors disabled on unsupported builds.

Persistent mode stores one embedding per revision and index name on first use. Choose a fresh index name whenever model, preprocessing or dimension changes. Exact cosine distance runs inside SQLite or PostgreSQL over an authorized candidate set, capped by semantic_window (default 64, maximum 512). This is a bounded scan, not a full-corpus ANN index. Revision and metadata filters run before embedding. Deleted source rows lose their vectors. Stale revisions can have stored vectors for historical reads. Vectors are sensitive. Protect database files and backups accordingly. rebuild_index() on a vector-enabled handle removes the selected index across all scopes and rebuilds the lexical index. Vectors refill on subsequent reads.

Read [schema and rollback rules](context-plan.md) before enabling a managed feature. Use scoped export/restore to move data into a new empty store. Use native PostgreSQL backup and restore for whole databases. Tests exercise a temporary PostgreSQL server with pgvector using the optional pgserver package. No external credentials or database are required for those tests.
