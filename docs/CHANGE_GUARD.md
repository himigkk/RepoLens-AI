# Change Guard — understand the consequences before merging

Change Guard in RepoLens AI v0.3 is a read-only, deterministic change
analysis workbench. It answers a practical review question: **which
parts of the project and which tests might be affected by this change,
and why?** It does not generate patches, approve PRs, prove safety or
run a repository. No chat or embedding model is needed.

## Walkthrough without setup

Open the [offline walkthrough](demo/README.md) to compare the actual
precomputed reports for a broken and then repaired synthetic change. The
second case is generated from the same baseline with a caller that supplies
the required parameter. The mismatch count becomes zero in that one case;
this does not prove runtime correctness. Expanded paths are actual engine
evidence. The walkthrough has no scripts or background network requests.

## Quick start

1. Open RepoLens and click **Change Guard → Try Change Guard demo →
   Analyze demo**. The bundled two-tree TaskFlow example adds a required
   Python parameter but leaves a caller unchanged.
2. Click the candidate call-binding regression. Inspect its actual
   source line and the old/new declaration in Changes.
3. Follow the impact map from the changed function through the Python
   API to the TypeScript caller and candidate tests. A solid edge means
   a uniquely resolved static reference, a dashed edge is a candidate.
   Both are static; neither guarantees execution or failure.
4. Open **Test plan**. The suggestions are not tests run by RepoLens.
   Optionally import a local JUnit XML report into the browser; it is
   labeled user-provided. Public comparisons can optionally obtain
   reported GitHub check-run conclusions for the exact head commit.
5. Open **Review Gate** to preview a standard or strict policy. A threshold result is not merge approval. Export counts only if you prefer not to share locations.
6. Export the Markdown change passport. It includes relative locations,
   comparison fingerprints, links in the graph and limitations, but no
   raw source excerpts, absolute paths or failure logs. Read before
   sharing with a maintainer.

## Six ways to compare

- **Demo**: a pair of safe bundled synthetic source trees.
- **Working folder**: a previously indexed local repository is the immutable
  baseline; the current folder is screened into memory. Neither the local
  files nor the saved index are changed. This works before a Git commit.
- **Indexed snapshots**: choose two ready projects and compare their exact
  saved revisions, including archived public repositories. Import the old
  and new trees separately first if needed.
- **Two local folders**: two absolute paths are screened without persistent
  indexing; e.g., checkouts prepared by the user. RepoLens does not run Git
  checkout, hooks, build tools or package-manager commands.
- **GitHub commits**: a public repository HTTPS URL and two full 40-character
  commit SHAs. Download the pinned public codeload archives and compare
  locally. The app does not fetch private repos or send code to GitHub.
- **Public pull request**: a public github.com/owner/repo/pull/NUMBER URL.
  The public GitHub API supplies the base/head commit SHAs and their merge
  base; pinned archives for merge base and PR head are downloaded. Both
  repository references must be public and resolvable. If the merge base is
  unavailable (including some deleted forks), the app refuses to guess the
  PR diff. Compare exact commit SHAs or local folders instead.

All source inputs pass the existing bounded file and secret screening;
the result is about **screened snapshots**, not necessarily the complete
Git diff. A before-only file may have been ignored or excluded after the
change, not deleted. Excluded contents never appear in the report. The
working folder scan is a one-time capture, not a live watcher. Save files and avoid concurrent edits during a folder scan; the digest identifies what was actually read, not an atomic filesystem transaction. Saved
snapshot revisions are checked before and after the analysis.

## Model-free command line

After installing the requirements, without starting a server:

    python -m repolens impact ./examples/change_guard/before ./examples/change_guard/after --format markdown
    python -m repolens impact /path/to/old /path/to/new --format json

JSON export removes source excerpts and diff bodies. Exit status 0 means
the analysis completed, not that the change is safe; an invalid input or
failed scan returns 2. For opt-in policy enforcement on two prepared local folders, see [Review Gate](REVIEW_GATE.md). The app never approves or merges a PR.

To evaluate a public PR using the GUI, explicitly choose the PR mode.
No request is sent to GitHub in the demo/folder/indexed-snapshot modes. Public GitHub API rate limits may temporarily prevent PR metadata or optional check evidence; the app reports unavailability instead of fabricating a result or retrying automatically. Pinned public commit ZIP comparisons and local folders are alternatives.

## How impact is inferred

- Python: built-in AST parses functions/classes and their declarations.
  Import/link matching, lexical calls, unique named references and
  annotated receiver hints are conservative; a qualified unknown receiver,
  annotation-based guess, ambiguous name or route match is **candidate**.
- JavaScript/TypeScript: pinned Tree-sitter JavaScript, TS and TSX grammars
  parse text, including named/default relative imports, declarations,
  functions, methods and test case calls. No tsconfig alias/type checker,
  generated modules, full dynamic dispatch or dependency installation.
- HTTP: statically recognized Python FastAPI-style route decorators and
  literal/template HTTP request paths can connect backend and frontend or
  test code. Route links are candidates, not proven network dispatch.
- The graph follows reverse dependencies separately in each of the two
  captured revisions, up to 4 steps. A removed declaration can have an
  old reference; edges from different revisions are never joined into
  an invented single path.
- Supported plain Python functions with a unique static call reference
  can receive a new incompatible call-binding warning: the supplied
  positional/keyword argument shape fit the old signature but doesn't
  bind to the new one. This uses argument-binding rules, not execution.
  Methods, decorators, unpacked arguments, runtime aliases and arbitrary
  JavaScript/TypeScript contracts do not get this stronger check.
- Recognizable changes to dynamic export or attribute hooks (e.g.
  module __getattr__) and dynamic calls inside changed declarations are
  reported as unknown impact rather than silently treating zero edges as
  proof of safety.
- Test candidates are named discoverable test declarations or a
  file-level fallback. They are advisory; **never skip all other tests
  on the basis of this report**. Absence of a test path is not a coverage
  finding. A candidate no longer indexed in the after snapshot is labeled as such.

The parser and diff have resource limits, including 2500 screened files
and 18 MB per snapshot, 350,000 syntax nodes per graph, 40,000 per file,
12,000 symbols and 36,000 edges, 4 dependency steps, 160 changed files
displayed, 240 changed declarations, 160 impacted nodes and 100 test
candidates in the result. Long/repetitive file diffs have work limits and
bounded excerpts. Parser failures, unsupported changed files, dynamic
blind spots and any display/analysis caps appear in the result. The
visual map displays at most 16 related nodes; the source-linked list is
more detailed. One HTTP comparison at a time prevents concurrent scans
from overloading the local server. Static analysis runs in an isolated RepoLens-owned process with a 35-second wall-clock budget, so a native parser crash or timeout returns an error rather than shutting down the local application. The fixed worker only consumes screened text; no repository process is run.

## Test evidence and exports

Change Guard never invokes repository tests. **Test candidates** indicate
possible review targets only. For a public commit/PR, explicitly opt in
to public GitHub check-run results. Only records for the exact head
SHA are retained; reruns may repeat job names, one check is not an
individual test, and unreported checks remain unknown.

You can also select a JUnit XML file (up to 1 MiB / 5000 cases) in the
browser. It is not uploaded; DTD/entity declarations are rejected, and
output/property/failure bodies are not read into the display. Counts
and up to 150 test identifiers are shown locally. The passport contains
only counts and an optional user statement tying the report to the
after fingerprint. Even that statement is not independent verification.
No test coverage or merge approval is implied.

## Limits

This is not a full language server, vulnerability scanner, complete
call graph, guaranteed test-selection engine or substitute for human
review. Python runtime behavior, dependency injection, generated code,
framework routing prefixes, TS aliases and dynamic dispatch can be
missed. A supported static reference can still be irrelevant at runtime.
Source and diagnostic metadata can be sensitive; inspect exports before
sharing. Results are returned to the local UI and are not persisted as
a new RepoLens project or sent to inference services.

## References used in implementation

- [GitHub REST compare two commits](https://docs.github.com/rest/commits/commits)
  describes comparing exact SHAs and provides merge-base commit metadata.
- [GitHub check runs](https://docs.github.com/en/rest/checks/runs) defines
  exact-ref check records, pagination and conclusion semantics.
- [py-tree-sitter v0.25.2](https://github.com/tree-sitter/py-tree-sitter/blob/v0.25.2/README.md)
  and [Parser API](https://tree-sitter.github.io/py-tree-sitter/classes/tree_sitter.Parser.html)
  document source-only parsing and resetting interrupted parses.

These official documents were also inspected via Firecrawl during verification;
Firecrawl is not a runtime dependency. We experimentally tried the recommended
progress callback on synthetic code with the pinned Python binding, but it
terminated that test process with a segmentation fault. The implementation uses
the verified pinned timeout API and resets parser instances before different
documents. The comparison worker provides an additional failure boundary.


## Audit safeguards

Identical screened text reuses a read-only graph while privacy metadata
remains snapshot-specific. Parse rollback, duplicate-symbol ordinals and
default-export lookups avoid rescanning the growing symbol table. Ambiguous
groups exceeding the dependency candidate cap are explicitly limited rather
than implying exhaustive resolution. A source excerpt is withheld from a
graph witness when its path is absent from the opposite screened snapshot;
the location metadata remains. Crash Lens chooses current-snapshot paths
only for correlation rather than substituting a stronger old graph path.

In v0.6, literal browser fetch paths and literal, unambiguous method options can contribute HTTP route candidates. Unknown method options, spreads, computed method keys and duplicate methods are not guessed. Invalid archive path placeholders make the opposite screened absence uncertain.
