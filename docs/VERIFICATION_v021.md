# Verification — v0.2.1 release candidate

Test environment: Linux x86_64, Python 3.12, Node.js 24, 2027-01-01. The
results below are from local candidate testing; CI for the new release must
still run on Windows, Linux and macOS before public release.

| Check | Result |
|---|---|
| Backend unit/integration suite (41: previous 29 + 12 new workspace, review and packaging tests) | Pass |
| TypeScript/Vite production frontend build | Pass |
| Original Chromium smoke test | Pass |
| v0.2 Chromium privacy/semantic search integration | Pass |
| v0.2.1 Chromium UX and maintainer workflow integration | Pass |
| Real loopback Qwen2.5-Coder-0.5B Instruct Q4_K_M via llama.cpp b13880 | Pass for detection, selected-context streamed response, citation and line viewer |
| CLI review and export | Pass on bundled demo and synthetic fixtures |
| Release ZIP fresh extracted installation and second startup with PIP_NO_INDEX=1 | Pass on Linux |
| Package build reproducibility and ZIP integrity | Pass (repeat build of identical inputs) |
| Actual user's GPU/35B Qwen, Windows/macOS for this candidate | Not yet verified |

## Workspace integration

The new browser test uses a mock local model endpoint for reproducibility.
A clean workspace produced actual demo source evidence with one click
(0.85 seconds measured in one local automated run), then opened the exact
source range with a second click. This is not a user research study or a
promised latency on other computers. The tests also exercised:

- Copying source ranges; Ctrl+K file filtering; exact Python declaration ranges.
- Explicit default-port discovery without model calls before the user initiates
  it; cloud-marked model IDs excluded.
- Inline valid IDs open the matching evidence; invalid IDs are non-clickable.
- Previous-message transmission defaults to off and is explicitly opt-in.
- A reindex in a second session makes old source links return HTTP 409.
- Review Markdown and selected-evidence reference downloads omit raw source.
- Nested folder tree, large-file line jump/window of at most 350 lines, Russian
  and English UI persistence, narrow-screen source panel, and no page errors
  in tested workflows.

## Real model technical smoke

A local llama.cpp b13880 server ran Qwen2.5-Coder-0.5B-Instruct Q4_K_M
on CPU (4 threads) at loopback port 1234. The actual model was discovered from
its model API. The browser selected only demo/store.py, lines 13–16, and asked
how TaskStore.add stores a new task. It streamed this answer:

> TaskStore.add stores a new task by creating a new Task object and adding it
> to the tasks dictionary. This is done in the store.py file, line 13-16.
> The source number is [1].

The supplied source was store.py:13–16. Citation [1] opened those highlighted
lines, and the answer's description matches the actual demo code. One test
took about 9 seconds from send to source inspection on this machine.
The [screenshot](screenshots/evidence-chat.png) was captured during that actual
browser run. A single correct answer is not a general answer-accuracy result.
Weights and the engine are not bundled or required.

## Maintainer CLI

The no-server CLI on the bundled TaskFlow demo reported 3 eligible files,
41 lines and one intentional mutable-default warning (service.py:15), with
zero errors. The test suite checks privacy screening, no database creation,
exit thresholds, capped findings, safe Markdown, source revisions, and
repeatable clean packaging. The app does not execute the repository.

## Release artifact

The source+prebuilt-UI ZIP was extracted into a clean directory, launched
with its own newly created virtual environment and freshly installed pinned
Python dependencies. Health, UI HTML, actual demo import, exact search
result store.py:13–16, review export and CLI output all passed. A second
launcher start with PIP_NO_INDEX=1 also passed (no package index needed).
The first launch took about 21 seconds in this test environment and the
second about 2.5 seconds, not general performance guarantees. This verifies
Linux startup; Windows/macOS CI for this candidate is still pending.

The first GitHub CI run passed the six backend jobs and frontend build;
the browser check read focus before the keyboard shortcut's deferred focus
handler ran. The integration test now waits for the real focused element
with Playwright's retrying assertion (the application code is unchanged).

## Prior evidence

The earlier [v0.2.0 verification and retrieval pilot](VERIFICATION_v020.md)
contains the real Qwen3 embedding results and cross-platform fixture fixes.
The v0.2.0 GitHub Actions run 53188343464 passed all eight jobs. The earlier
retrieval evaluation is not claimed to have been rerun for v0.2.1. The focus
of this candidate is navigation, evidence UX and model-free maintenance.

## Remaining limits

No independent users or adoption are asserted by these tests. The native
folder picker remains a manual path input with help for Windows/macOS/Linux.
The symbol finder handles Python declarations only, the static review is
heuristic, and some server diagnostics/exports remain in English. No secret
screening or citation validation guarantees complete security or correctness.
