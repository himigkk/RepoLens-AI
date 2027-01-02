# Architecture Atlas · Атлас архитектуры

**What depends on this file, and where should I start reading?** Atlas is
a local, model-free navigation tool for a screened Python, JavaScript,
TypeScript and TSX source snapshot. It maps observed static references,
not a runtime trace or a full language server.

## Start here

1. Import a repository (or try the bundled sample).
2. Open **Atlas → Build architecture atlas** in its workspace.
3. Choose a high fan-in file, a conventional filename landmark or any
   represented file. Filter by path, test/non-test, landmark or parser
   status. Sort by static incoming or outgoing counts or file path.
4. Inspect the incoming/outgoing list. Click the other file to navigate its
   relationships; click a witness to open the indexed source at that line.
5. Review the unordered import-cycle groups and limitations.
6. Optionally export local Markdown or JSON; review it before sharing.

[Actual UI overview](screenshots/atlas.png) ·
[Actual source witness](screenshots/atlas-witness.png) ·
[Russian mobile UI](screenshots/atlas-mobile.png).

A map is explicitly requested, not automatically built when entering the
tab. The active report is reused in browser RAM for the same selected
project and exact revision when switching workspace tabs. It is not
persisted in browser storage, the database or a remote service. Changing
project or revision discards the cache. Selecting another repository while
viewing Atlas keeps the Atlas workspace selected, but never reuses a different
project’s report. Use **Rebuild atlas** for a fresh
request. The displayed revision remains a captured snapshot, not live files.
If files change on disk, reindex deliberately before building again.
An index that changes during analysis is rejected; source witness requests
also carry the captured revision.

## How to read the map

- A **file pair** is a distinct source file → target file. Multiple static
  edges (e.g. module import, named import and call) can share one source line.
  Incoming/outgoing file counts are distinct pairs, not line or call totals.
- A pair with static references has at least one uniquely matched supported
  syntactic relationship. Candidate-only pairs have no such static edge.
  A pair can have both kinds; witnesses preserve their actual labels.
  Neither kind proves execution, call frequency or correctness.
- **High fan-in** ranks parsed non-test files by distinct incoming files with
  static references. This is a useful reading order, not a bug/risk score.
- Filename landmarks (such as `app.py`, `main.ts`, `__main__.py`) are
  suggestions only. No incoming reference does not prove a file is unused.
- **Import-cycle groups** are multi-file strongly connected components of
  resolved internal imports or named imports between parsed files. Their
  members are unordered. This is not a trace of an actual runtime circular
  import; dynamic imports, conditional loading and unsupported paths can
  be invisible. Candidate-only calls/routes do not create cycle groups.
- Literal relative-path `fetch("/api/...")` and supported literal method
  options can link to matching HTTP route templates as **candidates**.
  Arbitrary option objects, computed method keys, spreads, duplicate methods
  and unknown methods are not inferred. A syntactic match is not proof of
  a network request or actual handler.

The complete detected count survives display limits. The underlying graph
has fixed parser, syntax-node, symbol and edge limits. Atlas displays at most
6,000 distinct relationship pairs, prioritizing resolved import and static
relationships. Each pair exposes at most four earliest witnesses of different
kind/confidence; not every reference line is displayed. The file details show
the displayed count versus detected total, and the coverage section shows
unsupported/unparsed/excluded counts. Up to 50 cycle groups and 32 members
per group are displayed; full detected totals are retained. The cycle count at the top jumps to the actual groups. New imports reject
unsafe Unicode path controls; if a legacy saved snapshot still contains such
a name, Atlas omits it and reports the count without altering the old index.
Reindex to apply the updated path policy. The API worker
has a 35-second analysis limit and shares a single heavy-analysis gate.

## Model-free local CLI

Run from the trusted RepoLens installation with its Python dependencies
installed, outside the target checkout.

    python -m repolens atlas examples/architecture_atlas --format markdown
    python -m repolens atlas /absolute/path/to/repository --format json

No index is created by the CLI. Exit 0 means the bounded analysis completed,
not that the architecture is safe or complete. Invalid paths or failed analysis
return 2. RepoLens never executes the input repository or its dependencies.

The synthetic example is intentionally not an application to run. Its
actual map contains eight parsed modules, eight pairs with static references,
one candidate-only `web/client.ts:2` → `app.py` HTTP relationship and a
two-file import-cycle group in `services/`. Repairing that example's
deliberate cycle and reindexing removes its observed cycle group.

Markdown includes the first 200 shown pairs; JSON contains all displayed
pairs, file metrics and witnesses. Both omit code excerpts, raw parser
messages and absolute directory paths. JSON includes a captured revision and
screened-content fingerprint where applicable. Relative paths, locations,
counts and fingerprints can still be sensitive. No automatic uploads.

## Русская инструкция

1. Импортируй проект. Открой «Атлас» и нажми «Построить атлас архитектуры».
2. Выбери файл, на который ссылаются другие файлы. Сравни входящие и
   исходящие связи. Можно фильтровать по имени, тестам, ориентирам и
   статусу разбора.
3. Нажми на относительный путь с номером строки: откроется точный исходник
   **снимка**, а не изменённый на диске файл.
4. Статические связи и кандидаты разделены. Группы циклических импортов
   показывают взаимосвязанные файлы, не фактическую последовательность
   выполнения программы. Отсутствие связи не доказывает безопасность.
5. Можно экспортировать Markdown или JSON без фрагментов исходника.
   Относительные пути и отпечатки тоже могут быть чувствительными.
6. При изменениях сначала переиндексируй проект. Атлас для старой ревизии
   будет сброшен; новый строится по явному нажатию. При переключении
   вкладок карточка того же снимка остаётся в памяти, но не на диске.

Запуск CLI — команды выше. Модель, интернет и запуск анализируемого кода
для этой функции не нужны. Неподдерживаемые языки, исключённые файлы,
динамические вызовы и ограничения разбора могут скрывать реальные связи.
