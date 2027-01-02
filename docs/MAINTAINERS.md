# Maintainer workflow

RepoLens provides a reproducible workflow for issue triage and pull request
review, even on a machine without an AI model.

## Review a local checkout

1. Check out the code you are authorized to review. RepoLens does not need
   to execute that checkout or install its dependencies.
2. Run the following using RepoLens's installed dependencies:

       python -m repolens review path/to/checkout --format markdown

   Use --format json for automation.
3. Inspect the relative file locations and verify each potential issue.
   The built-in checks are limited Python AST heuristics, not a complete
   static analyzer or security scanner.
4. Use the GUI Overview's **Export review report** or Search's **Export
   references** for a review note. Search references omit the query and raw
   excerpts. Review any relative paths or diagnostics before sharing.
5. Paste only verified, appropriate information into a manually created
   issue or PR. RepoLens never sends the note to GitHub automatically.

CLI output is non-failing by default. --fail-on error exits 1 on a supported
error (such as a Python syntax error), --fail-on warning on any finding.
A failure to scan exits 2. A CLI report describes the files at scan time;
GUI exports identify the indexed snapshot revision. Use the same revision
as the relevant review, and do not treat a report as proof of a defect.

## Triage feedback
- Ask for OS, Python/RepoLens version, exact steps and expected vs actual
  behavior using the issue form. Request a minimal synthetic reproducer.
- Confirm whether the behavior is a reproducible bug, usage question,
  or feature request. Record severity and next action in the real issue.
- Do not ask for repository archives, secrets, private prompts, or databases.
  Direct suspected vulnerabilities to [SECURITY.md](../SECURITY.md).
- Link a focused fix's PR to the actual issue, test the regression, and
  note when user confirmation/testing is outstanding.

## Release gate

- [ ] Backend tests pass, including privacy and no-execution regressions.
- [ ] TypeScript checks and production build pass.
- [ ] Browser workflows pass, including demo, imports, source navigation,
      model-free review and local inference protocol tests.
- [ ] CI jobs on all supported OS/Python combinations are green.
- [ ] Update VERSION, package metadata, bilingual README, changelog and
      verification notes. Separate mock protocol tests from real inference.
- [ ] Build a clean release ZIP with a prebuilt UI. Exclude databases,
      secrets, local model weights, node_modules and virtual environments.
- [ ] Extract the archive and run a smoke check. Record a SHA-256 digest.
- [ ] Publish only the reviewed commit and artifact after maintainer approval.
- [ ] Verify the release/tag and respond to genuine user reports.

## Build a community with useful work

Invite real developers to follow the [tester guide](TESTER_GUIDE.md), then
fix the problems they actually encounter. Meaningful contributions,
reproducible issues and user-confirmed fixes are more useful than artificial
activity, vanity metrics or version churn. No hidden telemetry, fictional
reviews, manufactured stars or unsolicited promotion.

New contributors can start with one reproducible bug, accessibility
improvement, documentation clarification or small evaluation/test.
Keep changes focused and reviewable.

### Reproduce a release archive

After the frontend production build, run:

    python scripts/package_release.py
    python -m zipfile -t release/RepoLens-AI-v0.6.0.zip

The packaging script uses an explicit project allowlist, fixed ZIP timestamps,
stable member paths and a SHA-256 digest. The archive is not published by the script.
A different frontend build or changed sources can produce a different digest.

## Review the impact before merging (v0.3)

Open Change Guard, compare a baseline and candidate or a public PR, inspect the candidate graph and any supported binding regressions, manually run tests in an authorized environment, then export a passport. Report unknown dynamic behavior instead of asserting safety. Do not select only suggested tests as a complete merge gate. Optional local JUnit evidence is user-provided, and reported public check results do not prove coverage.

## Crash Lens v0.4

Use the [Crash Lens guide](CRASH_LENS.md) to link sanitized, user-selected stack locations to a screened source snapshot and recent change evidence. Review the report before sharing. Do not copy raw trace text or credentials into Issues/PRs. The app does not execute tests, and an absent static warning is not evidence that a runtime error has disappeared.

## Review Gate v0.5

Run the strict repaired fixture in CI, ensure the broken fixture exits 1 with enforcement, and verify count-only export has no repository names or locations. Standard and strict policy are advisory unless the user opts in to CLI enforcement.

## Architecture Atlas v0.6

Run the Atlas CLI over the synthetic architecture example; verify the eight parsed modules, nine cross-file pairs, one import-cycle group and candidate HTTP source reference. The Atlas UI must keep reports tied to the indexed revision and omit code excerpts from exports.
