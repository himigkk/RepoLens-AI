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

The v0.2.1 workspace builds on the same v0.2 index schema. Python declarations are parsed from the screened SQLite snapshot; query results are bounded and carry the snapshot revision. The source viewer renders at most 350 lines at a time and can jump to any indexed line. It does not read the live source path. Chat, file and export calls reject a requested stale revision. Earlier chat messages are not re-sent unless enabled.

The maintainer CLI uses the read-only, bounded importer and the same deterministic AST review summary as the GUI. It does not create an index, call a model or execute analyzed code. Both review and evidence exports omit raw snippets and excluded paths. UI language strings are separate from source and model output. Default-port discovery is user-initiated and probes two fixed model-list endpoints, not arbitrary services or external hosts.

The public v0.1.0 and v0.2.0 releases remain available.

## Change Guard v0.3

The comparison endpoint and model-free impact CLI share a pure screened-source graph and comparison engine. Inputs are existing revision-checked SQLite snapshots, transient screened local folders, or pinned public GitHub archives. Python AST and Tree-sitter JavaScript/TypeScript parse text only. Declarations and distinct before/after reverse-reference graphs support bounded potential-impact paths; unresolved and dynamic links remain explicit. No Git subprocess, repository code execution, model calls, index writes or PR posting is involved. A spawned RepoLens-only worker isolates static parser failures and enforces a 35-second analysis budget. See [Change Guard](CHANGE_GUARD.md) for precise caveats and resource limits.

## Crash Lens v0.4

The browser-only parser (`frontend/src/crashTrace.ts`) derives candidate relative paths from a screened inventory. It sends no raw trace, absolute input path or free-form message; unresolved frames are counted. The `/api/crash-lens/prepare` endpoint returns only the eligible relative inventory and a token tied to exact snapshot fingerprints/revisions and selection. `analyze` validates ordered frame numbers, exact indexed paths, languages and line bounds, rejects stale prepared keys, and calls the existing isolated Change Guard comparison if a baseline is selected. Correlation is read-only and links only after-side nodes and candidate test paths relevant to the selected locations. The result is bounded; the metadata passport excludes source excerpts and snapshot labels. No graph/trace is persisted or sent to inference services. The same baseline/locations are required to compare candidate counts, and old trace provenance remains unverified.

## Review Gate (v0.5)

The comparison worker classifies newly rejected syntax, unknown changed paths, exclusion-scope differences and current candidate tests. A small pure policy evaluator produces standard and strict count-only reports from the same captured comparison. The API returns both profiles; the UI selects a profile without additional scans. The separate CLI uses the same evaluator on prepared local folders. Nothing is written to the index and no runtime or merge approval is implied.

## Architecture Atlas (v0.6)

An explicit local atlas request captures the immutable screened SQLite snapshot and shares the bounded isolated analysis gate with Change Guard and Crash Lens. CodeGraph edges are aggregated by distinct source/target file; iterative strongly-connected-components analysis considers only resolved internal import references between parsed files. Full counts survive the display cap; bounded source-line witnesses carry static/candidate labels. The UI keeps only one exact-revision report in memory and clears it on a project or revision change. No repository code, network or model calls are needed for Atlas.
