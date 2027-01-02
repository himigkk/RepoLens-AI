# Help test RepoLens AI

You do not need an account, API key, or local model to try the first workflow.
Use the README installation steps for your operating system.

## Before installing: 60-second walkthrough

Extract the [offline demo](demo/README.md) or release ZIP. Open the English
or Russian HTML; compare the broken and repaired output and expand a
candidate test path. This shows precomputed real reports, not a running
analyzer. If the workflow makes sense, run the actual application below.

## Five-minute first-use check

1. Start RepoLens and click **Try sample project**. Does the search show
   actual evidence without configuring a model?
2. Open the first range. Do the highlighted lines match the search
   result? Try copying the range/reference and jumping to a line.
3. Open **Overview** and export the static review report. Can you identify
   the intentional mutable-default issue in the TaskFlow demo?
4. Switch themes and the UI language. Try both files and Python symbols.
5. Optional: use **Detect local servers** if Ollama or LM Studio is already
   running. Choose a compatible locally installed model, preview evidence,
   then ask a question. Does a numbered reference open the correct source?
   Do not assume the answer is correct merely because its citation exists.

## Try your own code (optional)

Only import a repository you are authorized to inspect. Use a public example
or a synthetic checkout instead of private code. Preview exclusions and
verify .gitignore / .repolensignore behavior; never deliberately index
real credentials. RepoLens does not execute the imported code. Make sure
your local inference server does not forward data to a cloud service.

## Report what happened

Open a real [First-use feedback issue](https://github.com/himigkk/RepoLens-AI/issues/new?template=first_use_feedback.yml), with:
- OS, RepoLens version, Python version, and browser.
- Which of the steps you attempted and whether they worked.
- Where you got stuck, what you expected, and one improvement that would
  make you use RepoLens again.
- Optional timing you actually measured (device/model context matters).

Please keep reports free of confidential information. There is no need to
star, review, or endorse the project in order to test it. Negative feedback
is welcome; it gives maintainers something real to fix.

## Change Guard first-use check

Select the built-in Change Guard demo. Confirm the new mandatory parameter and unchanged caller; inspect both changed lines and the link to the Python API/TypeScript test candidates. Export the passport, and check that it clearly labels tests not run and unknown impact. If you have an authorized local project, index a baseline, edit a supported file yourself, and compare the working folder. Explain whether the candidate path helped your review and any missed or incorrect relationship; use synthetic excerpts rather than private code in feedback.

## Crash Lens first-use check

Open Crash Lens, run the bundled crash demo and inspect the call at service.py:4 plus the store.py:1 declaration. Compare the demo repair and confirm the candidate mismatch count goes from one to zero, with the original trace explicitly stale/unverified. Try pasting a synthetic Python or Node/V8 stack (never private credentials) and choosing the relative indexed paths. Export the passport, confirming that it omits raw logs and code. Check how unresolved and ambiguous frames are presented; no tool should run project code.

## Architecture Atlas

Import the bundled `examples/architecture_atlas` folder, open Atlas and build its map. Check eight parsed modules and one observed import-cycle group. Open an incoming/outgoing source witness, switch to another workspace tab and back, and verify an explicit reindex invalidates the old report. Report unexpected links as candidates with exact file locations; do not include private code.
