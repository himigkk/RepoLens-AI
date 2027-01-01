# Contributing to RepoLens AI

Please report a reproducible problem or propose an improvement before large changes. Do not upload proprietary repositories, secrets, or model prompts containing confidential code in issues.

## Development
- Install Python 3.11+ and Node.js 22.
- Create a virtual environment; install requirements.txt.
- In frontend, run npm ci and npm run dev; run python -m repolens separately.
- Run python -m unittest discover -s tests -v and npm run build before submitting.
- Add tests for changed behavior; use synthetic sources, not confidential code.
- Preserve read-only ingestion, loopback-only model access, size limits and truthful citations.
- Update both READMEs when changing setup or user-visible behavior.

Keep PRs focused. Explain why the change is needed, how it was verified, and known limitations. Be respectful and constructive.

See [maintainer workflow](docs/MAINTAINERS.md), [tester guide](docs/TESTER_GUIDE.md) and [repository instructions](AGENTS.md). Use the model-free review CLI on synthetic fixtures for reproducible reports. Review generated patches and reports before publishing. See [community expectations](CODE_OF_CONDUCT.md).
