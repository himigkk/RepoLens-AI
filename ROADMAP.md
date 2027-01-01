# Roadmap

## v0.1.0 release candidate
- [x] Local / GitHub snapshot import and bounded text indexing
- [x] SQLite FTS5 retrieval and source ranges
- [x] Local Ollama and OpenAI-compatible endpoints
- [x] Chat, AI architecture/review/docs modes
- [x] Static Python heuristics and repository overview
- [x] React/TypeScript/Tailwind UI with source viewer and themes
- [x] Documentation, tests, CI configuration, demo
- [x] Owner approval
- [ ] Public v0.1.0 release (after CI)
- [ ] Run the remote Windows/macOS CI matrix and verify the user’s installed model

## Proposed v0.2
- Incremental indexing, .gitignore support and configurable inclusion rules
- Optional local embeddings and hybrid retrieval, context budgeting by tokenizer
- Persistent multi-turn chat with source-aware follow-ups, streaming responses and cancellation
- Better symbol-aware chunking, dependency graphs, language-specific static checks
- Improved secret detection and optional encryption
- Desktop installer, accessibility and localization
- Performance benchmarks with public repositories

These are proposals, not promised shipped features.
