# ADR-0003: Embeddings stored in SQLite, cosine search in NumPy

Status: accepted

**Decision.** Store float32 embeddings as BLOBs; load active ones into a normalized matrix (cached, invalidated on
change) and use brute-force cosine similarity.
**Why.** 10–20k chunks × 768 dims ≈ 60 MB: brute force is milliseconds. Avoids a second store (LanceDB/Qdrant) and
its packaging cost. Revisit above ~200k chunks. Vectors are optional: retrieval works without them.
