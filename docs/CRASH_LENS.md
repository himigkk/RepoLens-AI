# Crash Lens v0.4 — investigate errors using local evidence

Crash Lens turns **selected** stack trace locations into a read-only
investigation against the screened repository snapshot and, optionally,
a baseline. It never interprets the free-form exception message using a
model, executes the project, makes a patch, approves a change, or proves
the runtime cause of the crash.

## Quick start

1. Open **Crash Lens** from the sidebar or welcome screen.
2. Select **Analyze crash demo**. This uses a bundled synthetic Python
   trace, which was captured during an explicit developer smoke of the
   owned demo fixture (machine-specific path replaced).
3. Inspect the selected source location at `service.py:4`. The real Change
   Guard report identifies one supported call-binding candidate: the old
   call `add_task(title)` fits the earlier declaration, but the new
   declaration requires `priority`. View before/after declaration excerpts.
4. Open the two related candidate tests to inspect the static chains. They
   remain **not run**. Optional JUnit reports from your own test runner are
   parsed in the browser, and reported counts are not independently verified.
5. Click **Compare demo repair**. The base is the same, the current capture
   supplies the new argument, and the reported supported mismatch count is
   1 → 0. The original trace is old: verify the program yourself. This is
   not a runtime safety or causality verdict.
6. Review and export the metadata-only Markdown report; no raw trace,
   source snippets, exception messages or absolute log paths are included.

![Actual input workspace](screenshots/crash-lens-input.png)
![Actual evidence result](screenshots/crash-lens-result.png)
![Actual repeated demo comparison](screenshots/crash-lens-repair.png)

## Your own project

- **Indexed snapshot**: choose a ready screened current project. Optionally
  choose a second ready snapshot as baseline. Without a baseline, Crash Lens
  shows source locations only; change correlation is not assessed.
- **Working folder**: choose a ready indexed local project. The saved index
  is the immutable baseline; the current local folder is scanned in memory.
  Neither the index nor original files are updated. Work on your source
  independently and click Prepare after fix to capture a new snapshot.
- **Bundled demo**: two known synthetic comparisons (original → broken or
  original → repaired). The same process can be tested using the included
  Node example through two indexed snapshots.

Paste a standard Python traceback or Node/V8 stack. Select **Resolve trace
locations** to prepare a fresh screened inventory. Review candidate paths,
choose ambiguous or basename-only matches yourself, and skip irrelevant
frames. Exact relative paths and unique, multi-component suffix matches
are preselected as candidates; weak basename matches (including longer relative paths ending in only an indexed basename), competing suffixes and Windows-style case-insensitive matches require manual selection. None are verified identities.
If the reported line is outside the capture or the path is unknown, it
cannot be submitted. At most ten possible paths are offered per location;
if more, use a more precise trace. Explicitly analyze the selected frames.
A user assertion that a trace came from the snapshot is recorded as
user-attested, never verified by RepoLens.

If the live folder or indexed revision changes after preparation, the
analysis is rejected and the user must prepare again. A folder scan is a
bounded in-memory read; it is not an atomic filesystem snapshot. Subsequent
changes do not alter the evidence already presented from the capture.
Only after-side static relationships and tests associated with the selected
locations are shown; the original stack may be stale after editing.
Recomparisons show count differences only when baseline fingerprints and
selected path/line locations match and analysis is not marked limited.
Reuse the old trace to check a candidate, not to prove a fix.

## What is and is not supported

- Python standard `File "path", line N[, in name]` and common Node/V8
  `at name (path:line:column)` / `at path:line:column` forms.
- Screened .py/.pyw and JS/TS-style files, relative location matching and
  explicit match status. Python call-binding checking is limited to .py
  supported plain-function call shapes; it is not performed for Node
  frames. JS/TS static changed-line and declaration correlation may still
  be available.
- Absolute path suffix/basename candidates are not proven identities.
  POSIX path matching is case-sensitive; Windows-style case-insensitive matches require an explicit choice and collisions stay ambiguous. The parser does not resolve source maps, sourcemapped
  bundles, embedded eval frames, external dependencies, URIs or native
  stack formats. Python exception group formatting and other log formats
  may be partially unsupported; unsupported/unresolved recognized frames
  are anonymous counts. Other arbitrary text is ignored. No automatic
  line relocation if source line numbers have shifted.
- Bounded static graph, changed declarations, exact visible added/replaced
  lines, matching supported Python call sites, and relevant candidate
  tests. These relationships can miss dynamic or unsupported callers;
  no general root-cause accuracy or safety is claimed.

## Privacy and resource limits

Raw trace is held in the UI session only and discarded on leaving Crash
Lens; no raw input is sent to the API or local/cloud model. Limits: 64,000
characters total, 2,048 characters per line, 50 recognized frames, 10
displayed candidate paths per ambiguous frame, exact screened path keys,
80 findings and 60 related tests. No selected locations means no graph worker is needed. A request-local cache retains at most four split source files per snapshot view. The browser constructs an allowlisted
request with only selected relative paths, line numbers, sequence index,
language, match kind and unidentified frame count; the API rejects other
fields and limits JSON body bytes to 64 KiB. Snapshot fingerprints and
revision checks prevent stale source labeling. JSON validation errors do
not echo rejected data. Trace-derived paths never cause filesystem reads;
the analyzer consumes already screened text from approved project
snapshots/folders. Shared reports omit excerpts and raw logs; relative
paths and symbol names can still be sensitive, so inspect before sharing.

Analysis does not call an LLM or the network, persist logs, or execute
repository code/tests/hooks/dependencies. JUnit parsing and optional
snapshot attestation occur only in the browser. The explicit developer
experiment in [benchmarks](../benchmarks/) runs only verified bundled
synthetic fixtures separately; this is not part of app analysis.

## Verification notes

[Verification](VERIFICATION.md) and [raw measured examples](../benchmarks/v04-crash-lens-results.json).
The UI uses an editable design concept as visual reference and implements actual local analysis, not a static image. No external design files are required.
