# Security policy

RepoLens AI v0.1.x is an early local-first release. Do not expose its API to LAN or internet. There is no multi-user authentication.

## Security model
- Original files are read-only; ZIP entries are read in memory, never extracted or executed.
- Known hidden, dependency, build and secret paths, symlinks, non-regular files and large files are skipped.
- Model endpoints must be loopback and redirects are disabled; model client ignores proxy environment variables.
- No tool calls, command execution or code writes are exposed to the model. Repository text is untrusted data.
- Browser origin and host guards reduce DNS rebinding and cross-origin access. Other processes running on the same machine remain trusted.
- SQLite snapshots contain repository text, are not encrypted, and logical deletion is not secure erase. Filename filters are not a complete secret scanner. Local concurrent file modifications can create race conditions; only index folders you trust to read.
- GitHub is the only intentional external network target at runtime. Installing packages and downloading models involve their respective upstream services.
- Model responses are rendered as text, not executed or trusted as authoritative.
- Do not use any local inference server that forwards prompts externally.

## Reporting
Before the project has a verified private reporting channel, retain details locally. Once the GitHub repository is published, use GitHub's private vulnerability reporting if enabled; do not post exploit details, raw credentials or confidential code in a public issue. Include versions, impact, minimal synthetic reproduction and mitigation if known.

Obvious cloud model identifiers ending in `:cloud` or `-cloud` are rejected. This is a safeguard, not verification of the model server's behavior. GitHub archive downloads may use the machine's configured HTTPS proxy; no indexed file is included in that request.
