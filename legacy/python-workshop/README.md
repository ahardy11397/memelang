# Memelang Legacy Python Workshop

Quarantined Python reference compiler, 6-target codegen oracle (Python, Rust,
C++20, Go, C11, TypeScript), test runner (`meme test`), lockfile toolchain, and
optional LLM-dictation workbench for **Memelang**.

The shipped Memelang product is the self-hosted native toolchain under
`compiler/` and `tools/` at the monorepo root. This package is retained
source-only (not published to GitHub Releases or PyPI) as a development oracle
until planned retirement at `v1.0.0`.

## Usage (from monorepo root)

```bash
uv sync --frozen --project legacy/python-workshop
uv run --project legacy/python-workshop meme --help
uv run --project legacy/python-workshop python -m pytest -q
uv run --project legacy/python-workshop python legacy/python-workshop/scripts/run_corpus.py --all-targets
```

See the monorepo [README.md](../../README.md) and
[docs/contributing.md](../../docs/contributing.md) for current documentation.
