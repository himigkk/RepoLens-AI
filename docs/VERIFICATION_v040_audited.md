# Verification — audited v0.4.0 release candidate

Local environment: Linux x86_64, Python 3.12, Node.js 24 and Chromium,
2027-01-02. New GitHub CI on Linux, Windows and macOS is pending
authorization to publish the candidate; the earlier public v0.2.1 CI
result is historical evidence only. v0.3.0 remains an earlier candidate,
not claimed as published.

| Check | Result |
|---|---|
| Python backend unit/integration suite (101: prior 86 + 15 audit regressions) | Pass |
| Browser-only TypeScript trace parser tests (22, Node test runner, including 1,000 deterministic fuzz inputs) | Pass |
| Total automatic unit/integration tests | 123 pass |
| TypeScript/Vite production frontend build | Pass |
| Chromium workflows: v0.1, v0.2, v0.2.1, v0.3, precomputed walkthrough, v0.4 | All six pass |
| Real owned synthetic Python and Node crash/repair smoke through actual UI | Pass |
| Clean audited v0.4 ZIP installation / offline second restart | Pass |
| Release ZIP integrity and repeat packaging | Pass |
| Near-limit real local API stress (2,400 files, 14.56 MB) | Pass |
| Paired pre/post optimization benchmark and output equivalence | Pass |
| Concurrency gate, malformed requests and privacy edge cases | Pass |
| Actual public GitHub commit comparison and historical PR UI workflow | Pass |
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

## Audit and optimization

After the first v0.4 candidate passed 100 tests, an additional review reproduced
three correctness issues: a weak multi-component relative path could
automatically select a unique basename, a stronger before-side graph path
could hide a valid after-side relationship from Crash Lens, and the prepared
key did not bind the exclusion manifest when the eligible text and exclusion
count were unchanged. All are fixed and covered by regressions.

Additional hardening includes bounded Windows case-insensitive manual
candidates, unsafe Unicode path control rejection, non-echoing malformed
request checks, capped IDs, empty selections that avoid unnecessary comparison
workers, omitted one-sided graph excerpts, display caps and explicit ambiguity
limits. The comparison gate rejects concurrent graph/prepare work and recovers.
See [audit report](AUDIT_v040.md) for precise measured before/after performance,
actual near-limit API stress, limitations, and reproducible commands.
 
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

The small synthetic runs took approximately 0.23–0.35 seconds across the two developer runs per automated
resolve-and-analyze interaction on this machine after application setup.
See the exact [initial JSON results](../benchmarks/v04-crash-lens-results.json) and the [audited rerun](../benchmarks/v04-crash-lens-audited-results.json).
They are not measured general accuracy, coverage, or performance promises.
A resolved stack location, static candidate or zero mismatch count is not
proof of runtime behavior. The separately executed authored fixtures are
developer smoke only; the RepoLens analyzer did not run code or tests.

## Release artifact

The audited source and production UI ZIP were extracted into a fresh Linux folder. The launcher created a new virtual environment, installed pinned dependencies, served the app with version 0.4.0, and the actual HTTP prepare/analyze paths returned one and zero related supported call-binding candidates for the broken and repaired demos, with two candidate tests each and no persistent project created. A second launcher start with PIP_NO_INDEX=1 passed without contacting the package index. Final docs were then completed and the archive was packaged again and compared byte-for-byte.

## Actual public comparison regression

The audited browser repeated the exact public earlier RepoLens release
commit comparison (6.49 s end-to-end) and the historical itsdangerous #406
PR comparison (3.88 s end-to-end). Both passed; no compared code was run.
These timings include GitHub access. The PR's dynamic-hook uncertainty
remains explicit; the tests do not establish the PR's quality.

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
