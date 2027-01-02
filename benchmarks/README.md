# Exploratory evidence retrieval benchmark

This is a small, hand-authored regression set of 16 Russian questions about the specific public **v0.1.0** source snapshot. It measures whether the returned top-k excerpts contain a previously marked source line, not LLM answer accuracy and not general performance on other repositories.

Run a local v0.2 app in a separate temporary database (set REPOLENS_DB to a fresh path), then obtain and extract the published v0.1.0 release. Run from the v0.2 root using its Python environment:

    python benchmarks/retrieval_api.py --source /absolute/path/to/RepoLens-AI-v0.1.0 --out retrieval-text.json

To measure actual local semantic retrieval, use an installed embedding model. This explicitly sends accepted source chunks to that same-machine embedding server:

    python benchmarks/retrieval_api.py --source /absolute/path/to/RepoLens-AI-v0.1.0 --embedding-provider openai --embedding-endpoint http://127.0.0.1:1235/v1 --embedding-model qwen3-embed --out retrieval-semantic.json

Do not use a model endpoint that forwards data externally. No weights are bundled. First indexing may take several minutes on CPU. Remove the benchmark snapshot afterward in the UI. The benchmark reports target hits at top 1, 5 and 10; the gold source line ranges are tied to the v0.1.0 release and must be re-reviewed if you change the test corpus.

## Change Guard v0.3 evaluation

    python -m benchmarks.change_guard_bench
    python -m benchmarks.change_guard_bench --public --output benchmarks/v03-change-guard-results.json

The first command is local and model-free. The second explicitly downloads two public RepoLens release commits and a historical public PR, with optional public GitHub check-run metadata; no compared code is executed. It includes a controlled mutation on real published code with three manually identified plain call sites. Results are exploratory, not a general precision/recall score.

## Crash Lens v0.4 controlled runtime experiment

    python benchmarks/crash_lens_bench.py --run-owned-fixtures --output benchmarks/v04-crash-lens-results.json

This **opt-in developer smoke** requires Node, Python, the built frontend and Playwright Chromium. It executes only fixed SHA-256-verified bundled Python/Node fixtures copied to clean temporary directories, using fixed test invocations. It captures the actual crash trace, then uses the real browser Crash Lens workflow and its screened snapshot comparison. The repaired fixture is run separately for the developer smoke; the analyzer does not execute any code. No user-specified commands or analyzed repository code are executed. Actual relative source locations, counts, limitations and automated interaction times are recorded, not raw logs. These are two examples, not generalized accuracy or performance measurements.

## Audited v0.4 performance and near-limit API stress

    python -m benchmarks.audit_performance --files 2400 --repeats 3 --padding-bytes 6000
    node --experimental-strip-types benchmarks/audit_trace.mjs
    python -m benchmarks.audit_api_stress --files 2400 --padding-bytes 6000

The first command compares two synthetic captured file maps through the
actual graph engine. With an explicitly selected earlier RepoLens checkout
(use --engine-root as the earlier local version), it can reproduce a paired
baseline without running any analyzed repository. The second runs the
browser-only parser on 50 synthetic trace frames and 2,500 paths; the last
generates a disposable source repository, imports it through the actual API,
captures and analyzes the working folder, rejects a stale prepared key and
tests continued health/immutability. Only the analyzer's fixed worker
executes. No generated source is run, no model is called, and no private
project is involved. See [audit results](v04-audit-performance-results.json)
and [audit report](../docs/AUDIT_v040.md) for scope and measured timings.

## Architecture Atlas v0.6

To reproduce the near-limit real local API benchmark, run from the project root after installing Python dependencies: `PYTHONPATH=. python benchmarks/atlas_stress.py --output benchmarks/v06-atlas-stress-results.json` (on Windows set PYTHONPATH to the project root first). The generated source is not executed. The benchmark records exact engine hashes, three timings, response size, deterministic report equality and stale revision rejection. See docs/VERIFICATION.md for limitations.
