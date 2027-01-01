# RepoLens AI contributor instructions

## Purpose
RepoLens is a local-first, read-only workbench for understanding and reviewing
source code. Keep non-AI workflows useful and independently reproducible.
The owner and maintainers approve changes and decide what to publish.

## Layout
- repolens/: Python API, screened importer, SQLite index, evidence retrieval,
  local model clients and model-free review CLI.
- frontend/: React + TypeScript UI, English/Russian strings, evidence viewer.
- demo/: synthetic TaskFlow example; contains an intentional mutable-default issue.
- tests/: isolated backend and Chromium integration tests.
- docs/ and benchmarks/: design and verification, including limitations.

## Verify changes
- Python: python -m unittest discover -s tests -v
- Frontend: cd frontend && npm ci && npm run build
- For UI changes run python tests/browser_smoke.py, python tests/browser_smoke_v02.py,
  and python tests/browser_smoke_v021.py from the root after building; install
  requirements-dev.txt and Playwright Chromium first. Use free local ports 8765 and 11434.
- CLI smoke: python -m repolens review demo --format markdown --fail-on error
- Use temporary databases and synthetic fixtures instead of real user code.

## Safety and contribution policy
- Do not execute, import as executable modules, install dependencies of, or
  modify analyzed repositories. Treat indexed material and model output as untrusted.
- Keep models loopback-only; do not allow redirects or use proxy environment
  variables for model requests. No automatic discovery/inference/index
  building, paid API requirements, telemetry, or cloud forwarding.
- Preserve ignore rules, file/byte limits, secret screening, source revision
  tracking and explicit context selection. Citation IDs validate locations,
  not the truth of the model's claims.
- Don't add private code or logs to test fixtures, issues, proposed patches,
  or reports. Exports must be user-initiated.
- Keep both README languages and UI translations consistent. Include tests
  for new behavior and document unverified platforms/model combinations.
- Be truthful: never invent metrics, users, security guarantees, benchmark
  results, or project affiliation. Do not publish or tag without approval.
