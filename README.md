# Memelang

[![Release](https://img.shields.io/github/v/release/ahardy11397/memelang?include_prereleases&label=release)](https://github.com/ahardy11397/memelang/releases/latest) [![Release Build](https://github.com/ahardy11397/memelang/actions/workflows/release.yml/badge.svg)](https://github.com/ahardy11397/memelang/actions/workflows/release.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE) [![Website](https://img.shields.io/badge/website-memelang.hardytech.us-2ea44f)](https://memelang.hardytech.us)

**Memelang** is an experimental programming language in which programs are written in **plain English**. You write a `.meme` file, the compiler parses your English into a strictly-typed Intermediate Representation, statically verifies it for type errors and unresolvable ambiguity, and emits a native executable. Current release: **v0.8.2**.

The shipped toolchain is **fully native**: the compiler itself is written in Memelang, transpiled to C by its own transpiler, and compiled to a static binary. There is no Python, no interpreter, and no VM anywhere in the path from source to executable. The only requirement beyond the compiler binary is any C compiler (`cc`) on your PATH.

---

## Download and run

### Install

- **One-line installer (native toolchain):**
  ```bash
  curl -fsSL https://memelang.hardytech.us/install.sh | sh
  ```
- **Direct tarball download (current Linux x86_64 release — no install step, no dependency manager):**
  ```bash
  curl -LO https://github.com/ahardy11397/memelang/releases/download/v0.8.2/memelang-v0.8.2-linux-x86_64.tar.gz
  tar xzf memelang-v0.8.2-linux-x86_64.tar.gz

  printf 'print "hello, world"\n' > hello.meme
  ./memelang run hello.meme
  ```
  The **v0.8.2** release ships tarballs plus `SHA256SUMS` for `linux-x86_64`, `linux-aarch64`, `macos-arm64`, and `macos-x86_64` (see [docs/RELEASING.md](docs/RELEASING.md)). The one-line installer detects your platform and verifies the checksum.
- **Python workshop (`meme` CLI — all 6 targets, `meme test`, lockfiles, LLM dictation):**
  source-only, run from a clone (the wheel/sdist are no longer attached to
  releases — the published toolchain is native-only):
  ```bash
  git clone https://github.com/ahardy11397/memelang.git
  cd memelang && uv sync --project legacy/python-workshop
  uv run --project legacy/python-workshop meme --help
  ```
  (Not on PyPI: PyPI rejects `memelang` as too similar to the existing
  `meme-lang` project, and `meme` is taken.)

Requirements for the native toolchain: **any C compiler as `cc` on PATH** (`gcc` or `clang`). Linux binaries are statically linked (no glibc version concerns); macOS binaries link against system libraries.

The tarball contains five files:

| File | What it is |
|---|---|
| `memelang` | The driver: `run` / `build` / `transpile` / `check` |
| `memelang-compiler` | The compiler — 100% compiled Memelang: a Memelang-authored lexer, parser, type-checker, and C11 code generator, transpiled to C by its own transpiler, then compiled with `cc` |
| `memesh` | Memeshell — static zero-Python, zero-`cc`-at-runtime hybrid interactive shell and `.meme` / `.msh` script runner, written in 100% Memelang |
| `meme-tui` | Terminal IDE and compiler inspector TUI written in 100% Memelang |
| `README.txt` | Version-matched quick-start and checksum/platform notes |

### The four commands

```bash
./memelang run prog.meme [args...]        # compile & run (program args and stdin are forwarded)
./memelang build prog.meme -o prog        # compile to a standalone native executable
./memelang transpile prog.meme -o prog.c  # emit C11 source only
./memelang check prog.meme [more.meme]    # static type-check only
```

- `run` and `build` transpile to C, invoke `cc` with `-std=c11 -O2` and link `-lm` (override the compiler with `MEMELANG_CC`, compile flags with `MEMELANG_CFLAGS`, and linker flags with `MEMELANG_LDFLAGS`; custom flags replace the defaults entirely), and execute — all in one step.
- Programs run in **your current directory**, so relative file paths behave the way you expect.
- `exit with code N` in your program becomes the process exit code.
- `check` takes multiple files; `transpile` resolves `use` module chains recursively into **one** amalgamated `.c` file.

### A 60-second tour

Write `fizzbuzz.meme`:

```meme
for i from 1 to 15:
    if i % 15 == 0:
        print "FizzBuzz"
    else if i % 3 == 0:
        print "Fizz"
    else if i % 5 == 0:
        print "Buzz"
    else:
        print i
```

Run it, build it, ship it:

```bash
./memelang run fizzbuzz.meme        # 1 2 Fizz 4 Buzz ... FizzBuzz
./memelang build fizzbuzz.meme -o fizzbuzz
./fizzbuzz                          # a real native binary — no runtime beyond libc
```

A program with records, modules, JSON, and file I/O — see the [Quick Start & Tutorial](docs/quick-start.md) for the full walkthrough.

---

## Documentation

| Guide | Description |
|---|---|
| [Writing Guide](docs/WRITING_GUIDE.md) | Project overview, reading paths, and the map of the full documentation set |
| [Quick Start](docs/quick-start.md) | Install, Hello World, FizzBuzz, and your first multi-file app |
| [Language Tour](docs/language-tour.md) | Guided walkthrough of Canonical Structured English |
| [Language Reference](docs/language-reference.md) | Grammar, types, operators, static rules, modules, and Quick Rules Card |
| [Standard Library](docs/standard-library.md) | Builtins for strings, collections, math, files, JSON, CLI, subprocesses, and terminals |
| [Toolchain Guide](docs/toolchain.md) | `memelang`, `memelang-compiler`, `memesh`, `meme-tui`, and `meme-tools` |
| [Cookbook](docs/cookbook.md) | 21 ready-to-copy verified native recipes |
| [Architecture](docs/architecture.md) | Self-hosted monorepo layout, fixed-point bootstrap, and C11 runtime |
| [Security Model](docs/security.md) | Bounds caps, `O_NOFOLLOW` atomic I/O, symlink refusal, and supply-chain gates |
| [Contributing](docs/contributing.md) | Building, verification suites, invariants, and 3-gate reviews |
| [Releasing](docs/RELEASING.md) | Asset contract, 10 release gates, CI/CD, and `memelang-site` sync |
| [Roadmap](docs/roadmap.md) | Completed milestones, 7-artifact rule, and upcoming systems waves |
| [Showcase](docs/SHOWCASE.md) | Detached standalone demo apps and archived bootstrap rungs |

Full index: [docs/README.md](docs/README.md).

---

## What the native compiler does (and doesn't) yet

The native toolchain covers the **core language**, and the docs are honest about the remaining gaps. Everything below is verified against the shipped v0.8.2 binary.

**Fully supported natively:**

- **Program shape:** top-level statements, typed and inferred `define`, `set ... to`, compound assignments (`add`, `subtract`, `multiply`, `divide ... by`), comments
- **Control flow:** `if` / `else if` / `else`, `match` / `when` / `otherwise`, `while`, `for i from a to b`, `for each x in ...` (with optional 0-based index forms), `break`, `continue`
- **Lists:** literals, bounds-checked indexing (`Error: list index out of range`, exit 1), copy-on-write refcounted value semantics, 2D lists (`List<List<T>>`), `add` / `append` to a list, `remove last item from`, `length of`, `sort <list> ascending` / `descending`, `filter <list> where ...`, sorted iteration
- **Sets & Maps:** set literals (`{5, 1, 5}`), `empty Set<T>` + `add` + `remove <item> from set` + `contains` + deterministic sorted iteration; `Map<K, V>` literals, indexing, assignment, `contains`, sorted key iteration, and map-aware JSON
- **Values & operators:** `Int` / `Float` / `Bool` / `String` arithmetic and comparisons (`+ - * / // %`, unary `-`), string concatenation; explicit `//` integer division (rejects `Float` statically)
- **Records:** user-defined typed records (including nested and self-referential `Optional<Record>` ones), constructors, field access and mutation, records as function parameters and returns
- **Optional values:** `nothing` / `optional <expr>` / `is nothing` / `value of x` / `value of x or else <default>`, `Optional` function returns
- **Strings & characters:** `length of string`, `char at`, `slice`, `split`, `join`, `index of`, `contains`, `starts with`, `ends with`, `upper`, `lower`, `replace`, `trim`, `text of` (`Int` → `String`), `integer value of` (+ `or else`, `String` → `Int`), `is letter`, `is digit`, `is upper`, `is lower`, `number of`, `character of`
- **I/O, process & terminal control:** `print`, `print error` (stderr), `print without newline`, `read <Type> with prompt "..."` and EOF-aware `read line or else ...` for stdin, `argument count` / `argument N` (argv), `run command` / `ProcessResult` / `run interactive`, `current directory`, `change directory`, `try change directory`, `environment variable`, `set environment variable`, `current epoch seconds`, `enter raw mode`, `exit raw mode`, `is terminal`, `terminal size` / `TerminalSize`, `read key` / `read key within <ms> milliseconds`, `sleep <ms> milliseconds`, `exit with code N`, `fail with`, `assert`
- **Files & JSON:** `write file`, `append ... to file`, `read string from file` (including `or else nothing` fallbacks), `read lines from file`, `file exists`, `delete file`, `copy` / `move` / `rename file`, `create directory`, `list files in`, `write <record|list-of-records> as json`, `read json record <T> from file ... or else nothing`, `read json records <T> ...`, `read json file ... as List<T>` (writes use atomic temp files with `O_NOFOLLOW` refusing symlink destinations; JSON integer parsing enforces finite 64-bit bounds)
- **Math & hashing (Wave S3A):** `float of`, `int of`, `math pi`, `abs`, `min`, `max`, `clamp`, `floor`, `ceil`, `round`, `sqrt`, `exp`, `log`, `tanh`, `sin`, `cos`, `pow`, `atan2`, `hypot`, `format <float> with N decimals` (deterministic half-away-from-zero), `sha256 of <text>`
- **Random & CSPRNG (Wave S3B):** deterministic SplitMix64 (`seed random with`, `random float`, `random float between ... and ...`, `random integer between ... and ...`) and isolated OS-backed CSPRNG (`secure random hex`, `secure random integer between ... and ...`, RFC 9562 `random uuid`)
- **Bytes & binary I/O (Wave S3C-1):** first-class CoW `Bytes` (`empty Bytes`, `bytes of size`, `bytes from string`/`list`, `string from bytes` strict UTF-8, `hex of bytes`, `slice bytes`, `length of bytes`, bytewise `==`/`!=`), streaming `sha256 of file` (64 KB chunks), NUL-safe symlink-hardened `read bytes from file` / chunked reads / atomic `write bytes`, and strict RFC 4648 `base64 encode` / `base64 decode`
- **FloatBuffer (Wave S3C-2):** first-class CoW contiguous IEEE 754 `f64` buffer (`empty FloatBuffer`, `float buffer of size`, `from list`/`list from`, little-endian `bytes from`/`from bytes`, `fill float buffer`, `slice float buffer`, `dot product of ... and ...`, `sum of float buffer`)
- **File metadata & monotonic clock (Wave S3D):** built-in `FileStat` record, `file stat` (`lstat`, non-following), `realpath of`, canonical symlink-safe `is within` containment, and `monotonic ms` (`monotonic milliseconds`)
- **Functions:** typed parameters and returns (including keyword-named functions), `call <fn>(...)`, forward references and mutual recursion
- **Modules:** `use <module>` for sibling and multi-segment parent-relative (`use ../common-lib/helpers`) files recursively (symlink segments in module paths are rejected); each module contains only functions, records, and `use` statements

**Not yet native** (the quarantined Python reference toolchain in [`legacy/python-workshop/`](legacy/python-workshop/) and the [appendix](#appendix-the-python-toolchain) cover these):

- **LLM dictation voice** — conversational programs (`class bank-account`, `define function ... with ...`) require the Python toolchain with an LLM provider. Native accepts **Canonical Structured English** only.
- **Nested 2D list indexed assignment** — `set grid[i][j] to v` (use row-variable reassignment natively; see [Language Reference](docs/language-reference.md))
- **Codegen beyond C** — Python/Rust/C++/Go/TypeScript backends, `meme test` test runner, `build.lock` lockfiles, ambiguity diagnostics with `--resolve`, and `meme explain` all live in the Python toolchain

Out-of-range list accesses are bounds-checked natively (`Error: list index out of range`, exit 1); negative literal indices are also rejected statically at check time in both toolchains.

New to the language? Start with **[docs/quick-start.md](docs/quick-start.md)**, explore the **[Language Tour](docs/language-tour.md)**, or browse copy-paste recipes in the **[Cookbook](docs/cookbook.md)** (full index at [docs/README.md](docs/README.md)).

---

## Why Memelang

Memelang is the first "meme language": **M**odern **E**nglish as a **M**odular
**E**xpressive **LANG**uage. Designing software still takes someone who knows
how to design software — that never changes. What changes is the ceremony: the
job of a programming language has always been to make writing complex software
as easy as possible, and Memelang takes that further by letting you write the
program in plain English.

### What makes it different

1. **Deterministic parsing of a nondeterministic input.** The compiler's job is to turn loose English into determinism: a strictly-typed IR, a static type-checker, and a code generator that refuses (rather than guesses) on anything it cannot resolve.
2. **Errors are values, not exceptions.** Absent files, failed lookups, and missing configuration flow through `Optional<T>`, checked statically. `value of x or else <default>` handles the absent case without panicking.
3. **One behavior, wherever it runs.** A program's output is defined by the language, not the backend: sorted deterministic iteration, identical float rendering (`format x with N decimals` uses half-away-from-zero rounding everywhere), identical exit-code semantics, identical error text.
4. **The toolchain is the language.** The compiler is not written in C and ported — it is written *in Memelang* and compiled by itself, which keeps the language honest: everything the compiler does, a Memelang program can do.

---

## Architecture (native path)

```text
[Canonical English Source (.meme)]
        │
        ▼
[Memelang lexer → parser → static type-checker]   ← all of it written in Memelang
        │
        ▼
[C11 code generator]                              ← also written in Memelang
        │
        ▼
[cc -O2 -lm]  →  native executable (no runtime beyond libc)
```

Every arrow above runs through compiled Memelang — the compiler binary transpiled itself to C and compiled itself with `cc`. The full reflexive proof (self-hosted transpiler emits byte-identical C across Stage 0 → 1 → 2) is documented in [docs/architecture.md](docs/architecture.md) and implemented under [`compiler/`](compiler/).

---

## Two voices

Memelang accepts two dialects:

- **Canonical Structured English** — typed, colon-terminated blocks (`function name(param: Type) -> RetType:`). This is the voice the **native compiler accepts**, fully offline, no model required.
- **Conversational Memelang** — looser English (`this runs in the shell`, `class bank-account`, `define function ... with ...`). Requires the **Python toolchain** with an LLM provider (local GGUF, Ollama, OpenAI-compatible server, or Gemini).

You can mix them in one file when using the Python toolchain; the native compiler accepts the canonical voice only. The [Language Reference](docs/language-reference.md) documents the full native surface.

---

## The toolchain is Memelang (self-hosting ladder)

Instead of a big-bang rewrite, the compiler grew out of Python one component at a time — each rung a working, shipped Memelang program:

| Rung | Component | Proof |
|---|---|---|
| 1–4 | Tokenizer, canonical checker, canonical fixer, lockfile freshness checker | all green across 6 targets; check real lockfiles and their own source |
| 5–7 | Recursive-descent parser, canonical emitter, unified pipeline CLI (`meme-tools`) | parses and re-emits its own source; `LOCKED-FRESH` / `DRIFTED` verdicts |
| 8–9 | Static type-checker | oracle-agrees with the reference verifier (byte-agreement confirmed) |
| 10–11 | Python-target and C-target transpilers | stdout byte-identical to the reference backends on the canonical suite |
| 12 | **The reflexive proof** | the C transpiler transpiles its own 9 modules; the self-hosted binary emits byte-identical C; the shipped `memelang-compiler` is that binary |

The end state — a compiler shippable as a single native file — shipped in v0.5.0-beta. In **v0.8.1**, all active tools were merged into one self-hosted monorepo on a **single shared frontend** (`compiler/frontend/`): `memelang`, `memelang-compiler`, `memesh`, `meme-tui`, and `meme-tools` are all built from source by [`scripts/build.sh`](scripts/build.sh). See [docs/roadmap.md](docs/roadmap.md) for the full history and [docs/SHOWCASE.md](docs/SHOWCASE.md) for the archived bootstrap rungs and standalone demo apps.

---

## Repository layout (`v0.8.1` monorepo)

Core toolchain code lives directly in this monorepo (`compiler/` and `tools/`), while the 12 standalone demo apps and 7 archived bootstrap rungs are indexed in [docs/SHOWCASE.md](docs/SHOWCASE.md):

| Path | What it is |
|---|---|
| [`compiler/`](compiler/) | Single shared Memelang frontend (`compiler/frontend/`), C11 backend (`compiler/backend/`), portable driver (`compiler/driver/memelang`), and compiler CLI (`compiler/main.meme`) |
| [`bootstrap/`](bootstrap/) | Committed Stage-0 C11 bootstrap seed (`bootstrap/selfhost/main.c`) |
| [`tools/meme-tools/`](tools/meme-tools/) | Unified native source pipeline (`parse`, `emit`, `check`, `hash`, `lock`) |
| [`tools/memesh/`](tools/memesh/) | Memeshell hybrid interactive shell & `.meme`/`.msh` script runner |
| [`tools/meme-tui/`](tools/meme-tui/) | Terminal IDE and live compiler inspector TUI |
| [`stdlib/`](stdlib/) | Reserved home for pure-Memelang standard library modules |
| [`corpus/`](corpus/) | 552 locked `.meme` programs (`hello.meme`, `fizzbuzz.meme`, `advanced/`, `cs101/`–`cs106/`, `fixtures/`, `manifests/`) |
| [`tests/`](tests/) | Native verification suites and oracles (`tests/run_all_native.sh`) |
| [`scripts/`](scripts/) | Build, sanitizers, version sync, doc snippet verification, site export, release gates |
| [`docs/`](docs/) | Public and engineering documentation (index: [docs/README.md](docs/README.md)) |
| [`legacy/python-workshop/`](legacy/python-workshop/) | Quarantined Python reference compiler (slated for `v1.0.0` retirement) |

Build and verify everything from source with `./scripts/build.sh` and `./tests/run_all_native.sh` (see [Contributing](docs/contributing.md)).

---

## The examples corpus

The [`corpus/`](corpus/) tree is the language's living idiom bank: 552 locked `.meme` programs spanning basics (`hello.meme`, `fizzbuzz.meme`, `random_sort_ambiguous.meme`), a six-course stress corpus (`corpus/cs101`–`cs106`), 47 advanced examples (`corpus/advanced/`), `corpus/524_build/`, and shared `fixtures/` + `manifests/`.

---

## Release history

- **v0.8.2 (2026-12-30) — Systems Wave S3: PRNG/CSPRNG, Bytes, FloatBuffer, FileStat & monotonic clock.** Shipped Wave S3B (seeded SplitMix64 PRNG and isolated OS-backed CSPRNG with `random uuid`), Wave S3C-1 (first-class CoW `Bytes`, NUL-safe symlink-hardened binary file I/O, streaming 64 KB `sha256 of file`, and strict RFC 4648 `base64 encode`/`decode`), Wave S3C-2 (first-class CoW contiguous IEEE 754 `FloatBuffer` with dot product, sum, fill, slice, and little-endian byte conversions), and Wave S3D (built-in `FileStat` / `lstat`, `realpath of`, canonical `is within` containment, and `monotonic ms` clock), plus 3-gate review hardening across native and all six reference targets.
- **v0.8.1 (2026-12-27) — Self-hosted monorepo, CI/CD & site-linked docs.** Collapsed the 23-submodule layout into one Memelang-first repository (`compiler/`, `bootstrap/`, `tools/`, `stdlib/`, `corpus/`, `tests/`, `docs/`) unified on a single shared frontend (`compiler/frontend/`), quarantined the Python reference compiler under `legacy/python-workshop/`, rebuilt `.github/workflows/{ci,release,sync-site}.yml` with 10 machine-checked release gates, and split the monolithic writing guide into 12 versioned, snippet-verified public docs synced automatically to `memelang.hardytech.us`.
- **v0.8.0-beta (2026-12-26) — Terminal IDE & Wave S3A math.** Shipped `meme-tui` (single-binary terminal IDE & compiler inspector built on Wave S2 primitives) and Wave S3A core/transcendental math builtins (`abs`, `min`, `max`, `clamp`, `floor`, `ceil`, `round`, `int of`, `math pi`, `sqrt`, `pow`, `exp`, `log`, `tanh`, `sin`, `cos`, `atan2`, `hypot`), 3-gate hardened.
- **v0.7.2-beta (2026-12-24) — Native IR embedding & v0.8.0 Batch 1 parity closeout.** Verifier-backed IR embedding in `meme-tools lock`; closed native parity for set literals (`{5, 1, 5}`), explicit integer division (`//`), and negative literal index rejection across all native and reference targets.
- **v0.7.0-beta (2026-12-15) — Track 2 Memeshell (`memesh`).** Shipped Memeshell (now [`tools/memesh/`](tools/memesh/)), a single static native binary hybrid interactive shell and `.meme` / `.msh` script runner written in 100% Memelang (vendored frontend byte-identical to `meme-transpiler-c`, JSON runtime, checked `int64` arithmetic, bounded-depth AST/value evaluators with `< 16 KB/level` `-O2` stack frames, `/usr/bin/env` + `/bin/sh -c --` bridge, and history persistence), verified across 3-gate + independent Code & Security hardening (`5/5` Memelang unit test suites, `46/46` compiled-vs-interpreted parity & interactive oracle checks). Umbrella suite: `962/962` non-`ts` tests passing (`959` sandboxed + `20/20` `test_llm_providers.py` unsandboxed; zero compiler source changes since `v0.6.0-beta`, `146` `[ts]` tests blocked on host `node` `libsimdjson.so.39`).
- **v0.6.0-beta (2026-12-08) — Track 1 native parity, Wave S1 systems primitives & 3-gate hardening.** Closed native compiler parity across Batches C1–C3 (bounds checking, string/char builtins, `Map<K, V>`, `Set<T>` removal, list `sort`/`filter`, `match`/`when`/`otherwise`, JSON list I/O, filesystem/env/time ops, keyword-named functions), shipped Wave S1 process control (`run command` / `ProcessResult`, `run interactive`, cwd/env control, EOF-aware `read line or else`), and passed Code → Streamline → Security release gates (C CoW refcounting fixes, recursive nested JSON record decoding, symlink/umask/signal/FIFO hardening, `O(N)` lexer + single-parse speedup reducing Stage 1/2 bootstrap to `0.718s`/`0.735s` and all 9 `selfhost/*.c` files to `1.806s`; `121/121` oracle green). Health: `1,108/1,108` tests green (`1,088` sandboxed + `20/20` `test_llm_providers.py` with CUDA libs).
- **v0.5.1-beta (2026-12-03) — security hardening.** Hardened identifier escaping, JSON schema/bounds validation, UTF-8 indexing, and atomic `O_NOFOLLOW` file I/O across the reference compiler and all six targets; rebuilt the static self-hosted `memelang-compiler` (9-module fixed point, 27/27 oracle green); tightened path scoping, SHA-256 lock verification, depth caps, and validation across 16 tooling and ecosystem submodules. Health: 961/961 tests verified green across the full run and targeted re-runs; release gate 230 × 6 targets + `meme test`, 0 failures.
- **v0.5.0-beta (2026-11-28) — download and go.** First release shipping the compiler as a static native binary: `memelang` driver + self-hosted `memelang-compiler`, beta-tested from a clean untar (30/30 stress loop). Health: 940 tests green; release gate 230 × 6 targets, 0 failures.
- **v0.4.0-beta (2026-11-28) — the reflexive proof.** The Memelang-authored C transpiler transpiled its own 9 modules to C; the resulting binary emits byte-identical C to the Python-built transpiler (sha256 match, independently reproduced) and passes the 8/8 three-way oracle. No Python anywhere in the shipped toolchain.
- **v0.3.x-beta (2026-11-25 → 2026-11-27).** Self-hosting rungs 1–11 shipped one by one (tokenizer → transpiler), language limits closed (recursive `Optional` records, JSON record I/O with collections), `sha256` builtin, copy-on-write list codegen (130× self-hosting speedup).

---

# Appendix: the Python toolchain

The native compiler above is the *product*. The Python toolchain in [`legacy/python-workshop/`](legacy/python-workshop/) is the *workshop* — the quarantined reference implementation in which the language is developed, the full grammar surface lives, and the extra capabilities (all six codegen backends, the test runner, lockfiles, LLM dictation) are implemented. It is slated for retirement at `v1.0.0` and is not attached to releases. If you only want to *use* Memelang, you never need this. If you want to extend the language, tune the verifier, or use any of the features listed as "not yet native", this is where they live.

### Install

```bash
git clone https://github.com/ahardy11397/memelang.git
cd memelang
uv sync --project legacy/python-workshop  # Python 3.13+; core deps are just pydantic and httpx
```

Optional extras: `uv sync --project legacy/python-workshop --extra local-gguf` (in-process GGUF dictation), `uv sync --project legacy/python-workshop --extra gemini` (Gemini cloud dictation).

### The full CLI

| Command | Description |
|---|---|
| `meme run` | Synthesize/load lockfile, compile, and execute on a target |
| `meme compile` | Compile a program to target source code (Python/Rust/C++/Go/C/TS) |
| `meme build` | Compile a program to a standalone native binary via the C11 backend |
| `meme test` | Run `test <name>:` blocks across `.meme` files on any target |
| `meme check` | Static type checking and verification |
| `meme explain` | Inspect canonical form and lock status |
| `meme pull` | Download the recommended local dictation model |

All commands work offline with `--provider heuristic` (the deterministic parser — the single source of truth; no network, no model). `meme build` and `meme test` default to it; `meme compile` / `run` / `check` / `explain` default to `--provider auto` (LLM first, heuristic fallback).

```bash
uv run --project legacy/python-workshop meme run corpus/fizzbuzz.meme --provider heuristic --target python
uv run --project legacy/python-workshop meme compile corpus/hello.meme --provider heuristic --target rust -o /tmp/opencode/hello.rs
rustc -O /tmp/opencode/hello.rs -o /tmp/opencode/hello && /tmp/opencode/hello
uv run --project legacy/python-workshop meme test legacy/python-workshop/tests/meme --target go
```

### Six targets, one program

Every program compiles to all six backends with **byte-identical stdout**:

| Flag | Target | Notes |
|---|---|---|
| `--target python` | Python 3 | reference backend |
| `--target rust` | Rust | standalone `rustc`-compilable source |
| `--target cpp` | C++20 | `g++ -std=c++20` |
| `--target go` | Go | `package main` / `func main` |
| `--target c` | C11 | `gcc -std=c11 -O2`, optional `-lm` |
| `--target ts` | TypeScript (Node.js) | `tsc --target es2022 --module node16` |

### LLM dictation providers

```bash
# Local GGUF (recommended — ~2 GB VRAM / CPU):
uv run --project legacy/python-workshop meme pull
uv run --project legacy/python-workshop meme run corpus/calc.meme --target rust

# Ollama:
uv run --project legacy/python-workshop meme run corpus/fizzbuzz.meme --provider ollama:qwen2.5-coder:3b --target rust

# OpenAI-compatible local server (llama-server, LM Studio, vLLM):
OPENAI_BASE_URL=http://127.0.0.1:8080/v1 uv run --project legacy/python-workshop meme compile app.meme --provider openai-local:qwen2.5-coder-3b --target cpp

# Cloud (Gemini):
GEMINI_API_KEY=... uv run --project legacy/python-workshop meme compile app.meme --provider gemini:gemini-2.5-flash --target rust
```

### Ambiguity: the compiler halts instead of guessing

If an English sentence has two readings, `meme` exits with code `2`, prints numbered candidate interpretations, and locks nothing. You resolve once with `--resolve ID=OPT`; the choice is then locked into `build.lock` forever:

```text
[Compiler Warning: Ambiguous Intent at Statement 2 (Line 3)]
  Did you mean:
    (1) Mutate `array` by sorting all elements in ascending order
        Canonical: sort array ascending
    (2) Clamp each item in `array` between bounds and sort ascending
        Canonical: clamp array between 1 and 10
                   sort array ascending
    ...
  Run with `--resolve 2=1` (or `--interactive`) to lock this choice into build.lock.
```

```bash
uv run --project legacy/python-workshop meme compile corpus/random_sort_ambiguous.meme --target rust --resolve 2=3
```

### Lockfiles: zero-LLM rebuilds

Compiling writes `build.lock`: a SHA-256 of the source plus the fully-resolved IR plus the **Canonical Structured English** decompilation of your program. Rebuilds read the lockfile — 0 ms inference latency, fully offline — so the same source always produces the same output, even if it was originally dictated to an LLM.

### Release gate (for contributors)

```bash
uv run --project legacy/python-workshop python -m pytest -q
uv run --project legacy/python-workshop python legacy/python-workshop/scripts/run_corpus.py --all-targets
```

For the native release gates, see [Contributing](docs/contributing.md) and [Releasing](docs/RELEASING.md).

### Extensibility: three axes

1. **`corpus/` axis** — `.meme` files with verified `.meme.lock` sidecars teach the compiler new phrasings (the BM25 retriever uses locked examples as few-shot demonstrations). To add an idiom: write the example, then `uv run --project legacy/python-workshop meme check corpus/.../my_idiom.meme --lockfile corpus/.../my_idiom.meme.lock`.
2. **Language axis** — in the native toolchain, `compiler/frontend/` and `compiler/backend/cgen.meme` define the parser, static verifier, canonical emitter, and C11 codegen; in the legacy workshop, the typed IR (`legacy/python-workshop/src/memelang/ir/`), verifier (`.../analyzer/`), and six codegen backends (`.../codegen/`) define the reference primitives and targets.
3. **Compiler LLM axis** — every frontend implements the same `LLMProvider` protocol and emits JSON-schema-constrained `SynthesisResult`, so a stronger model can be dropped in without touching the verifier, lockfile, or any backend.

Learn the language: start at [docs/quick-start.md](docs/quick-start.md) (index: [docs/README.md](docs/README.md)). Report issues: [github.com/ahardy11397/memelang/issues](https://github.com/ahardy11397/memelang/issues).

### License

Released under the [MIT License](LICENSE).
