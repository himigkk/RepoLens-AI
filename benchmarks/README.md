# Exploratory evidence retrieval benchmark

This is a small, hand-authored regression set of 16 Russian questions about the specific public **v0.1.0** source snapshot. It measures whether the returned top-k excerpts contain a previously marked source line, not LLM answer accuracy and not general performance on other repositories.

Run a local v0.2 app in a separate temporary database (set REPOLENS_DB to a fresh path), then obtain and extract the published v0.1.0 release. Run from the v0.2 root using its Python environment:

    python benchmarks/retrieval_api.py --source /absolute/path/to/RepoLens-AI-v0.1.0 --out retrieval-text.json

To measure actual local semantic retrieval, use an installed embedding model. This explicitly sends accepted source chunks to that same-machine embedding server:

    python benchmarks/retrieval_api.py --source /absolute/path/to/RepoLens-AI-v0.1.0 --embedding-provider openai --embedding-endpoint http://127.0.0.1:1235/v1 --embedding-model qwen3-embed --out retrieval-semantic.json

Do not use a model endpoint that forwards data externally. No weights are bundled. First indexing may take several minutes on CPU. Remove the benchmark snapshot afterward in the UI. The benchmark reports target hits at top 1, 5 and 10; the gold source line ranges are tied to the v0.1.0 release and must be re-reviewed if you change the test corpus.
