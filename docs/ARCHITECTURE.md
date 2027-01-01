# Architecture

```text
React UI (browser)
    | HTTP loopback
FastAPI (read-only project API)
    |                    |
Indexer                  Model adapter (loopback only)
    |                    |-- Ollama /api/chat
SQLite (projects,        |-- OpenAI /v1/chat/completions
 files, FTS5 chunks)
```

The indexer traverses a selected local directory or reads GitHub's default-branch archive in memory. Filters and quotas reduce exposure to unsupported content. No project package install, build, hook or interpreter is called. A transaction writes files and overlapping line chunks; a failed reindex rolls back to the old snapshot. SQLite full-text BM25 searches paths and code. Query terms are sanitized before use. Results are limited and numbered; inventory and retrieved excerpts form a bounded prompt. The API returns authoritative retrieval metadata separately from model output. A citation in generated prose is not proof; click evidence to inspect.

The overview uses deterministic counts and Python's AST parser, not model inference. The client stores theme and local model settings in browser localStorage. Chat turns are kept only in the current UI session and cleared on project change. Removing a project deletes its logical index records, not original files.

Boundaries: host/origin restrictions, no remote model endpoint, data-only code, no tools for the model. Local OS processes and the configured model server are trusted. No repository secrets should be manually shared externally.
