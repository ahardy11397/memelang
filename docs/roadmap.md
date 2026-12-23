# Memelang Roadmap

## Vision

Memelang started as a joke and is becoming a real language. The test every
decision must pass:

1. **Jumping in must be as easy as possible.** Minimal dependencies, minimal
   setup — nothing between "heard of Memelang" and "writing code".
2. **Writing code must be as easy as possible.** English surface, no ceremony,
   ultimate control for those who want it.

Ultimate control is NOT a rewrite-for-its-own-sake. "Rewrite the core in C"
is a means to the single-binary, zero-dependency end state, not a goal.

## The bootstrap ladder (how the vision gets built)

Instead of a big-bang rewrite, the compiler grows out of Python one component
at a time. Each rung is a working, shipped thing:

1. **DONE — Language closes its known limits** (2026-11-24, e45833b):
   recursive records via Optional, JSON record I/O with collections and
   nested records. Nothing in the language needs a workaround.
2. **DONE — Self-hosting step 1: Memelang tokenizer** through **canonical fixer / lock-check / parser / verifier / Python & C transpilers** (2026-11-25..2026-11-28): each rung grew the language and shrank the dependency on Python, proven across all six reference backends and real lockfiles.
3. **DONE — Static self-hosted compiler & reflexive proof** (v0.4.0-beta / v0.5.0-beta): the C transpiler compiles its own 9 modules to a single dependency-free native binary (`memelang-compiler`).
4. **Shipped end state & next horizon:** compiler shippable as a single native file (Python core now serves as the reference implementation and optional LLM-dictation workbench); Horizon 2 below tracks native parity, Memeshell, TUI, and native neural dictation.

## Deliverables on the roadmap

- [x] Six target backends with byte-parity guarantees (beta)
- [x] Ambiguity-halt + zero-LLM lockfile rebuilds (beta)
- [x] Native binaries via `meme build` (beta)
- [x] Known language limits closed (2026-11-24)
- [x] Memelang tokenizer (self-hosting step 1) — projects/meme-tokenizer, 23×6 green, self-tokenizes
- [x] Canonical checker (self-hosting step 2) — projects/meme-canonical-checker, 22×6 green, reads real lockfiles
- [x] Canonical fixer (self-hosting step 3) — projects/meme-canonical-fixer, 20×6 green, fix/preview with round-trip invariant
- [x] sha256 builtin (`sha256 of <text>`) — a7f862a, byte-identical hex digests on all six targets
- [x] Exact-freshness checker (self-hosting step 4) — projects/meme-lock-check, 20×6 green, all 39 real locks LOCKED-FRESH
- [x] Parser subset (self-hosting step 5) — projects/meme-parser, 28×6 green, parses its own source; expression grammar via precedence climbing
- [x] Canonical emitter (self-hosting step 6) — meme-parser `emit`, 47×6 green; parse(emit(parse(x)))==parse(x) invariant + idempotence, byte-identical output on all six
- [x] Unified pipeline CLI (self-hosting step 7) — projects/meme-tools, 24×6 green
- [x] Lock backfill — all offline-parseable examples locked (78dce29); remainder are LLM-voice by design, documented
- [x] Static type-checker, batch A (self-hosting step 8) — projects/meme-verify, 14×6 green, oracle-agrees with the real verifier
- [x] Verifier batch B (cross-module analysis, return paths, flow refinements) — 5bad059 + bump 25defaa, 34×6 green, 18-rule empirical evidence table
- [x] Harness subprocess timeout 15s → 60s — d16886d (big generated components need real -O2 compile time)
- [x] Copy-on-write list codegen for rust/cpp — 604d66f; value semantics kept (make_mut/clone-on-write), self-hosting benchmark 17.5s -> 0.134s (130x)
- [x] Codegen subset from IR (self-hosting step 10) — projects/meme-transpiler; python-target transpiler, oracle byte-identical vs the real backend on 7 programs
- [x] C-target transpiler (self-hosting step 11) — projects/meme-transpiler-c; oracle byte-identical vs the real C backend on all 7 canonical programs; zero parser gaps. Memelang now compiles to native executables through a Memelang-authored toolchain. Remaining reflexive step: compile the transpiler itself with its own C target.
- [x] THE REFLEXIVE PROOF (self-hosting step 12, final) — the C transpiler compiles its own 9 modules; the self-hosted binary emits byte-identical C and passes the 8/8 three-way oracle. The bootstrap ladder is complete: no Python in the shipped toolchain.
- [x] Transpiler batch B: format-with-decimals, parent-relative use, checker truth-up (both transpilers, evidence-table discipline)
- [x] SHIP THE BINARY: `memelang` driver + static self-hosted compiler attached to the v0.5.0-beta release — beta testers download and go (requires only `cc`)
- [x] Security hardening release (**v0.5.1-beta**, 2026-12-03): identifier/JSON injection & bounds checks, `O_NOFOLLOW` atomic file I/O across all 6 backends, symlink/traversal validation, depth limits, rebuilt static self-hosted compiler (fixed-point + 27/27 oracle), and hardening across 16 tooling and demo submodules

---

## Horizon 2: Self-Sufficient Ecosystem (v0.6 -> v1.0)

Now that the compiler self-hosts as a single static binary with zero Python, the next horizon grows Memelang into a complete, zero-dependency, terminal-native ecosystem — written in Memelang itself: full native compiler parity + systems primitives, an interactive English shell (`memesh`), a single-binary terminal IDE & compiler TUI (`meme-tui`), and a completely natively written neural network compiler (`meme-nn`, both inference and training in Memelang/C) that replaces external open-weight LLMs while remaining strictly gated by the deterministic parser, static verifier, and ambiguity-halt.

Design spec: [2026-11-30-post-v050-roadmap-and-batch-c1-design.md](superpowers/specs/2026-11-30-post-v050-roadmap-and-batch-c1-design.md).

### v0.6 — Native Compiler Parity & Systems Primitives (Track 1) — shipped as v0.6.0-beta (2026-12-08)

- [x] Native parity Batch C1: correctness fixes (list bounds checking, `check` opaque refusal, `List` `contains` static rejection), string/char builtins (`starts with`, `ends with`, `upper`, `lower`, `replace`, `is digit`, `is upper`, `is lower`, `number of`, `character of`), `integer value of` (+ `or else`), `float of`, compound assignments (`subtract`/`multiply`/`divide`) — 21/21 C oracle + 9-module reflexive proof + Python transpiler sync
- [x] Native parity Batch C2: `Map<K, V>` end-to-end, `empty Set<T>` + `remove from set` (set literals statically refused), `read json file ... as List<T>`, `write List<Record> as json`, `sort`, `filter`, `match`/`when`/`otherwise` — C oracle + Python transpiler sync + COW lists
- [x] Native parity Batch C3: filesystem, env & time (`environment variable`, `current epoch seconds`, `read lines from file`, `append`/`copy`/`move`/`rename file`, `create directory`, `list files in`, `fail with`), keyword-named functions — 76/76 C oracle + 11/11 Python C3 oracle + 2GB-capped Stage 1/2 reflexive proof + Python transpiler sync
- [x] Systems Wave S1 (7-artifact rule + native, for Memeshell): subprocess execution (`run command` / `ProcessResult` + `run interactive`), `current directory` / `change directory` / `try change directory`, `set environment variable`, EOF-aware `read line or else ...` — 133/133 Wave S1 targeted tests + 95/95 C oracle + 19/19 Python Wave S1 oracle + 6/6 `meme-transpiler` `meme test` + 2GB-capped Stage 1/2 reflexive proof + Python transpiler sync

### v0.7 — Memeshell (`memesh`, Track 2) — shipped as v0.7.0-beta (2026-12-15)

- [x] Interactive Memelang REPL & English shell-scripting runner (`#!/usr/bin/env memesh`), process pipelines, cwd/env/filesystem workflows — written in Memelang ([projects/memesh](projects/memesh), static stripped `dist/memesh`, `5/5` unit suites + `46/46` parity/integration oracle, passed 3-gate + independent code & security audits)

### v0.8 — Terminal IDE & Compiler TUI (`meme-tui`, Track 3)

- [x] Systems Wave S2 (7-artifact rule + native, for TUI): raw TTY mode, terminal dimensions, key input, non-newline write, millisecond sleep
- [ ] Single-binary terminal IDE & compiler TUI written in Memelang (zero GUI dependencies): multi-file editor, live parse/type-check/ambiguity-halt inspector, canonical-form preview, build/run output, embedded Memeshell pane

### v0.9 -> v1.0 — Native Neural Network Compiler (`meme-nn`, Track 4)

- [ ] Systems Wave S3 (7-artifact rule + native, for neural runtime): transcendental math (`exp`, `log`, `sqrt`, `tanh`, `pow`), seeded PRNG, binary byte/float buffer I/O
- [ ] Native tensor/autodiff & training + inference engine written in Memelang/C (zero Python, zero external ML frameworks)
- [ ] Purpose-built small neural frontend (free-form English -> canonical Memelang / typed IR) replacing external open-weight LLMs completely, strictly gated by the deterministic parser, static verifier, and ambiguity-halt

### Systems primitives backlog — REQUIRED before v1.0 (auto-file port gap analysis, 2026-12-09)

Derived from a module-by-module comparison against the Python `auto-file` tool
(detector, understander, taxonomy, naming, executor, dispatcher, audit, cli).
Binding rule: **the v1.0 release does not ship until every item in this
section is done** (implemented natively under the 7-artifact rule, or an
explicitly endorsed interim/subprocess pattern is recorded here). Gaps
already covered by tracked waves: millisecond sleep (Wave S2), raw TTY
(Wave S2), binary byte/float buffer I/O (Wave S3).

- [ ] Systems Wave S4 — date & time: calendar-date parsing/formatting from
  epoch seconds, civil-date arithmetic, filename date templates (unblocks
  auto-file `normalize_date_string` and date-suffixed naming)
- [ ] Extended pattern matching: a bounded regex subset (or richer string
  verbs) for slug sanitization and pattern routing — no regex exists today
- [ ] File watching: inotify-backed event API; documented interim pattern of
  `list files in` + `current epoch seconds` polling after Wave S2 (unblocks
  the auto-file-watch service)
- [ ] HTTP client / sockets: minimal HTTP client for local REST endpoints
  (llama-server health + completion calls); endorsed interim pattern per Wave
  S1 is `run command ["curl", ...]`
- [ ] SQLite bindings: transactional storage for the audit ledger; endorsed
  interim patterns are a native JSON `List<Record>` ledger (works since Batch
  C2) or a `sqlite3` subprocess
- [ ] Concurrency: threads/async or process-level parallel pipelines for
  server-lifecycle + concurrent pipeline work (understander stage)
- [ ] Signal handling / daemon lifecycle verbs for long-running services —
  or a documented systemd-owns-lifecycle pattern
- [ ] TTY color output: plain ANSI escape strings (no new primitive needed;
  rides on Wave S2 raw TTY + non-newline write)

Port decisions recorded (not waves): no YAML parser is planned — taxonomies
such as auto-file's `folder_structure.yaml` move to JSON (native since Batch
C2); no inline binary-format parsers (pypdf/pillow/mutagen equivalents) —
Wave S3 buffer I/O plus the endorsed `file`/`pdftotext`/`exiftool` subprocess
pattern per Wave S1 covers metadata extraction.

- [ ] v1.0 release: single native toolchain with offline deterministic compiler, Memeshell, terminal IDE/TUI, and native neural dictation frontend — gated on ALL systems waves (S1-S4) and every backlog item above being done
