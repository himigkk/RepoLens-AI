# Review Gate · Контроль изменений

Review Gate answers a maintainer question: **which explicit review
thresholds were exceeded in two screened snapshots?** It is a deterministic
review aid. It is not a vulnerability scanner, test runner, type checker,
merge approval, or evidence that other changes are safe.

## Start in the UI

Run Change Guard, open **Review Gate**, and choose Standard or Strict.
Both profiles show all eight signals. Only active rules affect the
threshold result; non-active signals are advisory. Follow the call-binding
witness to the local source, inspect newly rejected files and choose tests
manually. Export the count-only JSON when you do not want to share code
locations. The UI never executes a command, modifies analyzed files,
approves a merge, sends comments, or changes branch protection.

The UI and command line use the same Python policy evaluator, not two
independently maintained sets of rules.

## Policy schema 1

| Rule ID | What its count means | Standard | Strict |
|---|---|---|---|
| `call-binding` | Supported Python call shape matches old declaration but not new | Active | Active |
| `syntax-regression` | Newly detected supported parser syntax errors in changed files | Active | Active |
| `unknown-impact` | Changed files unsupported, not fully parsed, dynamically uncertain or absent from an uncertain scope | Advisory | Active |
| `partial-analysis` | 1 when analysis or display limits are reached | Advisory | Active |
| `scope-changed` | 1 when recorded exclusion path/reason manifests or counts differ | Advisory | Active |
| `scope-uncertain` | 1 when a recorded exclusion manifest is incomplete or redacted/unreliably labeled | Advisory | Active |
| `test-candidate-gap` | 1 when supported code changed and no current parsed test candidate was identified | Advisory | Active |
| `empty-snapshot` | 1 when either snapshot contains no eligible text | Active | Active |

A nonzero count for any active rule produces `review-needed`. A zero
count produces `not-detected`, not “safe”. The overall result
`no-threshold-exceeded` only describes this selected profile.

The syntax signal is intentionally conservative: Python AST and
Tree-sitter JS/TS/TSX must explicitly reject the after source. A prior
eligible file must have parsed successfully, or the after-only file must
be absent from a sufficiently known before scope. Prior invalid syntax
does not count as a new syntax error; unknown impact remains visible.
Python may report a line; JS/TS errors are file-level. Parser rejection is
not the same as a language compiler or runtime check, and some valid or
invalid programs cannot be classified by these parsers. Resource-limit
failures are not mislabeled as syntax errors. Up to 100 syntax locations
are displayed; the full detected count is preserved.

Exclusion manifests are bounded and screening is heuristic. Equal recorded
paths/counts do not establish equal ignored file contents or full repository
coverage. Change Guard’s screened-content fingerprint binds eligible text and
the excluded-entry count; policy separately compares the recorded manifests. If a location was excluded, or an opposite scope is uncertain,
absence does not imply a physical addition or deletion. Strict mode is
intentionally conservative and can require review for legitimate docs or
configuration changes. Candidate tests may not actually cover a change;
the current count includes only static candidates with parsed after-side
locations, not tests which passed.

## Local and CI command line

After installing RepoLens dependencies, run the **trusted RepoLens
installation** from its own directory, not from either analyzed directory.

    python -m repolens gate BEFORE AFTER --format json
    python -m repolens gate BEFORE AFTER --profile strict --format json --enforce

Replace BEFORE and AFTER with absolute paths (quote paths containing spaces).
RepoLens does not run Git, install dependencies of the input project, execute
its build scripts, run tests, create an SQLite index or call a model. Use
prepared snapshots from your own checkout workflow. Avoid edits while the
files are captured. Scope and size limits are the same as Change Guard.

| Exit code | Meaning |
|---|---|
| 0 | Evaluation completed; or, with enforcement, no active threshold exceeded |
| 1 | With `--enforce` only: one or more active thresholds exceeded |
| 2 | Invalid CLI arguments, input, or analysis failure; do not treat as success |

Start advisory and independently review results. Enforcement is an explicit
CI choice; do not treat it as sufficient for approving changes. A CI system
can attach stdout JSON as a private build artifact if the maintainer chooses.
By default no artifact is uploaded or published by RepoLens.

For untrusted pull requests, execute a pinned, independently trusted RepoLens
installation from outside the target checkout (not a PR-controlled script,
package manifest, workflow definition or import path). Use read-only
permissions and no secrets in the analysis job. The analyzer reads source;
this does not sandbox other CI steps that might execute untrusted code.
Do not install RepoLens from instructions embedded in the analyzed repository.

## Reproduce the bundled change

    python -m repolens gate examples/change_guard/before examples/change_guard/after --format json --enforce
    python -m repolens gate examples/change_guard/before examples/change_guard/fixed --profile strict --format json --enforce

The broken case flags one supported call-binding candidate and exits 1.
The repaired fixture exits 0 under strict policy. Both are controlled examples,
not measured general accuracy. No fixture is executed during gate analysis.

## Export and privacy

JSON schema version 1 includes the RepoLens version, policy, overall status,
eight stable rule IDs with counts/status and active flags, screened file
counts, exclusion counts, current candidate-test count, and explicit false
runtime/merge safety and execution flags. It omits filenames, paths,
symbols, fingerprints, snippets, raw parser messages, model data and logs;
counts may still reveal project size. Markdown CLI output is also count-only.
Read before sharing. The separate Change Guard passport includes relative
locations and more details and should be treated as potentially sensitive.

## Русская инструкция

1. Выполни сравнение в Change Guard и открой «Контроль изменений».
2. Стандартная политика отмечает несовместимые вызовы Python, новые
   синтаксические ошибки поддерживаемых парсеров и пустые снимки. Строгая
   дополнительно требует проверки неизвестного влияния, ограничений,
   изменения/неопределённости исключений и отсутствия кандидатов тестов.
3. Посмотри локальные источники или скачай JSON со счётчиками. Экспорт
   не включает исходники, пути, имена символов и отпечатки.
4. В локальном CI используй команды выше. Без `--enforce` результат
   рекомендательный. С этим флагом код 1 означает превышенный порог,
   0 — отсутствие превышений; код 2 — ошибка анализа или аргументов.
5. Нулевые счётчики не доказывают безопасность, исправность программы или
   полноту покрытия тестами. Самостоятельно проверь исходники и запусти
   необходимые тесты в своей доверенной среде.

В CI запускай отдельно установленную доверенную версию RepoLens, а не
скрипты либо зависимости проверяемого PR. Не используй секреты и лишние
права в задании анализа недоверенного кода.
