# Verification — v0.3.0 release candidate

Local test environment: Linux x86_64, Python 3.12, Node.js 24, 2027-01-01/02.
The release candidate is tested locally; new Windows/Linux/macOS CI is
required before publication.

| Check | Result |
|---|---|
| Backend unit/integration suite (71: 41 previous + 28 Change Guard + 2 offline demo tests) | Pass |
| TypeScript/Vite production frontend build | Pass |
| Chromium browser workflows (v0.1, v0.2, v0.2.1, v0.3, offline walkthrough) | All five pass |
| Live public GitHub commit comparison and historical PR browser workflow | Pass |
| Python 3.11 syntax compatibility | Pass |
| Release ZIP fresh extracted installation, demo via HTTP/CLI, and offline restart | Pass |
| ZIP integrity and repeat packaging of identical inputs | Pass |
| Model inference | Not required for Change Guard; existing chat regressions pass with test endpoints |
| Windows/macOS for this candidate | Pending CI |

## Change Guard evidence

The [map](screenshots/change-guard-map.png) and
[evidence viewer](screenshots/change-guard-evidence.png) were captured
from the actual synthetic demo in the browser. The demo changes one Python
function signature and leaves one caller incompatible; the analysis identifies
the caller at service.py:4, traces eight affected declarations and suggests
two tests (Python API and TypeScript client). No analyzed code is executed.

The 28 new tests cover signature compatibility, Python/TypeScript graph
resolution, independent revision traces, uncertain receivers, unknown dynamic
behavior, screened files, limits, worker timeout and recovery, snapshot
consistency, exact public PR merge-base/head and metadata-only CI retrieval,
and offline CLI export. The browser test covers source witnesses, diff,
candidate tests, client-side JUnit parsing and rejection of unsafe XML,
export, comparing local folders, saved baseline integrity, RU/EN, dark/light
and narrow-screen navigation. Candidate tests have not been executed by
RepoLens. User-attached test reports are user-provided evidence, not proof.

## Zero-install walkthrough

The bundled repaired fixture and original broken fixture were compared
independently against the same baseline. The former had no supported
call-binding mismatch, the latter had one at service.py:4. Both report
suggestions, not executed tests. The generated EN/RU HTML was opened
from disk using Chromium: disclosure paths, exact line evidence, comparison
counts, repaired source, language switch and 390px mobile layout all passed.
No HTTP or HTTPS requests occurred during that browser workflow. Two new
unit tests verify the report source, fingerprints, generated HTML and
absence of active/external resources. The demo generator uses only the
bundled fixtures. Public Pages deployment is optional and not yet verified.

## Small measured cases (not a standardized benchmark)

See the [reproducible benchmark](../benchmarks/) and
[raw results](../benchmarks/v03-change-guard-results.json).

- Bundled demo: one incompatible call and two candidate tests; 0.016 s analysis.
- Actual RepoLens v0.2.0 to v0.2.1 public commits: 36 screened file differences,
  101 changed declarations, 9 declaration header changes, 26 affected graph
  nodes, 21 candidate tests, and 19 files with unknown impact. Partial diff
  limits apply. Analysis 0.603 s, end-to-end including GitHub 6.586 s.
- Controlled mutation of the actual v0.2.1 source: adding a required parameter
  to bounded() without adjusting callers identified all three manually
  identified direct call sites, with no unexpected locations. Analysis 0.626 s.
  This small counterfactual is not a general precision/recall claim.
- Historical public PR [itsdangerous #406](https://github.com/pallets/itsdangerous/pull/406):
  two screened file differences and a removed dynamic module hook. The report
  flags unknown dynamic effects despite zero linked nodes. Analysis 0.063 s,
  end-to-end 4.748 s. This does not constitute a finding about the PR's quality.

The live Chromium workflows repeated the public commit comparison in 8.15 s
and the historical PR comparison in 6.03 s. Exact public check records may
include repeated attempts; their results do not prove the candidate tests ran.
Timings are from this machine, not performance promises.

Validation used official GitHub commit/check-run API and pinned tree-sitter
documentation. Parser work is isolated in a bounded subprocess; the timeout
and recovery are tested. A native parser callback was unstable in a local
synthetic probe and is not used. No repository programs, tests, hooks or
dependencies are executed by Change Guard.

## Release artifact

The packaged source and production UI were extracted into a clean Linux
folder. The launcher created a new virtual environment, installed pinned
dependencies, served the UI and reported version 0.3.0. Both HTTP and offline
CLI comparisons identified the demo mismatch and two candidate tests. A second
startup with PIP_NO_INDEX=1 passed without contacting the package index.

## Prior evidence

The historical [v0.2.1 verification](VERIFICATION_v021.md) contains the actual
loopback Qwen2.5-Coder smoke test; the historical
[v0.2.0 retrieval pilot](VERIFICATION_v020.md) documents real embedding
evaluation. These experiments are not claimed to have been repeated for v0.3.

## Limitations

This is bounded static analysis, not a compiler or security scanner.
Dynamic dispatch, reflection, generated or unsupported code, complex module
resolution, excluded files and incomplete graph depth may hide real impact.
A zero count does not mean safe. No independent adoption, benchmark rankings,
or general accuracy metrics are claimed.
