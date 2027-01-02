# v0.4.0 pre-release audit — 2027-01-02

This report compares the original, already-tested but unpublished v0.4.0
candidate with the audited candidate. Both contain Crash Lens and Change
Guard. The public GitHub release is still subject to the owner's approval
and fresh CI. No commercial benchmark, general speed guarantee or security
certification is implied.

## Reproduced defects and fixes

| Finding | Original observed behavior | Audited behavior |
|---|---|---|
| Weak basename mistaken for stronger relative suffix | other/project/service.py auto-selected the unique service.py | Weak names always require user choice; competing relative suffixes remain ambiguous |
| Old graph link hid valid current relationship | A resolved old create() path displaced a weaker current candidate, and filtering for current-only evidence lost the latter | Crash Lens explicitly traverses the after graph rather than replacing it with a stronger old path; regular Change Guard still compares both revisions independently |
| Exclusion-manifest stale-token gap | Two snapshots with identical eligible text/count but different excluded paths had the same prepare key | Prepared identity binds the sorted exclusion manifest, both snapshot fingerprints and revisions |
| Long-lived work with no chosen locations | Unresolved-only requests built a whole comparison graph | Skip the worker and explicitly report that correlation/test analysis was not assessed |
| Ambiguous/oversized resolution and metadata | Some over-cap reference groups had no explicit limited signal | Mark limits, count ambiguous import/call/route groups, preserve incomplete-result warning |
| Hardening | A one-sided graph may be used for metadata; malformed/hostile input needs bounded behavior | Withhold one-sided source excerpts, reject unsafe Unicode path controls and out-of-range SQLite IDs, check malformed bodies without echoing raw input, and verify concurrency gate recovery |

The first three findings were separately reproduced on the initial v0.4 code
before the fix. Other rows describe additional safeguards and resource fixes.
Windows-style case-only path matches are available but explicitly manual.

## Measured optimization

Results are medians, milliseconds, on the same local Linux test computer.
Three runs per graph scenario, nine per repeated-frame correlation,
60 per trace-parser scenario. Underlying synthetic file maps and expected
comparison summaries were held constant.

| Workload | Original | Audited | Ratio |
|---|---:|---:|---:|
| 2,400 small files, mixed Python/TS comparison | 675.125 ms | 347.364 ms | 1.94× |
| Same files, unchanged comparison | 710.178 ms | 192.139 ms | 3.70× |
| 2,400 files, 14.50 MB padded source, changed | 1,298.420 ms | 671.157 ms | 1.93× |
| Same larger source, unchanged | 1,096.306 ms | 342.266 ms | 3.20× |
| Repeated correlation of 50 frames in one 440 KB source file | 208.909 ms | 2.911 ms | 71.77× |
| Browser parser: 2,500 paths with 50 unique frames | 7.724 ms | 3.066 ms | 2.52× |
| Browser parser: 2,500 ambiguous paths and 50 duplicate frames | 14.696 ms | 2.294 ms | 6.41× |

The large change test adds safe comment padding, not a standardized real
project corpus. The repeated-frame row measures **a narrow correlation
operation**, not whole-app acceleration. There is no claim of 70×
end-to-end application speed. The actual comparison summaries in the
paired data are equal for both implementations. Real repositories, CPU,
disk, file sizes, dependency structure and graph limits can differ.

Key changes: per-file declaration rollback instead of repeatedly copying
the entire symbol table, indexed default-export lookup, cached duplicate
ordinal allocation, reuse of a shared graph for identical accepted source,
limited display materialization of call-binding candidates, indexed
candidate path lookup, memoized repeated path options, and bounded request
source-line/excerpt cache. No persistent analysis cache or trace storage
was introduced. The stale capture check still rescans working source;
it was deliberately not removed to obtain faster but less reliable results.

## Real API stress, near existing file/byte limits

One actual disposable local HTTP test imported a generated 2,400-file
repository, 14,563,491 UTF-8 bytes:

| Step | Elapsed |
|---|---:|
| Import preview | 1.878 s |
| Index import | 2.043 s |
| Working snapshot prepare | 1.846 s |
| Crash Lens analyze one selected frame | 3.088 s |
| Unresolved-only request (no graph worker) | 1.873 s |
| Reject stale prepared key | 1.889 s |
| Post-stress health check | 0.001 s |

The analyzer identified the expected single synthetic Python mismatch;
the source baseline revision stayed unchanged, stale input returned HTTP
409, and subsequent health was 200. Near tested limits rather than promised
limits for every real project. No source was run and no model was involved.

Raw reproducible timings, engine SHA-256 fingerprints, summary equality and
HTTP results are in [v04-audit-performance-results.json](../benchmarks/v04-audit-performance-results.json).
The [benchmark README](../benchmarks/) documents all commands.

## Verification coverage

101 Python unit/integration tests and 22 Node/TypeScript parser tests
(123 total) include 15 added backend audit regressions, 8 added parser
tests and a deterministic 1,000-trace fuzz property. The concurrency test
holds a controlled comparison worker, verifies both protected operations
return 429 while health succeeds, then verifies release/recovery. The input
tests submit malformed JSON, extra raw log fields, huge IDs, invalid
Unicode paths and malformed metadata; errors do not echo private markers.
The parser tests demonstrate no accepted location outside the screened
inventory and no raw markers in serialized request payloads.

See [verification](VERIFICATION.md) for browser workflows, real controlled
Python/Node failure/repair tests, release packaging and platform coverage.
No tool in this project automatically runs repositories under analysis.

## Limits

The parser handles standard Python and Node/V8 frames only. Suffix and case
matches are not proof of trace provenance, line movement/source maps
remain unknown, the static graph is bounded, and Python call-binding
checks are narrow. A passed test or missing reported finding is not
proof that a project is safe. The installed app remains single-user
loopback-only; do not expose its endpoint to a network.
