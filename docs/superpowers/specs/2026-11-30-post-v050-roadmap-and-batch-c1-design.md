# Post-v0.5.0 Vision & Track 1A / Batch C1 Design

Date: 2026-11-30
Status: Approved in brainstorming — awaiting user review of written spec before implementation planning.

## Intent and Why

Memelang v0.5.0-beta completed the entire original bootstrap ladder (all deliverables in `docs/roadmap.md` checked off; self-hosted static native compiler + `memelang` driver). With zero Python and zero external runtime required to compile and run core Memelang programs, the next horizon extends the roadmap into a self-sufficient, single-binary, zero-GUI, zero-external-LLM terminal ecosystem written in Memelang itself, beginning execution with **Track 1 (Native Compiler Parity & Systems Primitives)**.

Every post-v0.5.0 decision continues to answer the two core language tests:
1. **Jumping in must be as easy as possible** — minimal dependencies, single-binary distribution, zero external LLM or Python runtime required.
2. **Writing code must be as easy as possible** — English surface, zero ceremony, deterministic static verification, and full control when needed.

## User-Locked Architectural Decisions

1. **Starting track**: **Track 1 — Native Compiler Parity & Systems Primitives** (staged parity batches first, then demand-driven systems primitive waves delivered right before each flagship consumer).
2. **Workbench shape**: **Terminal-only workbench** — `memesh` (Memeshell) + `meme-tui` (full Compiler TUI IDE in the terminal), zero GUI dependencies, single native binary.
3. **Native Neural Network Compiler (`meme-nn`)**: Purpose-built small neural frontend translating free-form English -> canonical Memelang / typed IR, with **both inference and training written natively in Memelang/C** (completely replacing external open-weight LLMs and Python dictation), strictly gated by the deterministic parser, static verifier, and ambiguity-halt.
4. **Existing non-negotiables preserved** (per `AGENTS.md`):
   - The deterministic heuristic/native parser is the single source of truth; no LLM-only or neural-only language features.
   - The error channel is `Optional<T>`, not `Result<T, E>`.
   - The C++ reference contract remains `g++ -std=c++20`.
   - The 7-artifact rule (schema, verifier, canonical decompiler, all six codegens, parity tests, parser/prompt rules, docs + locked example) applies to every genuinely new language construct (Waves S1–S3). Native parity batches (C1–C3) port already-specified constructs verified against the Python reference compiler oracle.
   - Work inside `projects/<submodule>` happens inside the submodule repository, never edited loosely from the umbrella.
   - Agents never commit; the coordinator verifies and commits.

## Horizon 2 Architecture & Decomposition (v0.6 -> v1.0)

Horizon 2 decomposes into four sequential tracks. Tracks 2, 3, and 4 each get their own dedicated spec -> plan -> implementation cycle when reached; this spec locks the overall roadmap architecture and details **Track 1A / Batch C1**.

### Track 1 — v0.6: Native Compiler Parity & Systems Primitives

- **Track 1A (Existing-language native parity, 3 oracle-verified batches in `meme-transpiler-c` + synced `meme-transpiler`)**:
  - **Batch C1 (Correctness & Core Builtins)**: Bounds-checked list indexing, `check` opaque-statement refusal, `List` `contains` static rejection, string/char builtins (`starts with`, `ends with`, `upper`, `lower`, `replace`, `is digit`, `is upper`, `is lower`, `number of`, `character of`), `integer value of` (+ `or else`), `float of`, and compound assignments (`subtract`, `multiply`, `divide`). Detailed in the section below.
  - **Batch C2 (Maps, Sets, JSON & Control Flow)**: `Map<K, V>` end-to-end, set literals + `remove from set`, `read json file ... as List<T>`, `write List<Record> as json`, `sort`, `filter`, and `match`/`when`/`otherwise`.
  - **Batch C3 (Filesystem, Env & Modules)**: `environment variable`, `current epoch seconds`, `read lines from file`, `append`/`copy`/`move`/`rename file`, `create directory`, `list files in`, `fail with`, parent-relative `use`, and keyword-named functions.
- **Track 1B (New systems primitives — 7-artifact rule in umbrella `src/memelang/` + native `meme-transpiler-c`, delivered just-in-time right before each consumer)**:
  - **Wave S1 (for Memeshell)**: subprocess execution (captured stdout/stderr/exit code + interactive passthrough), `current directory` / `change directory`, `set environment variable`, and EOF-aware `read line`.
  - **Wave S2 (for Compiler TUI)**: raw TTY mode, terminal dimensions, key input, non-newline write, and millisecond sleep.
  - **Wave S3 (for Native Neural Compiler)**: transcendental math (`exp`, `log`, `sqrt`, `tanh`, `pow`), seeded PRNG, and binary byte/float buffer I/O.

### Track 2 — v0.7: Memeshell (`memesh`)

An interactive Memelang REPL and plain-English shell-scripting environment (`#!/usr/bin/env memesh`), written in Memelang: evaluate statements interactively, compose process pipelines, manage cwd/env/filesystem workflows, and execute `.meme` scripts natively in the caller's working directory.

### Track 3 — v0.8: Terminal IDE & Compiler TUI (`meme-tui`)

A single-binary, zero-GUI-dependency terminal workbench written in Memelang: multi-file editor, live lex/parse/type-check/ambiguity-halt inspector, canonical-form preview, integrated compile/run output, and an embedded Memeshell pane.

### Track 4 — v0.9 -> v1.0: Native Neural Network Compiler (`meme-nn`)

A purpose-built compact neural frontend translating free-form English -> canonical Memelang / typed IR, with **both inference and training written natively in Memelang/C** (zero Python, zero external ML frameworks, zero external open-weight LLM runtime). Every neural output is strictly gated by the deterministic parser, static verifier, and ambiguity-halt before code generation or execution.

## Track 1A / Batch C1 Detailed Specification

### Prerequisite: Submodule Sync

Local `projects/meme-transpiler-c` is currently at `20fbd0e`, behind upstream `origin/master` (Batch B `3e850d3`, already synced into `projects/meme-transpiler` at `ce56148`). Batch C1 implementation MUST start by syncing `projects/meme-transpiler-c` with `origin/master` so changes layer cleanly onto the v0.5.0-beta codebase.

### Explicit Scope Guard

`abs`, `min`, `max`, `floor`, `ceil`, and `round` are **not** in `src/memelang/ir/schema.py` yet, so they are intentionally excluded from Batch C1 (and belong to Wave S3 / future 7-artifact math work, not parity). Batch C1 ports **only** constructs that already exist in `src/memelang/ir/schema.py`, `src/memelang/analyzer/verifier.py`, and `src/memelang/codegen/c_gen.py`.

### Component 1 — Correctness & Safety Fixes (3 items)

1. **Bounds-checked list indexing**:
   - Emit `_meme_list_<T>_get(list, idx)` matching `src/memelang/codegen/c_gen.py` (rejecting `idx < 0 || idx >= list.len` with an error message and exit code 1) instead of unchecked `list.data[idx]`.
   - Maintain identical runtime behavior for valid indices and out-of-bounds failures across the reference C backend and native `transpiler_c_bin`.
2. **`check` silent-skip refusal**:
   - Update `checker.meme` to emit a `TypeError` whenever an `"opaque"` statement or expression AST node is encountered so `memelang check` fails with exit code 1 instead of silently skipping unrecognized syntax and reporting `OK`.
3. **`List` `contains` static rejection**:
   - Update `checker.meme` to reject `contains` on `List<T>` with a `TypeError` (matching `src/memelang/analyzer/verifier.py`, where `contains` is valid only on `String`, `Set<T>`, and `Map<K, V>`), removing the broken emission of undeclared `_meme_list_<T>_contains` in `cgen.meme`.

### Component 2 — String & Character Builtins (10 items)

All semantics and signatures match `src/memelang/analyzer/verifier.py` and `src/memelang/codegen/c_gen.py`:

- **Binary infix (`Bool`)**:
  - `s starts with pre` -> `_meme_starts_with(s, pre)` (case-sensitive prefix test).
  - `s ends with suf` -> `_meme_ends_with_ci(s, suf)` (case-insensitive suffix test, matching `c_gen.py`).
- **Prefix / unary**:
  - `upper s` -> `_meme_str_upper(s)` (`String -> String`).
  - `lower s` -> `_meme_str_lower(s)` (`String -> String`).
  - `is digit c` -> `_meme_is_digit(c)` (`String -> Bool`, ASCII single-char digit predicate matching `c_gen.py`).
  - `is upper c` -> `_meme_is_upper(c)` (`String -> Bool`, ASCII single-char uppercase predicate matching `c_gen.py`).
  - `is lower c` -> `_meme_is_lower(c)` (`String -> Bool`, ASCII single-char lowercase predicate matching `c_gen.py`).
  - `number of s` -> `_meme_number_of(s)` (`String -> Int`, byte/codepoint value matching `c_gen.py`).
  - `character of n` -> `_meme_character_of(n)` (`Int -> String`, single-character string matching `c_gen.py`).
- **Multi-part (`String`)**:
  - `replace old with new in s` -> `_meme_str_replace(s, old, new)`.

### Component 3 — Numeric Conversions & Compound Assignment (6 items)

- **`integer value of s`** (`String -> Int`):
  - Parses trimmed ASCII decimal integer via `_meme_parse_int(s)`, printing an error and exiting with code 1 on invalid input (matching `c_gen.py`).
- **`integer value of s or else d`** (`String, Int -> Int`):
  - Attempts parse via `_meme_try_parse_int(s, &_val)` and evaluates fallback `d` lazily only when parsing fails (matching `c_gen.py`).
- **`float of n`** (`Int -> Float`):
  - Emits `((double)(n))` with static type checking requiring `Int` operand.
- **Compound assignment statements** (`subtract <e> from <x>`, `multiply <x> by <e>`, `divide <x> by <e>`):
  - Type-checked in `checker.meme` on numeric (`Int` or `Float`) targets with compatible RHS types, matching `src/memelang/analyzer/verifier.py`.
  - Emitted as `-=`, `*=`, `/=` in `cgen.meme` matching `src/memelang/codegen/c_gen.py`.

### Boundaries & Ground Rules

- **Additive-only frontend edits**: `expr.meme`, `stmt.meme`, and `checker.meme` receive additive statement/expression/type-check cases following existing patterns (no broad refactoring of vendored modules).
- **ASCII discipline**: All strings inside `.meme` sources must remain strictly ASCII (the vendored lexer cannot tokenize non-ASCII characters such as em-dashes).
- **Two-repo sync**: Implement and verify in `projects/meme-transpiler-c` first, then sync the vendored frontend (`expr.meme`, `stmt.meme`, `checker.meme`) and matching Python emitters to `projects/meme-transpiler`.

### Verification Contract

1. **C-target oracle parity**: Dedicated Batch C1 oracle probe program(s) compiled via both `uv run meme compile --provider heuristic --target c` and `./transpiler_c_bin transpile`, executed in isolated per-target scratch directories, must produce byte-identical stdout and identical exit codes for both happy paths and error paths (out-of-bounds list index, invalid `integer value of`, `opaque` rejection in `check`, and `List` `contains` static rejection).
2. **Reflexive proof**: The newly built `transpiler_c_bin` compiles all of its own modules and emits byte-identical C; all existing oracle benchmark programs remain 0-diff.
3. **Python-target oracle parity**: After syncing `projects/meme-transpiler`, run the same Batch C1 probe(s) through the Python transpiler oracle (`meme compile --target python` vs `transpiler_bin transpile`).
4. **Umbrella test suite**: `uv run pytest -q` remains green.
