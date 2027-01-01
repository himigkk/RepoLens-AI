# Security policy

RepoLens AI is an early local-first project, intended for a single trusted user on their own computer. Do not expose its API to LAN or internet; there is no multi-user authentication.

## v0.2.x indexing and disclosure policy

- Original files are read-only; ZIP entries are read in memory, never extracted or executed. No arbitrary tool, shell or code-execution interface is given to the model.
- Local and GitHub archive ingestion apply nested Git-style .gitignore and .repolensignore rules. The two policies are additive; mandatory hidden, dependency, build and known credential paths cannot be unignored. Skipped directories count as one excluded entry.
- Supported files are screened for common credential shapes, private key headers, credential-like assignments and connection-string literals. Detected files are omitted entirely; reports do not intentionally include matched values. False positives and missed secrets are possible. Ignore or exclude sensitive content explicitly irrespective of detection.
- The GUI previews the actual eligible paths and exclusions before confirmation; a preview key detects changes in the subsequently scanned snapshot. A direct API caller can import without preview for compatibility, but screening still applies.
- Indexing and preview do not themselves call inference servers. Building the optional embedding index is explicit; selected accepted source chunks are sent only to the configured same-machine endpoint. Embeddings are stored locally. Chat history is off by default in v0.2.1. If explicitly enabled, it may include earlier code snippets even if the current selection is narrower. Clear the conversation or disable history when necessary.
- Explicit model discovery checks only the fixed default loopback ports and model-list endpoints, without sending repository data. The presence of a model is not a capability or trust guarantee.
- Review CLI and exports contain relative source locations and diagnostics, not raw code or excluded paths. Inspect output before sharing. No GitHub posting is performed.
- Source and review requests can provide a snapshot revision; stale requests are rejected.
- Model endpoints must be loopback and known cloud model identifiers are rejected. Redirects are disabled, model requests ignore proxy environment configuration. A locally running model server could still forward requests elsewhere; do not configure such forwarding.
- Browser host/origin restrictions reduce cross-origin access and DNS rebinding risk. Other local processes with access to the port are trusted.
- The SQLite index holds source text and optional embeddings unencrypted. Removal, migration and compaction do not promise physical disk erasure, nor cleanup of backups. The default v0.2 database is separate from v0.1. If an old database is explicitly opened, its snapshots are invalidated for privacy and require a new scan. See docs/MIGRATION.md.
- Public GitHub archive download is intentional network access, and may use a configured local proxy. Installation and model-weight download are separate user-initiated network operations. Repository code never runs. Runtime does not depend on paid services.

## Reporting

Use a private vulnerability report channel when one is enabled. Until then, retain details locally rather than exposing exploit details, raw credentials or confidential code in a public issue. Include the RepoLens version, minimal synthetic reproduction, environment and possible impact.

The project is not a comprehensive vulnerability scanner or a security audit. An existing citation ID does not prove a model statement; verify against actual code.
