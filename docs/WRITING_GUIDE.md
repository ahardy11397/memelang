# Writing Guide — Project Map & Documentation Index

Welcome to **Memelang** (`v0.8.2`): a statically-typed, self-hosted programming
language written in **plain English** that compiles to standalone native
binaries through C11. You write a `.meme` file; the compiler lexes and parses
it, checks types and module paths statically, and emits a single C11 source
file that your system C compiler turns into an executable.

There is **no Python, no interpreter, and no VM** anywhere in the shipped
native path. The compiler itself is written in Memelang and bootstraps to a
byte-identical fixed point from a committed Stage-0 C11 seed.

> In `v0.8.1`, the former monolithic `WRITING_GUIDE.md` was split into the
> focused, native-first pages indexed below. This page is the starting map.

---

## 1. Thirty-Second Tour

Install the native toolchain (needs only `cc` — `gcc` or `clang`):

```bash
curl -fsSL https://memelang.hardytech.us/install.sh | sh
```

Write `hello.meme`:

```meme
print "Hello, World!"
```

Run it, or ship a standalone binary:

```bash
./memelang run hello.meme
./memelang build hello.meme -o hello && ./hello
./memelang check hello.meme        # static type-check only
./memelang transpile hello.meme -o hello.c
```

The four driver commands (`run`, `build`, `check`, `transpile`) cover the whole
development loop. Programs run in your current working directory, and
`exit with code N` becomes the process exit code.

---

## 2. Design Boundaries

These decisions are user-locked and apply across every tool and backend:

- **Deterministic parser is the single source of truth.** Every construct
  parses and verifies offline with zero LLM involvement. Native Memelang uses
  **Canonical Structured English** (typed, colon-terminated blocks); the
  looser *Conversational Memelang* voice is confined to the quarantined
  `legacy/python-workshop/` toolchain and is retired at `v1.0.0`.
- **Errors are values, not exceptions:** `Optional<T>`, never `Result<T, E>`.
  Unwrap explicitly with `value of x` or `value of x or else <default>`.
- **Same behavior on every target:** deterministic sorted iteration, identical
  float formatting, identical exit codes and error text. The reference C++
  contract is `g++ -std=c++20`.
- **7-artifact rule:** every new language feature ships schema, verifier,
  canonical decompiler, all six codegens (Python, Rust, C++20, Go, C11, TS),
  parity/security tests, parser rules, docs, and a locked `corpus/` example —
  plus native parity in `compiler/frontend/` and `compiler/backend/`.
- **Milestone release gate:** Code → Streamline → Security reviews, in order.

---

## 3. Project Layout (`v0.8.1` Monorepo)

```text
compiler/
  frontend/      Single shared Memelang frontend (7 modules: ast, keywords,
                 lexer, expr, stmt, checker, emit) — no vendored duplicates
  backend/       C11 code generator (cgen.meme + cgen_prelude.meme runtime)
  driver/        Portable POSIX/macOS memelang CLI driver
  main.meme      Compiler entry point (check, transpile)
bootstrap/
  selfhost/main.c  Committed Stage-0 C11 bootstrap seed (seed == stage1 == stage2)
tools/
  meme-tools/    Native source pipeline (parse, emit, check, hash, lock)
  memesh/        Memeshell hybrid interactive shell & .meme/.msh script runner
  meme-tui/      Terminal IDE & live compiler inspector TUI
stdlib/          Reserved home for pure-Memelang standard library modules
corpus/          552 locked .meme programs (basics, cs101-cs106, advanced/,
                 fixtures/, manifests/) — existing outputs never change
tests/           Native verification suites & oracles (run_all_native.sh)
scripts/         build.sh, sanitizers, version sync, doc snippets, site export,
                 release gates
docs/            These public and engineering guides
legacy/
  python-workshop/  Quarantined Python reference compiler & 6-target workshop
```

`./scripts/build.sh` proves the reflexive fixed point
(`seed == stage1 == stage2`) and builds all five native tools:
`memelang`, `memelang-compiler`, `memesh`, `meme-tui`, and `meme-tools`.

---

## 4. Reading Paths

| If you want to… | Start here, then… |
|---|---|
| Install and write your first program | [Quick Start](quick-start.md) → [Language Tour](language-tour.md) |
| Look up exact syntax, types, or a builtin | [Language Reference](language-reference.md) → [Standard Library](standard-library.md) |
| Copy a working recipe | [Cookbook](cookbook.md) → `corpus/` (locked examples) |
| Use `memesh`, `meme-tui`, or `meme-tools` | [Toolchain Guide](toolchain.md) |
| Understand bootstrap, C11 runtime, and site sync | [Architecture](architecture.md) → [Security Model](security.md) |
| Build from source, run oracles, review a change | [Contributing](contributing.md) → [Releasing](RELEASING.md) |
| See what shipped and what is next | [Roadmap](roadmap.md) → [Showcase](SHOWCASE.md) |

---

## 5. Documentation Index

**Get Started**

- [Quick Start](quick-start.md) — install, Hello World, FizzBuzz, first multi-file app
- [Language Tour](language-tour.md) — guided walkthrough of Canonical Structured English
- [Cookbook](cookbook.md) — 21 verified native recipes

**Reference**

- [Language Reference](language-reference.md) — grammar, type system, static rules, `Optional<T>`, modules, Quick Rules Card
- [Standard Library](standard-library.md) — strings, collections, math, PRNG/CSPRNG, `Bytes`/Base64, `FloatBuffer`, files/metadata/monotonic clock, JSON, CLI/env, subprocesses, terminal control
- [Toolchain Guide](toolchain.md) — `memelang`, `memelang-compiler`, `memesh`, `meme-tui`, `meme-tools`

**Engineering & Project**

- [Architecture](architecture.md) — monorepo layout, shared frontend, Stage 0 → 1 → 2 fixed point, C11 runtime, site sync
- [Security Model](security.md) — bounds/depth caps, `O_NOFOLLOW` atomic I/O, symlink refusal, subprocess isolation, supply-chain gates
- [Contributing](contributing.md) — building from source, verification suites, 7-artifact rule, 3-gate reviews
- [Releasing](RELEASING.md) — asset contract, 10 machine-checked release gates, CI/CD workflows
- [Roadmap](roadmap.md) — completed milestones and upcoming systems waves
- [Showcase](SHOWCASE.md) — detached demo apps and archived bootstrap rungs

Full index: [docs/README.md](README.md). Every fenced ```` ```meme ```` example
in `docs/*.md` is compiled and executed by `scripts/verify_doc_snippets.py`.
