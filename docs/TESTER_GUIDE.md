# Help test RepoLens AI

You do not need an account, API key, or local model to try the first workflow.
Use the README installation steps for your operating system.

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

Open a real **First-use feedback** issue, with:
- OS, RepoLens version, Python version, and browser.
- Which of the steps you attempted and whether they worked.
- Where you got stuck, what you expected, and one improvement that would
  make you use RepoLens again.
- Optional timing you actually measured (device/model context matters).

Please keep reports free of confidential information. There is no need to
star, review, or endorse the project in order to test it. Negative feedback
is welcome; it gives maintainers something real to fix.
