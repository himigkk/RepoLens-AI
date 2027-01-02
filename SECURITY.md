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

## Change Guard v0.3

Change comparison is an explicit, read-only operation: two screened snapshots, working folder, two folders or public pinned GitHub archives. Public PR comparison requests public metadata/merge base and the exact head archive; optional check-run results are exact-head metadata. Fixed GitHub API and codeload hosts, no credentials or redirects, bounded responses. The comparison never executes Git, repository dependencies, tests, scripts, AI prompts or repository code, and does not create a new persistent index. Native parsing and comparison run in a fixed isolated RepoLens worker with a wall-clock budget; this is not a sandbox for running repository code.

Only already screened source excerpts are displayed; before-only files may have become excluded and their old source is not copied into a line diff. JUnit reports (max 1 MiB, 5000 cases) are parsed in the browser, no upload, no DTD or entities, no failure messages in exports. Review passports contain relative locations and diagnostics, not raw snippets, absolute paths or model prompts; inspect before sharing. Static candidate results are advisory, not a safety guarantee or merge approval.

## Crash Lens v0.4

Raw traceback/stack text is held only in the current browser component; it is not saved to localStorage, the database, or sent to the server/model. The browser parser is limited to 64,000 characters, 2,048 characters per line and 50 recognized frames. Unknown, unsupported, ambiguous and out-of-range frames may be omitted and are counted. Only selected screened relative paths, bounded line numbers, frame index, runtime family, match label and snapshot metadata are sent to the local API. The API rejects unknown fields, oversized bodies (64 KiB, including chunked requests), and malformed inputs without echoing rejected raw data. Trace-derived locations are exact keys in the screened snapshot, never filesystem paths to open. Prepare/analyze fingerprint and revision checks reject stale selections; the fixed isolated comparison worker is reused.

Crash Lens has no network or code-execution capability, no test-runner or auto-fix. It cannot verify trace provenance, runtime causality, or test success. Exported reports contain metadata only; review relative file/symbol names before sharing. User-attached JUnit counts are not independently verified. An opt-in developer benchmark explicitly runs only SHA-256-verified bundled synthetic fixtures copied to fresh temporary directories; it is separate from application operation and cannot accept repo commands or paths from a trace.

## Additional v0.4 audit safeguards

The Crash Lens prepare token also binds the canonical screened exclusion
manifest, not only the accepted source fingerprint and exclusion count.
Path-derived untrusted identifiers use bounded numeric IDs and reject
bidirectional/line-separator controls. A weak basename or Windows case-insensitive
match never becomes an automatic selected source location; competing suffixes
remain manual. Empty selections do not launch the comparison worker.
The comparison gate was tested with simultaneous requests and recovery.
Graph witnesses for paths missing from the opposite screened snapshot
withhold source excerpts because a missing file may have become excluded.
See [the audit report](docs/AUDIT_v040.md).

## Review Gate v0.5

Count-only gate exports omit file paths, names, source, fingerprints and raw diagnostics. Counts can still reveal characteristics of a repository. The CLI does not run other code and never approves merges. Use a separately trusted installation when analyzing untrusted changes, and keep CI permissions and secrets appropriately restricted. Public API quota failures are reported without raw response contents or automatic retries.

## Architecture Atlas v0.6

Atlas reads only a screened indexed revision (or an explicitly selected local folder via CLI) in a fixed bounded worker. It neither executes repositories nor consults live source paths when mapping an index. Reports remain in browser RAM for the current revision; source witnesses revalidate that revision. Exported relative paths, counts and fingerprints can be sensitive; raw source excerpts are omitted. No automatic sharing.

New v0.6 imports reject Unicode bidirectional path controls, line separators and control characters that could spoof displayed source locations, and exclusion reports mask those characters. Atlas omits such labels from a legacy stored index without changing its files. Existing indices are not silently migrated; reindex to apply the updated path policy across the workspace.
