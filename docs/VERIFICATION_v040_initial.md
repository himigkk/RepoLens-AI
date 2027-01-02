# Verification — v0.4.0 release candidate

Local environment: Linux x86_64, Python 3.12, Node.js 24 and Chromium,
2027-01-02. New GitHub CI on Linux, Windows and macOS is pending
authorization to publish the candidate; the earlier public v0.2.1 CI
result is historical evidence only. v0.3.0 remains an earlier candidate,
not claimed as published.

| Check | Result |
|---|---|
| Python backend unit/integration suite (86: prior 71 + 15 Crash Lens) | Pass |
| Browser-only TypeScript trace parser tests (14, Node test runner) | Pass |
| Total automatic unit/integration tests | 100 pass |
| TypeScript/Vite production frontend build | Pass |
| Chromium workflows: v0.1, v0.2, v0.2.1, v0.3, precomputed walkthrough, v0.4 | All six pass |
| Real owned synthetic Python and Node crash/repair smoke through actual UI | Pass |
| Clean v0.4 ZIP installation / offline second restart | Pass |
| Release ZIP integrity and repeat packaging | Pass |
| New candidate Windows/macOS CI | Pending |
| Public site deployment | Not performed |

## Crash Lens verification

The backend tests exercise real demo reports, working folder and saved
snapshot consistency, explicit candidate locations, strict path and line
validation, frame limits/ordering, runtime family validation, request-size
limits including streamed bodies, safe validation errors, origin checking,
unrelated test suppression, and the difference between claimed trace
provenance and verified cause. No analyzed code is executed.

The browser parser tests cover Python traceback and Node/V8 syntax,
Windows-style path strings, ambiguous basenames, exact and suffix
matches, external dependency and built-in frames, unsupported URIs and
traversal, line bounds, frame/text limits, language match, user-selected
paths, and rejection of forged choices. The raw stack and free-form
message do not enter the request object.

The actual UI test loads a trace with synthetic private markers in its
absolute path and error message. Requests contain only the selected indexed
relative location and bounded metadata; raw markers are absent from API
requests and browser storage. The UI shows the actual static candidate
and source lines, supports local JUnit XML counts/export, keeps unknown
frames separate, and checks the same trace against a repaired snapshot.
It also tests an indexed local baseline, edits a safe fixture, refuses
a stale prepare token, verifies the saved revision remains unchanged, and
recompares after a manual repair. Russian/light/mobile pass with real
source evidence in view. Existing workspace status polling is local
metadata only; no model discovery, generation or embedding build is called
during the Crash Lens workflow.

Screenshots are from the actual built application, not the design mock:
[input](screenshots/crash-lens-input.png),
[static evidence](screenshots/crash-lens-result.png),
[repaired comparison](screenshots/crash-lens-repair.png),
[mobile/light](screenshots/crash-lens-mobile.png).

## Actual controlled developer crash/repair experiment

Reproduction: install Python dependencies and Playwright Chromium, build the
frontend, ensure Node is present, and explicitly run
`python benchmarks/crash_lens_bench.py --run-owned-fixtures --output benchmarks/v04-crash-lens-results.json`.
This optional developer test separately executes only SHA-256-verified
bundled fixtures copied to fresh temporary directories, using fixed test
commands, never arbitrary user repositories. Each deliberately broken
fixture threw a TypeError (exit 1); each repaired fixture independently
completed (exit 0). The actual browser then received the original captured
trace and performed local analysis only. No raw trace was sent to the
analysis API, and no model was involved.

| Case | Actual trace and analyzer evidence | Repair |
|---|---|---|
| Python TaskFlow | `service.py:4` linked to the new declaration at `store.py:1`; one related supported call-binding candidate, 1 unresolved runtime frame, 2 candidate tests | Same baseline/location, candidate count 1 → 0; old stack still stale |
| Node sample | `client.js:2` and `client.js:4` mapped, 7 unresolved runtime frames; changed declaration at line 1 and changed source line 2 identified | Two changed-code relationships still detected; Python call-binding check explicitly not assessed |

The small synthetic runs took approximately 0.26–0.35 seconds per automated
resolve-and-analyze interaction on this machine after application setup.
See the exact [JSON results](../benchmarks/v04-crash-lens-results.json).
They are not measured general accuracy, coverage, or performance promises.
A resolved stack location, static candidate or zero mismatch count is not
proof of runtime behavior. The separately executed authored fixtures are
developer smoke only; the RepoLens analyzer did not run code or tests.

## Release artifact

The source and production UI ZIP were extracted into a fresh Linux folder.
The launcher created a new virtual environment, installed pinned dependencies,
served the application and reported version 0.4.0. HTTP prepare/analysis on
the actual broken and repaired demos returned one and zero related supported
call-binding candidates respectively, with two candidate tests each and
no persistent project created. A second launcher start with PIP_NO_INDEX=1
passed without the package index. The frontend was subsequently polished to
disable location selection while analysis is running, rebuilt and the full
Crash Lens browser scenario repeated successfully. The final archive includes
the rebuilt frontend and finalized verification document.

## Prior evidence

The earlier [v0.3 verification](VERIFICATION_v030.md) contains public GitHub
Change Guard comparisons and the controlled three-call-site mutation pilot;
the [v0.2.1](VERIFICATION_v021.md) and [v0.2.0](VERIFICATION_v020.md) documents
contain historical real local Qwen and embedding tests. These experiments
are not claimed to have been repeated for v0.4. The current chat regressions
use local mock endpoints and Crash Lens requires no model.

## Remaining limits

No verified user adoption, generalized accuracy, complete runtime traceback
support or security guarantees are claimed. Trace provenance, moved source
lines, sourcemapped JavaScript, runtime/compiled frames and unsupported
formats may remain unknown. Python call binding is narrow and static;
JavaScript/TypeScript call binding is not evaluated. Human review and
independently executed tests remain necessary.
