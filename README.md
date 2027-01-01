# RepoLens AI

**Understand the code. Verify the answer. Keep it local.** · v0.2.1

[Русская документация](README.ru.md) · [Architecture](docs/ARCHITECTURE.md) · [Security](SECURITY.md) · [Migration](docs/MIGRATION.md) · [Roadmap](ROADMAP.md) · [Maintainer workflow](docs/MAINTAINERS.md) · [Try it & give feedback](docs/TESTER_GUIDE.md)

RepoLens AI is a local-first, open-source repository exploration workbench with FastAPI, SQLite FTS5, React, TypeScript and Tailwind CSS. Inspect evidence from your code before trusting an AI answer. No paid API or account is required by RepoLens.


![RepoLens AI verified demo workspace](docs/screenshots/evidence-chat.png)

*Actual local Qwen2.5-Coder-0.5B answer on the bundled demo with the linked source range. One verified example, not a guarantee of other answers.*

## What to try
- Import an absolute local folder or a public GitHub repository; review excluded files first.
- Open the built-in demo and see actual indexed evidence in one click, without an AI model.
- Explore the collapsible file tree, Python class/function finder, numbered source viewer, line navigation and copy controls. Ctrl/⌘+K focuses file search.
- Export a local Markdown static-review report or selected evidence references for PR/issue work. No automatic publishing, no raw source excerpts in these reports.
- Run a model-free, server-free local review from the command line.
- Search indexed code without a chat model. Optional semantic search uses a separately selected local embedding model; index progress and cancellation are visible.
- Ask a local language model about code, architecture, potential issues or documentation. Preview and select evidence, inspect exact source ranges, stream answers and flag unsupported citation IDs. Clickable citation IDs open the matching snapshot and line range; stale snapshots are rejected. The chat is held in the UI session, and sending earlier messages is off by default (opt in to include up to six).
- Download generated documentation as Markdown. Original repository code is never executed or modified.
- Switch between English/Russian UI and light/dark themes. Language, theme and last workspace view are remembered locally; source and chat history are not saved to browser storage. Some backend diagnostics and review exports remain English.

For details of verification and limitations, see [verification](docs/VERIFICATION.md).

## Quick start

Requirements: Python 3.11+ with SQLite FTS5. For source installations only, Node.js 20.19+ or 22+ and npm. A prebuilt release ZIP includes the UI but not an AI model.

1. Extract the archive, open its folder, and run:
   - Windows: double-click **start-windows.cmd**.
   - Linux/macOS: execute **sh start.sh**.
2. Open **http://127.0.0.1:8765** in your browser.
3. Click **Try sample project**. The first lexical search opens automatically (no LLM); click a result to inspect the exact indexed TaskFlow source.
4. Optionally import your own repository by copying its absolute folder path, then preview files and exclusions. Windows Explorer Copy as path quotes are accepted; the folder picker remains manual rather than opening a privileged filesystem browser.

The launcher first checks installed dependencies without querying a package index, and installs them only if necessary. A fresh installation can require internet access.

Manual Windows PowerShell:
    py -3 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe -m repolens

Manual Linux/macOS:
    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements.txt
    python -m repolens

If installing from source without frontend/dist/index.html, run **npm ci** followed by **npm run build** inside frontend before launching.

## Connect a chat model

Click **Detect local servers** to check only the default loopback ports for Ollama and LM Studio/OpenAI-compatible servers. This lists installed/loaded model IDs without sending repository code or prompts. Selecting an ID does not verify its chat/embedding capabilities; you can also enter a custom loopback port and test it manually.

You bring your own local model. For [Ollama](https://ollama.com/), start its local server and select Ollama in model settings. Default endpoint: http://127.0.0.1:11434. For example, an installed coding model can be qwen2.5-coder:7b, or the exact model ID of a Qwen model you already have.

For [LM Studio](https://lmstudio.ai/), load your model, activate its local server, choose OpenAI-compatible and use http://127.0.0.1:1234/v1 (or the configured local port). Discover available model IDs or enter the exact identifier. Neither chat nor embedding clients accept non-loopback endpoints or known cloud model identifiers. A local server itself must be trusted not to forward prompts externally.

## Model-free review for maintainers

After installing RepoLens dependencies (no UI build, SQLite database or server needed):

    python -m repolens review ./demo --format markdown
    python -m repolens review /absolute/path/to/checkout --format json
    python -m repolens review ./demo --fail-on error

This uses the same screened, read-only importer and Python AST heuristics as the GUI.
Output includes counts and relative file/line locations; raw excerpts, excluded paths
and prompts are omitted. Inspect diagnostics and included names before sharing.
The default exit code is 0 for a successfully completed report; opt into error or
warning thresholds for CI. A failed scan exits 2. See [the maintainer workflow](docs/MAINTAINERS.md).

## Optional semantic retrieval

A chat model generates text; an embedding model represents source code and a question as vectors. A lightweight local embedding model helps retrieve relevant evidence when the question uses different wording or language. It is not downloaded or started automatically by RepoLens.

- In Ollama, choose an installed supported embedding model such as qwen3-embedding:0.6b, if available in your local server, or use another model exposing /api/embed.
- With LM Studio or llama.cpp, load an embedding model such as Qwen3-Embedding-0.6B through the local OpenAI-compatible /v1/embeddings API. This may need a separate server or model instance from chat.
- Set the embedding provider, local endpoint and exact model in RepoLens. Explicitly build an index for the selected repository. Indexing may be CPU/GPU and disk intensive, particularly on the first run; lexical text search remains available.
- Inspect semantic results before selecting evidence for chat. Reindex files when code changes. Rebuilding an embedding index may be necessary if you change the model.

See [the research rationale](docs/BENCHMARK_CONTEXT.md) and [verification](docs/VERIFICATION.md) for the pilot and actual candidate results.

## Privacy and upgrade notes

RepoLens is read-only toward selected repositories, uses a local unencrypted SQLite snapshot and does not provide an arbitrary code execution interface to the model. Common sensitive paths and recognizable secrets are filtered; no pattern detector is complete. Review previews, and avoid importing anything you cannot share with your configured local server. GitHub download is the intentional external runtime network action; model endpoints are loopback-only.

If upgrading from v0.1.0, read [Migration](docs/MIGRATION.md): older snapshots have not received the v0.2 screening policy. Data deletion is not secure disk erasure. By default the index is stored at ~/.repolens-ai/index-v02.sqlite3, unless REPOLENS_DB specifies another path. The app binds to loopback and is intended for a single trusted user on that machine.

## Development and verification

    python -m pip install -r requirements.txt
    python -m unittest discover -s tests -v
    cd frontend
    npm ci
    npm run build

For optional browser verification, install requirements-dev.txt and Playwright's Chromium (python -m playwright install chromium), build the frontend, then run python tests/browser_smoke.py, python tests/browser_smoke_v02.py and python tests/browser_smoke_v021.py with no other services occupying the test ports 8765/11434. Browser tests use mock local model endpoints; any real-model verification is separately documented.

Vite development server listens on http://127.0.0.1:5173 and proxies /api to the local FastAPI server. See [Contributing](CONTRIBUTING.md) and [Security](SECURITY.md).

## Limitations

This is not an autonomous coding agent, a complete static analyzer, a secret-scanning guarantee or a multi-user server. Retrieval can miss relevant evidence, and AI output can be inaccurate even when a citation points to an existing line. The selected files, snippets, context bounds and model capacity determine what is available. Source ranges belong to the indexed snapshot, not an automatically refreshed editor buffer. Vector reuse, full snapshot reindexing, and other constraints are described in [Architecture](docs/ARCHITECTURE.md). The Python symbol finder supports classes and functions only, not a cross-language resolver or call graph. The full dependency graph/Impact Preview and read-only MCP are proposed future work, not claimed as shipped.

## License

[MIT](LICENSE). Contributions are welcome. Optional model weights have their own licensing and are not included.
