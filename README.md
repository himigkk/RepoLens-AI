# RepoLens AI

**Understand code. Trace changes. Investigate crashes. Keep the evidence local.** · v0.6.0

[Get the release ZIP](https://github.com/himigkk/RepoLens-AI/releases) · [Try the offline walkthrough](docs/demo/README.md) · [Русская документация](README.ru.md) · [Change Guard](docs/CHANGE_GUARD.md) · [Crash Lens](docs/CRASH_LENS.md) · [Review Gate](docs/REVIEW_GATE.md) · [Architecture Atlas](docs/ATLAS.md) · [Give test feedback](docs/TESTER_GUIDE.md)

RepoLens AI is a free, MIT-licensed local workbench for reviewing changes and understanding unfamiliar repositories. Follow source-linked dependency paths, identify supported call-binding regressions, shortlist tests and inspect precisely what evidence is supplied to optional local AI chat. RepoLens needs no paid API or account; static comparison does not require an AI model.

**Start with one concrete question:** a developer added a required function parameter. Which callers and tests might be affected? Try the two reproducible demo comparisons (broken and repaired), before using your own code.

## New: Architecture Atlas

**Start understanding a repository without asking a model to guess.** Open
an indexed repository, select **Atlas**, and explicitly build a source-linked
map. Explore files with many incoming static references, conventional filename
landmarks, incoming/outgoing dependencies, and strongly connected import
groups. Inspect the exact source line behind each relationship; static and
candidate references are distinct. These are review clues, not certainty about
runtime behavior or a proof that a file is unused.

![Actual Architecture Atlas](docs/screenshots/atlas.png)

Try the [synthetic architecture example](examples/architecture_atlas/README.md)
or run the local model-free CLI:

    python -m repolens atlas examples/architecture_atlas --format markdown
    python -m repolens atlas /path/to/project --format json

The example has 8 parsed supported files, 8 pairs with static references,
one candidate-only HTTP relationship and one unordered cyclic-import group.
The Atlas is kept only in the current browser session for its exact indexed
revision; reindexing requires a new analysis. Export Markdown or JSON with
relative locations (no source excerpts). [Atlas guide](docs/ATLAS.md).

## Review Gate

**Make reviews repeatable, without cloud AI or a blind merge bot.** Review
Gate turns an existing Change Guard comparison into a count-only policy
preview. The standard profile flags supported Python call-binding candidates,
newly detected Python/JS/TS parser syntax problems and empty snapshots. The
strict profile also flags unknown impact, analysis limits, changed or uncertain
exclusion scope and supported code without a current test candidate.

![Actual Review Gate policy preview](docs/screenshots/review-gate.png)

Open **Change Guard → Analyze demo → Review Gate**. Switch policies, follow
local evidence, or export JSON without source paths, symbol names or
fingerprints. To use it in CI, run the trusted RepoLens CLI on two prepared
directories; enforcement is explicitly opt-in:

    python -m repolens gate examples/change_guard/before examples/change_guard/after --format json --enforce
    python -m repolens gate examples/change_guard/before examples/change_guard/fixed --profile strict --format json --enforce

The first command returns 1 for the bundled candidate; the second returns 0
because no selected threshold is exceeded. A completed policy evaluation is
never proof of runtime safety or test coverage. [Review Gate guide](docs/REVIEW_GATE.md).

## Crash Lens

**From a stack trace to a source-linked investigation.** Paste a standard
Python traceback or Node/V8 stack. RepoLens parses the raw text in the browser,
discards absolute log paths and free-form error messages, and previews candidate
locations in a screened snapshot. Select or disambiguate the paths, then
correlate them with Change Guard's recent static changes, supported Python
call-binding mismatches and related candidate tests. No AI model is required,
and the repository is never executed by the analyzer.

![Actual Crash Lens investigation](docs/screenshots/crash-lens-result.png)

Try **Crash Lens → Analyze crash demo**, inspect the caller at `service.py:4`
and the new declaration at `store.py:1`, then **Compare demo repair**. The
same baseline and trace location give a 1 → 0 supported call-binding candidate
count. This is not a proof of runtime success; independently rerun your own
scenario. A metadata-only report can include your voluntarily imported local
JUnit counts and optional snapshot statement, not raw logs or source excerpts.
Use [the Crash Lens guide](docs/CRASH_LENS.md) for all modes and limits.

## Change Guard

**What could this change break?** Compare a working folder against an
indexed baseline, two snapshots or local directories, two pinned public
GitHub commits, or a public PR (merge-base → head). Change Guard builds a
bounded source-linked static impact graph, finds supported Python call
binding regressions, highlights changed declaration/route shapes, suggests
test candidates and produces a Markdown change passport. It works without
an AI model and never executes the analyzed code. Static parsing runs in a bounded isolated worker to protect the long-lived app from parser failure.

![Actual Change Guard demo](docs/screenshots/change-guard-map.png)

*Screenshot of the actual bundled before/after analysis: a required argument
was added, the unchanged caller was flagged, and paths were found to the
API, TypeScript caller and candidate tests.*

Click **Change Guard → Try Change Guard demo → Analyze demo**. For head-commit
public GitHub check metadata opt in explicitly, or import user-provided JUnit
XML locally in your browser. The report separates these sources from unrun
suggested tests and unknown impact. See [the full guide](docs/CHANGE_GUARD.md).

    python -m repolens impact ./examples/change_guard/before ./examples/change_guard/after --format markdown
    python -m repolens impact /path/to/before /path/to/after --format json

## Try without installing

The [offline walkthrough](docs/demo/README.md) contains two real precomputed Change Guard reports from bundled synthetic code. Open either language's HTML in a browser, expand source witnesses and test paths, and compare the regression with its repair. This is a read-only walkthrough, not a live analysis service. No network resources or JavaScript are loaded.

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

For details of verification and limitations, see [verification](docs/VERIFICATION.md) and [the v0.4 pre-release audit](docs/AUDIT_v040.md).

![RepoLens AI verified demo workspace](docs/screenshots/evidence-chat.png)

*Actual local Qwen2.5-Coder-0.5B answer on the bundled demo with the linked source range. One verified example, not a guarantee of other answers.*

## Quick start

Requirements: Python 3.11+ with SQLite FTS5. For source installations only, Node.js 20.19+ or 22+ and npm. A prebuilt release ZIP includes the UI but not an AI model.

1. Download the matching prebuilt ZIP from [Releases](https://github.com/himigkk/RepoLens-AI/releases), extract it, open its folder, and run:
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
    node --experimental-strip-types --test tests/crash_trace.test.mjs
    cd frontend
    npm ci
    npm run build

For optional browser verification, install requirements-dev.txt and Playwright's Chromium (python -m playwright install chromium), build the frontend, then run python tests/browser_smoke.py, python tests/browser_smoke_v02.py and python tests/browser_smoke_v021.py and python tests/browser_smoke_v03.py and python tests/browser_smoke_v04.py with no other services occupying the test ports 8765/11434. Browser tests use mock local model endpoints; any real-model verification is separately documented.

Vite development server listens on http://127.0.0.1:5173 and proxies /api to the local FastAPI server. See [Contributing](CONTRIBUTING.md) and [Security](SECURITY.md).

## Limitations

This is not an autonomous coding agent, a complete static analyzer, a secret-scanning guarantee or a multi-user server. Retrieval can miss relevant evidence, and AI output can be inaccurate even when a citation points to an existing line. The selected files, snippets, context bounds and model capacity determine what is available. Source ranges belong to the indexed snapshot, not an automatically refreshed editor buffer. Vector reuse, full snapshot reindexing, and other constraints are described in [Architecture](docs/ARCHITECTURE.md). The Python symbol finder supports classes/functions. Change Guard supports a bounded source-only Python and JavaScript/TypeScript analysis, with candidate route links and explicit limits; it is not a complete cross-language runtime call graph or safe-test-selection engine. Crash Lens supports selected Python and Node/V8 trace locations; path matching is not verified runtime provenance. JavaScript/TypeScript call-binding checks, source maps, moved-line rebasing, full architecture exploration, deeper type resolution and read-only MCP are proposed future work.

## License

[MIT](LICENSE). Contributions are welcome. Optional model weights have their own licensing and are not included.
