# Contributing

Thank you for contributing to Memelang. This guide covers building from source,
running verification gates, language design invariants, and the review workflow.

---

## 1. Build from Source

Requires a POSIX environment and a C11 compiler (`gcc` or `clang`):

```bash
./scripts/build.sh
```

This compiles `bootstrap/selfhost/main.c` → `stage0`, transpiles
`compiler/main.meme` → `stage1.c` → `stage1` → `stage2.c`, verifies the
byte-identical fixed point (`seed == stage1 == stage2`), and builds
`build/bin/{memelang,memelang-compiler,memesh,meme-tui,meme-tools}`.

---

## 2. Verification Suites

Run these before submitting changes:

```bash
# Full native build + Stage 0->1->2 fixed point + all native oracles
./tests/run_all_native.sh

# ASan + UBSan sanitizer suite on emitted C11
./scripts/run_sanitizers.sh

# Compile and run every fenced ```meme block across docs/*.md
python3 ./scripts/verify_doc_snippets.py

# Validate site bundle export, headings, and relative doc links
python3 ./scripts/export_site_bundle.py --check

# All machine-checked CI/release gates together
./scripts/check_release_gates.sh --ci
```

---

## 3. Language Design Invariants

- **Deterministic parser is the single source of truth:** every language
  construct must parse and compile offline with zero LLM involvement.
- **Error channel is `Optional<T>`** — never `Result<T, E>`.
- **Existing `corpus/` outputs must never change.**
- **Single shared frontend:** `compiler/frontend/` is the sole copy of the
  frontend modules. Never duplicate or vendor `lexer.meme`, `expr.meme`,
  `stmt.meme`, or `checker.meme`.
- **Clean repo root:** tests and scripts must isolate temporary outputs inside
  temp directories — never leave stray `*.json`, `*.log`, `*.txt`, or
  `build.lock` files in the repo root.
- **7-artifact rule:** every new language feature ships schema, verifier,
  canonical emitter, codegen, parity/security tests, parser rules, and docs
  plus a locked example in `corpus/`.

---

## 4. Milestone Review Gate (Before Tagging)

Before tagging any milestone release, run and pass all three independent
reviews in order:

1. **Code Review** — correctness, edge cases, native parity, docs accuracy.
2. **Streamline Review** — dead code, duplication, algorithmic bottlenecks,
   maintainability.
3. **Security Review** — memory/bounds/overflow safety, injection,
   symlink/path hardening, process/signal/fd safety.

Fix all blocking findings, re-verify the full suite (and rebuild the bootstrap
seed if compiler sources changed), and only then tag. See
[Releasing](RELEASING.md) for the release command checklist.

---

## 5. Legacy Python Workshop (Quarantined)

The original Python reference compiler lives in `legacy/python-workshop/` as a
development oracle and optional LLM-dictation workbench until planned
retirement at `v1.0.0`. It is **not** attached to releases or PyPI.

```bash
uv run --project legacy/python-workshop python -m pytest -q
uv run --project legacy/python-workshop python legacy/python-workshop/scripts/run_corpus.py --all-targets
```

When changing shared language syntax or module-path rules, keep the legacy
oracle synchronized until `v1.0.0` retirement. Note that the reference C++
backend contract is `g++ -std=c++20`.
