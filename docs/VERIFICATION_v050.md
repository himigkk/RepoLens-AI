# Verification — v0.5.0 release candidate

Local environment: Linux x86_64, Python 3.12, Node.js 24 and Chromium.
Verification dated 2027-01-02 Moscow time. The source and release candidate
are prepared locally; GitHub publication and its Windows/macOS/Linux CI
matrix require maintainers' authorization. No new public release is claimed.

| Check | Result |
|---|---|
| Python backend unit/integration suite (101 existing + 19 new) | 120 pass |
| TypeScript trace parser unit tests incl. 1,000 deterministic fuzz inputs | 22 pass |
| Total automatic unit/integration tests | 142 pass |
| TypeScript/Vite production frontend build | Pass |
| Chromium workflows: v0.1, v0.2, v0.2.1, v0.3, precomputed walkthrough, v0.4, v0.5 | All seven pass |
| CLI advisory/enforcement, strict repaired demo, API/CLI policy parity | Pass |
| Clean extracted ZIP Linux install, built UI and CLI, offline second restart | Pass |
| Actual hash-verified owned synthetic Python and Node crash/repair smoke | Pass |
| Real Review Gate UI, local references, count-only downloads, RU/light/mobile | Pass |
| Scope privacy/unknown impact, syntax delta, current candidate tests, API quota tests | Pass |
| Near-limit real local API stress (2,400 files, 14.56 MB) | Pass |
| Controlled exclusion lookup benchmark; identical full comparison and gate result | Pass |
| Prior v0.4 performance workload replay: previous summary fields unchanged | Pass |
| Pinned public v0.2.0→v0.2.1 source archives, actual UI | Comparison succeeded; optional GitHub checks unavailable due to public API quota |
| Historical public PR live recheck | Not completed in this run because GitHub API quota was exhausted |
| New candidate Windows/macOS GitHub CI | Pending |
| Public site deployment | Not performed |

The 19 new Python tests include actual CLI subprocesses, API/CLI report
equality, eight rule IDs and explicit enforcement policy, standard versus
strict profiles, unchanged prior syntax errors, Python and TypeScript
parser errors, ambiguous or truncated exclusion scope, directory prefix
boundaries, missing graph modules caused by parser limits, current versus
absent/invalid test candidates, empty snapshots, code non-execution,
path-free report output, and categorical API quota handling. They do not
establish general defect-detection accuracy.

The browser test runs the real bundled change, follows the call witness,
compares local folders, switches policies for a docs-only change, shows
a newly detected syntax error and exports count-only JSON equal to the
backend report. It checks Russian translation, light theme, mobile width,
no network outside the loopback app and no model/index calls. See the
[actual desktop screenshot](screenshots/review-gate.png) and
[mobile screenshot](screenshots/review-gate-mobile.png).

## Actual correctness improvements

- A supported path could be skipped before creation of its graph module
  when a graph limit was reached; the earlier unknown-change calculation
  only noticed missing scans when the module already existed. A test
  with a deliberately reduced symbol limit reproduces the failure mode.
- A file could appear to gain or lose declarations when the opposite
  screened source was absent or unassessable. The comparison now
  suppresses those declaration claims and labels unknown impact. A root
  exclusion, an incomplete/redacted exclusion manifest and a sibling
  prefix collision have explicit regressions.
- Equal exclusion counts are insufficient to compare scope. The previous
  scope labels did not distinguish changed or incomplete manifests.
  Review Gate now explicitly reports recorded manifest differences and
  uncertainty. Its test-candidate gap uses parsed after-side candidates,
  never the presence of only before-side candidates.
- While replaying actual public release comparison, the GitHub archive
  analysis succeeded, but optional check-run metadata was unavailable.
  Direct API diagnostics confirmed HTTP 403 with quota remaining zero.
  The product now reports categorical quota information, preserves pinned
  source comparison, advises local/pinned alternatives for PR metadata,
  and does not retry blindly or expose API response text. The new fallback
  is covered with mocked 403/429 and ordinary forbidden responses. The
  historical PR live recheck was not completed in this run.

## Performance

Full raw data: [v05-review-gate-results.json](../benchmarks/v05-review-gate-results.json).

- Controlled 2,400 one-sided Markdown paths, 200 exclusion labels per side:
  the original intermediate v0.5 linear implementation took a median
  55.927 ms versus 15.034 ms after prefix indexing (3.72×).
- Independently reproducible reference-scan versus final prefix-set lookup
  on the final source, nine samples each: 48.871 → 15.819 ms (3.09×).
  Both pairs produced the exact same SHA-256 of the full comparison and
  strict gate result. This is a narrow synthetic benchmark, not a claim
  that the full app is three times faster.
- Existing audited near-limit mixed workload (2,400 files, 14.50 MB),
  with five timings per operation: v0.4.0 audited → v0.5.0 mixed graph
  median 696.460 → 696.934 ms; identical snapshot 347.182 → 346.750 ms;
  repeated 50-frame correlation 2.402 → 2.655 ms. The previous summary fields
  match exactly on these fixtures. No material comparative speed improvement
  is claimed for the mixed graph; sub-millisecond fluctuation in frame
  correlation is not an end-to-end guarantee.
- Actual local API stress with 2,400 files and 14,563,491 source bytes:
  preview 1.744s, import 2.017s, prepare 1.812s, analysis 2.977s, empty
  selection 1.738s, stale rejection 1.900s, health 0.001s. The immutable
  indexed revision was preserved; stale prepare key rejected with HTTP 409.

Run the scope benchmark with:

    python benchmarks/review_gate_scope.py --reference-scan --repeats 9
    python benchmarks/review_gate_scope.py --repeats 9

No performance benchmark source files are executed. A separate opt-in
developer crash/repair experiment was re-run for v0.5: only hash-verified
owned synthetic fixtures were executed using fixed developer-test commands.
Both actual broken samples exited 1, both repaired samples exited 0;
the real analyzer received selected locations, not raw trace text, and
made no model call. The Python candidate count went 1 → 0; JavaScript
call binding was not assessed. See [actual results](../benchmarks/v05-crash-lens-results.json).
This does not establish general runtime diagnosis accuracy.

A clean extracted prebuilt ZIP installed dependencies via the Linux launcher,
served version 0.5.0 and the built UI, and evaluated the demo; repaired/strict
CLI exited 0 and broken/enforced CLI exited 1. The second restart with
`PIP_NO_INDEX=1` succeeded using installed dependencies. No Node installation
was needed for the prebuilt UI. All 42 Python source/test/benchmark scripts
parsed with Python 3.11 grammar; that is not runtime verification on 3.11.
The local model protocol/browser mock checks passed; the actual small Qwen
model example was verified in earlier v0.2.1, not re-run in this candidate.

## Prior evidence

- [Audited v0.4 verification](VERIFICATION_v040_audited.md) and
  [audit report](AUDIT_v040.md)
- [v0.4 initial](VERIFICATION_v040_initial.md)
- [v0.3](VERIFICATION_v030.md)
- [v0.2.1](VERIFICATION_v021.md), [v0.2](VERIFICATION_v020.md)

No analysis proves absence of bugs, runtime safety, test coverage,
privacy against a compromised local machine, or model correctness.
