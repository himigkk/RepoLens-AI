# Why Evidence Search?

During private planning of v0.2, an exploratory retrieval experiment on RepoLens itself and selected Python source files of pallets/itsdangerous tested 24 Russian questions, with target lines fixed in advance. The v0.1 lexical search retrieved target lines within the first ten model-context chunks for 5/24. A separate prototype using actual local Qwen3-Embedding-0.6B Q8_0 and the same underlying text chunks reached 20/24. Naive reciprocal-rank fusion was not better in that pilot. No code was sent to an external model, and the inspected repositories were not executed.

This is not overall model answer accuracy, not a standardized benchmark, and not a measured result for the final v0.2 release. It motivates optional semantic retrieval and source validation. Four-thread CPU cold indexing of the small prototype corpora took 301 s and 173 s respectively, making background indexing, caching and a lexical fallback important. Exact timings depend on hardware, model, input size and server configuration.

See the verification report for tests carried out on the actual candidate.

## Candidate measurement

The actual v0.2 app was then tested via its HTTP API on the public v0.1.0 release snapshot. On 16 Russian questions, lexical retrieval achieved 0/16 and the new semantic pipeline achieved 14/16 target-line hits within the first ten model-context excerpts. Hit@5 was 12/16. Cold CPU embedding indexing of 127 accepted chunks took about six minutes; it is optional and background-cached. See [VERIFICATION.md](VERIFICATION.md) and [the reproducible benchmark](../benchmarks/README.md).
