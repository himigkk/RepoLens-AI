# Verification — v0.1.0 release candidate

Tested on Linux x86_64 with Python 3.12 and Node 24, 2027-01-01. These checks were performed before publication; remote CI results are tracked on GitHub Actions.

| Check | Result |
|---|---|
| Fresh virtual environment and backend dependency installation | Pass |
| npm dependency installation, TypeScript checking, Vite production build | Pass |
| Automated backend suite (8 tests) | Pass |
| Real Uvicorn app, production UI served over loopback | Pass |
| Public GitHub download/import of octocat/Hello-World | Pass |
| Chromium browser integration: demo import, overview, Python diagnostic, source view, model discovery, chat, dark/light, Markdown export, index removal | Pass with mock local model endpoint |
| Real Qwen2.5-Coder-0.5B-Instruct GGUF (Q4_K_M), llama.cpp b13880, CPU, OpenAI-compatible local API | Model discovery and real generation pass; browser displayed response and retrieved source ranges |
| Windows/macOS runtime and GitHub Actions | Configured, not executed |
| User's existing 35B Qwen / real Ollama / LM Studio process | Not available in this test environment; verify on user's PC |

## Real inference observations

A question asking which file defines TaskService returned “[1] service.py:1-18”, correct for the bundled demo. A harder question about the type of self.tasks returned “Task” instead of dict[int, Task], demonstrating that the small test model's reasoning is unreliable even when the evidence is present. The app successfully returned the actual local output in both cases; it does not fabricate an answer or guarantee correctness. A stronger local coding model is recommended. The downloaded model and engine are **not included** in the project archive and are not dependencies.

## Reproducing automated checks

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
cd frontend && npm ci && npm run build
cd ..
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python tests/browser_smoke.py
```

The browser smoke test deliberately uses a mock model server to exercise the protocol reliably without large downloads. The local inference smoke above used actual Qwen weights, not a mock.

## Defects found and repaired

- Chromium effect cleanup crash after importing a repository: converted scroll effects to explicit void-returning callbacks.
- Public GitHub downloads failed in proxied environments: enabled environment proxy configuration for public archive downloads only and included HTTPX SOCKS support. Model requests remain proxy-disabled.
- Added explicit filtering of obvious cloud model identifiers, local address enforcement, zip traversal/symlink filters, and transaction rollback verification.

No claim of a complete security audit or broad AI answer accuracy is made.
