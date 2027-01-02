# Verification — v0.6.0 release candidate

Local environment: Linux x86_64, Python 3.12, Node.js 24 and Chromium.
Verification dated 2027-01-02. This is a locally prepared candidate; public
publication and the new GitHub Windows/macOS/Linux CI matrix require explicit
maintainer authorization. No new public release or user count is claimed.

| Check | Result |
|---|---|
| Python backend unit/integration suite (120 existing + 22 new) | 142 pass |
| TypeScript trace parser unit tests incl. 1,000 deterministic fuzz inputs | 22 pass |
| Total automatic unit/integration tests | 164 pass |
| TypeScript/Vite production frontend build | Pass |
| Chromium workflows: v0.1, v0.2, v0.2.1, v0.3, precomputed walkthrough, v0.4, v0.5, v0.6 | All eight pass |
| Atlas CLI and API exact revision, reindex, concurrent analysis, timeout recovery | Pass |
| Actual Atlas UI with cross-language source witness, filters, cycle navigation, JSON/Markdown exports | Pass |
| Same-project RAM cache reuse and cross-project cache invalidation; RU/light/mobile | Pass |
| Actual dense 8,000-pair graph, 6,000-pair display cap and full cycle count | Pass |
| 2,500-node iterative chain/cycle, bounded witnesses and parser coverage | Pass |
| New Unicode path screening, legacy Atlas label omission, invalid archive scope | Pass |
| Conservative literal fetch route candidates, unknown option refusal | Pass |
| Near-limit actual local Atlas API stress, 2,400 files | Pass |
| Actual hash-verified owned synthetic Python and Node crash/repair smoke | Pass |
| Atlas applied to own prior v0.5 candidate source | Completed, static graph limits explicitly reported |
| Clean extracted prebuilt ZIP installation, actual UI/Atlas CLI and offline second restart | Pass |
| Release ZIP integrity and reproducible byte-for-byte package | Pass |
| New candidate Windows/macOS GitHub CI | Pending |
| Public site deployment | Not performed |

No tests execute an analyzed repository by default. The separate opt-in developer
crash/repair experiment was re-run for v0.6 on hash-verified owned synthetic
fixtures under fixed commands, not arbitrary repositories. Both broken
fixtures exited 1 and both repaired fixtures exited 0 in the independent
developer smoke; the analyzer mapped real trace locations, never received raw
trace text, and used no model. Python candidate count went 1 → 0; JavaScript
call-binding was not assessed. See [actual results](../benchmarks/v06-crash-lens-results.json). The
existing local model protocol and browser mock checks pass; the actual small
Qwen model sample was verified in v0.2.1 and is not a general model guarantee.

## New Atlas checks

The bundled source-only architecture example has nine screened files:
eight supported, all parsed; eight file pairs with static references and
one candidate-only HTTP pair. Its two-file resolved-import group contains
`services/audit.py` and `services/tasks.py`. The real browser shows
`app.py:2` as an import witness and `web/client.ts:2` as the candidate
HTTP link to `app.py`. It opens actual indexed lines and compares the
downloaded JSON with the API response, checks the Markdown excludes code
excerpts, closes and reopens the Atlas without additional requests for
the same revision, reindexes a manually repaired fixture, and verifies
a second repository cannot inherit the first report. The temporary example
is never executed. No model-generation, embedding-build or off-loopback
requests are made by this workflow; existing local metadata polling is
not inference.

The 22 new Python tests include actual CLI subprocesses, deterministic
pair grouping, Python and TypeScript import cycles, unsupported and
unrepresented files, candidate-only relationships, dense graph bounds,
iterative graph traversal, exact source lines, non-execution markers,
absence of raw source excerpts in reports, stale worker rejection and recovery.
The literal fetch check recognizes only a candidate, and refuses unknown,
spread, computed, duplicate or dynamic HTTP method options.

New local/ZIP ingestion rejects Unicode path controls that could visually
spoof source locations. Exclusion labels mask these characters; Cyrillic
file names remain supported. Atlas omits such labels from a legacy stored
snapshot without mutating that index. Invalid archive path placeholders make
opposite screened absence uncertain rather than a claimed new syntax
regression. Existing indices are not silently migrated; reindex to apply
the updated policy across all workspace views.

## Actual performance and coverage

Full measurements: [near-limit API stress](../benchmarks/v06-atlas-stress-results.json)
and [own previous candidate summary](../benchmarks/v06-own-atlas-summary.json).

The final actual local API stress used 2,400 generated Python/TypeScript files
(14,563,491 source bytes). Import took 2.600s. Three explicit Atlas requests
took 1.062, 1.098 and 1.130s (median **1.098s**) on this machine, each
returning the exact same 1,239,826-byte report. All 2,400 supported files
parsed; 2,398 relationship pairs were shown; the indexed revision was
preserved and a stale request returned HTTP 409. This is a controlled
workload, not a general speed guarantee.

A separate dense synthetic graph had 100 modules and 8,000 distinct static
pairs (80 in and 80 out per file). Atlas preserved all counts, showed the
configured 6,000 pairs, and preserved the one 100-member import group
while showing 32 members. This is display-bound behavior, not a proof of
accuracy on arbitrary dynamically loaded applications.

The own prior v0.5.0 source contained 127 screened files, 81 supported and
parsed, 46 unsupported, and 23 excluded entries. Atlas detected 243 pairs:
102 with static references and 141 candidate-only. Graph limits were
reported (including ambiguous calls); there were 472 unresolved imports
and 5,702 unresolved calls. No resolved multi-file import cycle was found
in that bounded graph. This is a real source example, not a claim that the
project has no cycles or that the links establish runtime control flow.

A clean Linux extraction installed dependencies via the existing launcher,
served version 0.6.0 and the built UI, analyzed the bundled architecture
example, and ran its CLI directly from the archive. A second launcher
restart with PIP_NO_INDEX=1 succeeded using installed dependencies; no
Node installation was required.

For source-code reproducibility, the Python 3.11 grammar parser accepted
51 project/test/benchmark/Atlas fixture files. This is not a cross-platform
runtime check.

## Prior evidence

- [v0.5 Review Gate and audit](VERIFICATION_v050.md)
- [v0.4 audited](VERIFICATION_v040_audited.md) and [audit](AUDIT_v040.md)
- [v0.3](VERIFICATION_v030.md)
- [v0.2.1](VERIFICATION_v021.md), [v0.2](VERIFICATION_v020.md)

No bounded static analysis proves absence of bugs, runtime safety,
test coverage, or security against a compromised local machine.
