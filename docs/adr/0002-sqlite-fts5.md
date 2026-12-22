# ADR-0002: SQLite (WAL) + FTS5 as the only datastore

Status: accepted

**Decision.** All state lives in one SQLite file: provenance, chunks, FTS5 index, identifier index, specs, embeddings,
repairs. One connection per thread, WAL mode, writes serialized by an in-process lock.
**Why.** Zero services to install, portable, transactional, fast enough for ~15k procedures. A concurrency crash
found in testing (shared connection across threads) led to per-thread connections.
