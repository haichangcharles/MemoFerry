"""Exact cosine lookup on a bounded set of already eligible source revisions."""

import json
import math
import struct

from . import lifecycle as life


def enable(store):
    if getattr(store, "postgres", False):
        if not store.db.execute(
            "SELECT to_regtype('public.vector') IS NOT NULL"
        ).fetchone()[0]:
            raise ValueError("Install pgvector in public before selecting vector_index")
        return
    import sqlite_vec

    store.db.enable_load_extension(True)
    try:
        sqlite_vec.load(store.db)
    finally:
        store.db.enable_load_extension(False)


def _vector(values, pg):
    values = list(map(float, values))
    if (
        not values
        or len(values) > 16000
        or not all(math.isfinite(x) for x in values)
        or not any(values)
    ):
        raise ValueError("Expected a finite nonzero embedding")
    return (
        json.dumps(values) if pg else struct.pack(f"<{len(values)}f", *values)
    ), len(values)


def persistent(store, index, embeddings, query, rows, limit):
    if not rows:
        return []
    pg = getattr(store, "postgres", False)
    marks = ",".join("?" for _ in rows)
    seq = [r["seq"] for r in rows]
    with store.transaction() as db:
        cached = {
            r[0]
            for r in db.execute(
                f"SELECT seq FROM cma_vectors WHERE model=? AND seq IN ({marks})",
                (index, *seq),
            )
        }
    missing = [r for r in rows if r["seq"] not in cached]
    docs = embeddings.embed_documents([r["body"] for r in missing]) if missing else []
    value, dim = _vector(embeddings.embed_query(query), pg)
    if len(docs) != len(missing):
        raise ValueError("Embedding count mismatch")
    distance = (
        "CAST(vector AS public.vector) OPERATOR(public.<=>) CAST(? AS public.vector)"
        if pg
        else "vec_distance_cosine(vector,?)"
    )
    with store.transaction(True) as db:
        life.activate(db)
        for row, vec in zip(missing, docs):
            blob, k = _vector(vec, pg)
            if k != dim:
                raise ValueError("Embedding dimensions differ")
            # Concurrent deletes must not resurrect a derived vector.
            db.execute(
                """INSERT INTO cma_vectors(seq,model,vector)
                SELECT seq,?,? FROM versions WHERE seq=? AND mid=? AND rev=? ON CONFLICT DO NOTHING""",
                (index, blob, row["seq"], row["mid"], row["rev"]),
            )
        result = db.execute(
            f"""SELECT seq,{distance} AS distance FROM cma_vectors
                  WHERE model=? AND seq IN ({marks}) ORDER BY distance ASC,seq DESC LIMIT ?""",
            (value, index, *seq, limit),
        ).fetchall()
    ids = {r["seq"]: r["mid"] for r in rows}
    return [ids[r[0]] for r in result if r[1] is not None and r[1] < 1]
