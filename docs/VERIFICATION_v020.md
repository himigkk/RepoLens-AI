# Verification — v0.2.0

Test environment: Linux x86_64, Python 3.12, Node.js 24, 2027-01-01. These tests were performed on the release candidate before public publication. See GitHub Actions for subsequent CI results.

| Check | Result |
|---|---|
| Fresh backend dependency install and TypeScript/Vite production frontend build | Pass |
| Backend suite (29 automated tests: 8 regression + 11 privacy + 10 evidence/semantic tests) | Pass |
| Original Chromium smoke test using mock local inference | Pass |
| New Chromium smoke integration: privacy preflight, search without inference, explicit semantic indexing, Russian query, selected excerpts, streaming, invalid citation warning, theme | Pass |
| Additional mocked UI scenarios, including cancellation/rebuild and reindex | Pass |
| Actual public GitHub import (octocat/Hello-World), after new privacy policy | Pass |
| Actual Qwen3-Embedding-0.6B Q8_0 and Qwen2.5-Coder-0.5B Q4_K_M on CPU through local llama.cpp OpenAI-compatible endpoints | Pass (local technical smoke) |
| v0.1 database migration: old rows removed and project flagged for reindex | Pass with synthetic old database |
| New Windows/macOS CI | See GitHub Actions for final matrix results; initial Windows run exposed platform-specific test-fixture errors, corrected before final release |
| User's own installed hardware / 35B Qwen / actual Ollama / LM Studio process | Not available in cloud test; validate on user computer |

## Real local model results

An isolated synthetic repository with two eligible Python files and an ignored configuration plus notes was previewed and imported. The code contained a statement that would raise an error if executed; ingestion succeeded because it only read text. Privacy report returned eligible/excluded paths and reasons without secret values. A local Qwen3-Embedding model built five excerpt vectors; the Russian question «Где добавляются задачи в хранилище?» ranked the relevant TaskStorage.add excerpt first. Real local Qwen2.5-Coder chat then answered using only the explicitly selected public.py excerpts, with valid citation identifiers. A second request emitted source, multiple token-delta and done events. After reindexing changed code, the previous stale evidence selection returned HTTP 409.

The generated answer is not guaranteed accurate; one correct answer and the existence of valid citation IDs do not measure semantic answer accuracy. The downloaded engine and weights are not included in the release archive and do not become mandatory dependencies.

## Automated privacy/evidence cases

Tests include nested ignore policies, safe negation and mandatory protected paths, token-shaped filename masking, common credential detection and exclusion before SQLite and prompts, archive traversal and collision checks, oversized/unreadable ignore policy, symlink/reparse paths, URL/model restrictions, nonfinite or zero vector rejection, cache invalidation, cancelling an in-flight batch, old index migration, stale preview and source keys, exact selected ranges, streaming and evidence/citation validation. Browser tests intentionally use mock inference servers for reproducibility.

## Retrieval evaluation on final candidate

A real end-to-end semantic retrieval evaluation ran through the candidate FastAPI app against the actual public v0.1.0 release archive (30 accepted files, 7 exclusions, 127 source-aware chunks). It used the same 16 Russian questions with fixed target source-line ranges from the earlier research. Qwen3-Embedding-0.6B Q8_0 ran locally on CPU (llama.cpp b13880, 4 threads).

| Actual v0.2 mode | Hit@1 | Hit@5 | Hit@10 |
|---|---:|---:|---:|
| Text retrieval, Russian queries | 0/16 | 0/16 | 0/16 |
| Semantic retrieval, same queries | 8/16 | 12/16 | 14/16 |

Lexical snapshot indexing plus the 16 lexical queries took approximately 0.36 s in this environment. Cold embedding indexing took 376.03 s (about 6m16s); the 16 semantic queries together took 12.46 s. A large CPU-only first build is visibly slower than lexical indexing; the background cache is therefore important. The test corpus is small and hand-labelled, the source locations are known beforehand, and this result measures retrieval of target lines rather than answer correctness.

Reproducible gold data and the API benchmark runner are in [benchmarks](../benchmarks/README.md); per-question measured results are in [v02-real-results.json](../benchmarks/v02-real-results.json). The earlier prototype was 12/16 Hit@10 on the local RepoLens checkout; the actual v0.2 result on the release artifact is 14/16. This is an exploratory comparison, not a standardized benchmark.

A source-only ZIP plus prebuilt frontend was also extracted into a fresh temporary directory and the health endpoint, UI HTML and demo import verified with the installed backend dependencies. No model weights, user indices, virtual environment, or node_modules are bundled.

## Cross-platform test-fixture corrections

The first Windows CI run exposed newline normalization and ZIP member-name normalization in test fixtures, and SQLite test connections that were committed but not explicitly closed. Fixtures now write exact UTF-8 bytes and preserve malformed ZIP member names, and test connections are explicitly closed. All 29 tests passed again locally. The CI matrix now runs all operating-system jobs even if one fails.

## Remaining limitations

Private user hardware, live Ollama and LM Studio processes, Windows/macOS on this candidate, broad retrieval/answer quality, scale beyond quotas and independently audited security were not verified. Do not equate public source availability with permission to execute a repository, or a valid citation with a verified answer.
