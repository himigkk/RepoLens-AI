# Architecture — Evidence Search

    React UI (browser)
        | HTTP loopback
    FastAPI (local project, preview, source, search and chat API)
        |                                 |
    Read-only importer                 Model adapters
    ignore + secret policy               |-- local Ollama
        |                                |-- local OpenAI-compatible server
    SQLite snapshot, FTS5,                 |
    source chunks, optional vectors <------+

A selected local directory or public GitHub archive is treated strictly as data. The importer prepares supported source files using explicit bounds and filters. Excluded file counts and reasons help review import outcomes. Known sensitive values are not intentionally stored or included in evidence. No filtering technique detects all secrets. See SECURITY.md.

The store maintains transactional project snapshots and source chunks with stable content-derived keys, paths and line ranges. Python AST definitions guide chunk boundaries when available; other supported file types use text chunks. A failed index transaction leaves the previous consistent snapshot intact. Files are not watched continuously. Reindex after changes; existing vectors are retained only for unchanged exact chunks and the associated model identity.

Text retrieval uses SQLite FTS5 (BM25). Semantic retrieval is optional: the user selects a dedicated local model and explicitly builds its index. A background operation sends only bounded, accepted snippets to the configured loopback server and caches normalized vectors locally. No mandatory external embedding provider. Retained vectors are tied to the project, chunk key and model configuration. Search considers model availability and cached state; a lexical fallback remains available. The semantic build is limited to 15,000 excerpts, 128 MiB of raw vectors per model and 256 MiB total raw vector data per project (up to three model configurations with eviction), and 30 minutes per build plus the current in-flight batch. Up to two jobs can build concurrently. Partial successful batches can be reused after a cancellation/time limit. The source index itself is limited to 60,000 chunks in addition to the file/text quotas. Reindexing atomically replaces source evidence and retains only exact matching cached vectors; a new semantic build is required to complete changed chunks.

Retrieved sources are numbered and separately returned as authoritative ranges for the snapshot used by the app. The UI can inspect the code; a user can choose evidence to provide to chat. Model output is untrusted prose, and validity of a numeric citation identifier does not prove a claim is true. When no evidence matches, the app must distinguish absence of evidence from proof of absence.

The backend is not an autonomous agent. There is no shell/command execution path for a chat model, and the original repository is never built or imported as executable modules. Browser origin and host guards and loopback endpoint restrictions are defense in depth: the local OS and the configured inference server remain trusted. The SQLite database is unencrypted. v0.2 uses a separate default database to avoid modifying old indices. If an old database is explicitly selected, migration clears old indexed source rows and flags projects for reindexing. Removal is not physical disk erasure.

The public v0.1.0 release remains available; this document describes v0.2.0.
