# RepoLens AI

**Local code intelligence, without sending your repository to the cloud.** · v0.1.0

[Русская документация](README.ru.md) · [Architecture](docs/ARCHITECTURE.md) · [Security](SECURITY.md) · [Roadmap](ROADMAP.md)

RepoLens AI is a free, local-first repository analysis workbench built with FastAPI, SQLite FTS5, React, TypeScript and Tailwind CSS. Import a local folder or public GitHub snapshot, inspect the index, and ask an installed local language model questions grounded in code excerpts.

## Features

- Dark/light themes, project browser, filterable file list, source viewer with highlighted line ranges.
- Read-only folder indexing or public GitHub default-branch ZIP download; reindex and remove snapshots.
- Local lexical full-text retrieval (SQLite FTS5) with numbered evidence references; source viewer opens the exact indexed lines.
- AI chat, architecture analysis, potential issue review, Markdown documentation generation/export.
- Deterministic repository overview and Python AST checks for syntax errors, mutable default arguments, bare except and eval/exec calls; available without a model.
- Ollama and OpenAI-compatible local API support (including LM Studio and Qwen models). Model IDs are selected from the server or entered manually.
- No mandatory accounts, paid APIs, telemetry, embedding downloads or repository code execution.

## Quick start

Requirements: Python 3.11+ with SQLite FTS5, Node.js 20.19+ or 22+ (for building the UI), npm. Install one local inference server separately. On Windows use PowerShell or Command Prompt; on Linux/macOS use a terminal.

1. Extract the release archive and open its directory.
2. Create and activate a virtual environment:

   Linux/macOS:
   ```sh
   python3 -m venv .venv
   source .venv/bin/activate
   ```

   Windows PowerShell:
   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
   If script execution is restricted, use Command Prompt's `.venv\Scripts\activate.bat`, or invoke `.venv\Scripts\python.exe` directly.

3. Install backend requirements:

   ```sh
   python -m pip install -r requirements.txt
   ```

4. If the archive does not already contain `frontend/dist/index.html`, build the frontend:

   ```sh
   cd frontend
   npm ci
   npm run build
   cd ..
   ```

5. Launch:
   ```sh
   python -m repolens
   ```

Open **http://127.0.0.1:8765**. Click **Try sample project** to verify indexing, overview and source navigation without an LLM.

## Connect a local model

**Ollama:** install [Ollama](https://ollama.com/), start its local server (if it is not already running, `ollama serve`), then install a suitable coding model, for example:

```sh
ollama pull qwen2.5-coder:7b
```

In Model settings choose Ollama and `http://127.0.0.1:11434`. Click **Test connection & list models** and choose the installed model. Already have a different Qwen model? Use its exact local model ID. Downloading model weights needs internet and disk space; generation itself can be offline.

**LM Studio / OpenAI-compatible:** load a model in [LM Studio](https://lmstudio.ai/), start its local developer server on port 1234, choose the OpenAI-compatible provider, URL `http://127.0.0.1:1234/v1` and the model identifier returned by the server. Other compatible servers must expose unauthenticated local `/v1/models` and `/v1/chat/completions`. No cloud or LAN endpoints are accepted in v0.1.0. Do not select a server/model that forwards requests to a cloud.

## Workflow

1. Import an absolute folder path on the machine running RepoLens or a public URL like `https://github.com/owner/repo`. GitHub downloads the archive for the default branch and does not execute git hooks.
2. Select the repository. Open **Overview** for file counts, folders and static checks.
3. Choose Ask code, Architecture, Code review, or Documentation. Change the question and send.
4. Click retrieved evidence chips to inspect the corresponding indexed lines. The model may cite evidence incorrectly; verify its claims. Documentation can be downloaded as Markdown.
5. Reindex after changes; removing a snapshot only removes RepoLens's copy.

## Development

```sh
python -m unittest discover -s tests -v
cd frontend
npm ci
npm run build
```

For hot reload use `npm run dev` in the frontend and `python -m repolens` in another terminal. Vite listens at http://127.0.0.1:5173 and proxies API requests.

## Limitations

This is an early release candidate, not an autonomous coding agent or security scanner. Retrieval is lexical, not semantic; only a bounded subset of source is passed to the model. Answers may be wrong. Each question is independent (no persistent chat memory). Files are snapshotted, not live-watched. The importer supports selected UTF-8 text types only; hidden directories and common dependency/build/secret filenames are excluded, but arbitrary secrets embedded in code are not detected. It does not interpret .gitignore. Limits: 512 KB per file, 2,500 indexed files, 18 MB indexed text, 35 MB compressed GitHub archive. The API binds to loopback and has no authentication; other local processes with access to the port are trusted. Index data is stored unencrypted in ~/.repolens-ai/index.sqlite3; set REPOLENS_DB to override. Deletion is logical, not secure disk erasure. API calls are synchronous, model output is not streamed, and authenticated local model endpoints are not currently supported.

Windows and macOS are covered by the CI workflow, but this release was manually tested on Linux only. See [verification](docs/VERIFICATION.md) for what was actually tested.

## License

[MIT](LICENSE). Contributions are welcome: [CONTRIBUTING.md](CONTRIBUTING.md).

Optional browser smoke test (uses a clearly identified mock local model server, not a real inference model):
```sh
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python tests/browser_smoke.py
```
Stop any running RepoLens instance first.
