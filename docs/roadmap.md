# Memelang Roadmap

## Vision

Memelang started as a joke and is becoming the single language that powers **every project we build** — from CLIs, shells, TUIs, and background daemons to local neural tools, real-time computer vision, GPU compute, and formally verified systems.

Every design decision must pass three tests:

1. **Jumping in must be as easy as possible.** Minimal dependencies, single-binary distribution, zero setup friction.
2. **Writing and auditing code must be as easy as possible.** Plain-English canonical surface, zero ceremony, deterministic static verification, and full control when needed.
3. **Modern computing is first-class, not bolted on.** AI-era compiler repair loops, explicit capabilities/effects, data-race-free structured concurrency, data-oriented SoA/SIMD/GPU compute, and compile-time formal verification.

### Binding Design Boundaries (User-Locked)

- Deterministic heuristic/native parser is the single source of truth — zero LLM-only or neural-only language constructs.
- Error channel is `Optional<T>`, never `Result<T, E>`.
- Reference C++ contract is `g++ -std=c++20`.
- Keep the plain-English canonical surface (no symbol-dense operator soup) and nominal `record` types (paired with field-level JSON diagnostics, not structural typing).
- Every genuinely new language construct ships under the **7-artifact rule** (schema, verifier, canonical decompiler, all 6 codegens, parity/security tests, parser/prompt/GBNF rules, docs + locked example) **plus** native parity in the single shared frontend and C11 backend (`compiler/frontend/`, `compiler/backend/`) and the locked `corpus/`. The `v0.8.1` monorepo consolidation unified the former `projects/meme-transpiler-c` and `projects/meme-transpiler` parity targets into this tree; `legacy/python-workshop/` is retired at `v1.0.0`.
- Major milestones pass the **3-gate release review** in order: Code → Streamline → Security.

### The Three North-Star Targets (NLT `v2.0.0`)

| Target | Deadline | What "Done" Means |
|---|---|---|
| **Target 1: `memelang`** | Continuous → **`v2.0.0`** | Clean self-hosted monorepo, automated 4-platform native CI/CD, site-linked public docs (`memelang.hardytech.us`), flat-IR incremental-daemon/MCP compiler, effect-checked & Landlock-sandboxed, GPU-capable, contract + SMT + proof-kernel + CompCert-verified toolchain (`memelang`, `memesh`, `meme-tui` home-grown coding harness, and custom low-VRAM `meme-nn` coding model). |
| **Target 2: `auto-file`** | **`v1.0.0`** | 100% native Memelang port of `auto-file` (zero Python): 6-stage Detect → Dispatch → Extract → Understand → Route → Execute & Audit pipeline, streaming SHA-256 + magic-byte sniffing, Unicode/prompt-injection security, `LlamaServerManager`, JSON taxonomy, SQLite WAL audit ledger + verified rollback, `inotify` watcher daemon, and debounced `GraphifyUpdater` + localhost hardening proxy. |
| **Target 3: `all-seeing-eye`** | **`v2.0.0`** | 100% native Memelang port of `all-seeing-eye` (zero Python): zero-lag IP Webcam MJPEG + V4L2 USB camera ingestion, real-time GPU-accelerated YOLOv8n person/vehicle detection + smart parked-vehicle rejection, all 12 procedural/sprite eyes rendered at 30–60 FPS on SIMD/GPU buffers, concurrent MJPEG/snapshot stream server (`:8000`), authenticated live web dashboard (`:8090`), optional SDL3 fullscreen HDMI output, effect-declared & contract-verified. |

---

## Horizon 1: Bootstrap Ladder & Native Foundation (`v0.1` -> `v0.7.1-beta`) — SHIPPED

Instead of a big-bang rewrite, the compiler grew out of Python one shipped component at a time until it compiled itself with zero Python in the path.

- [x] **`v0.1` – `v0.3.x-beta` — Core Language & Self-Hosting Rungs 1–11:** Six reference backends with byte-parity guarantees, ambiguity-halt + zero-LLM `build.lock`, recursive `Optional<Record>`, JSON record I/O with collections, `sha256 of <text>`, CoW list codegen (130× speedup), and Memelang-authored tokenizer, canonical checker/fixer, lock freshness checker, parser, canonical emitter, pipeline CLI (`meme-tools`), static type-checker (`meme-verify`), Python transpiler, and C transpiler.
- [x] **`v0.4.0-beta` — The Reflexive Proof (Rung 12):** Self-hosted C transpiler compiles its own 9 modules and emits byte-identical C to the reference toolchain (sha256 fixed point, 8/8 three-way oracle).
- [x] **`v0.5.0-beta` — Single-Binary Native Toolchain:** Shipped static `memelang` driver + `memelang-compiler` binary (requires only `cc`).
- [x] **`v0.5.1-beta` — Security Hardening:** Identifier/JSON injection & bounds checks, `O_NOFOLLOW` atomic file I/O across all 6 targets, symlink/traversal validation, depth limits, rebuilt static self-hosted compiler (27/27 oracle), and hardening across 16 submodules.
- [x] **`v0.6.0-beta` — Track 1 Native Parity (Batches C1–C3) & Systems Wave S1:** Full native parity (bounds checking, string/char builtins, `Map<K, V>`, `Set<T>` removal, `sort`/`filter`, `match`/`when`/`otherwise`, JSON list I/O, filesystem/env/time ops, keyword-named functions) plus Wave S1 (`run command` / `ProcessResult`, `run interactive`, `current directory` / `change directory` / `try change directory`, `set environment variable`, EOF-aware `read line or else`).
- [x] **`v0.7.0-beta` — Memeshell (`memesh`):** Single static native binary hybrid interactive shell and `.meme`/`.msh` script runner written in 100% Memelang (now `tools/memesh/`; `5/5` unit suites + `46/46` parity/integration oracle, 3-gate hardened).
- [x] **`v0.7.1-beta` — Systems Wave S2 (Terminal Control, Key Input & Timing):** `enter raw mode`, `exit raw mode`, `is terminal`, `terminal size` (`TerminalSize`), decoded `read key` / `read key within <ms> milliseconds`, `print without newline`, `sleep <ms> milliseconds` across all 6 targets + native transpilers, 3-gate hardened.

---

## Horizon 2: Self-Sufficient Ecosystem & Target 2 (`auto-file`) (`v0.8.0` -> `v1.0.0`)

Every release below closes concrete gaps from the live `memelang` and `auto-file` audits so that **`auto-file` ships 100% natively in Memelang at `v1.0.0`** alongside the complete terminal-native Memelang workbench.

### `v0.8.0` — Terminal IDE & Compiler TUI (`meme-tui`) + Core Native Parity Closeout

- [x] Close remaining core native-vs-Python parity gaps — set literals (`{...}`), explicit integer division (`//`), and negative literal index static rejection — shipped end-to-end across all six reference targets, both native transpilers, and the rebuilt static compiler (v0.8.0 Batch 1)
- [x] Native IR embedding for `meme-tools lock` (shipped in `v0.7.2-beta` — verifier-backed, single-entry Pydantic-identical lock writer, 3-gate hardened)
- [x] Ship **`meme-tui`**: single-binary, zero-GUI terminal IDE & compiler TUI written in Memelang — multi-file editor, live lex/parse/type-check/ambiguity-halt inspector, canonical-form preview, integrated build/run output, and embedded `memesh` pane (built on Wave S2)

### `v0.8.1` — Self-Hosted Monorepo Reorganization, CI/CD Pipelines, Release Criteria & Site-Linked Docs

*Retires the Python-hosted umbrella sprawl before Waves S3–S6 so every subsequent feature lands once in a single, clean, self-hosted repository.*

- [x] **Self-hosted monorepo reorganization:** collapse the 23-submodule layout into a clean Memelang-first tree (`compiler/`, `bootstrap/`, `tools/`, `stdlib/`, `tests/`, `corpus/`, `docs/`):
  - Merge the 4 active core toolchain repos (`meme-transpiler-c`, `meme-tools`, `memesh`, `meme-tui`) with history preserved and unify them onto one shared Memelang frontend (eliminating vendored duplicate copies of `lexer`/`expr`/`stmt`/`checker`)
  - Archive the 7 superseded bootstrap-ladder rungs (`meme-tokenizer` through `meme-transpiler`) and detach the 12 standalone demo apps into an external showcase index (`docs/SHOWCASE.md`)
  - Quarantine the legacy Python reference compiler (`src/memelang/`, `pyproject.toml`, `uv.lock`, pytest) under `legacy/python-workshop/` until `v1.0.0` retirement
  - Eliminate stray root test artifacts (`*.json`, `*.log`, `*.txt`) by isolating all test and corpus runs into temp directories
- [x] **Rebuild CI/CD pipelines (`.github/workflows/`):**
  - Add push/PR **`ci.yml`**: Stage 0 → Stage 1 → Stage 2 byte-identical reflexive fixed-point proof, native test & corpus suites, 4-platform build matrix (`linux-x86_64`, `linux-aarch64`, `macos-arm64`, `macos-x86_64`), ASan/UBSan checks on emitted C11, and automated compile/run verification of every code snippet in `docs/`
  - Upgrade **`release.yml`**: upstream portable POSIX `memelang` driver + Darwin `O_NOFOLLOW`/tempdir fixes (removing all CI `sed` workarounds), bundle `memelang` + `memelang-compiler` + `memesh` + `meme-tui`, generate `SHA256SUMS` + build provenance/SBOM, and run a clean-container tarball + `SHA256SUMS` smoke test against the staged release archive
- [x] **Formalize enforceable Release Criteria (`docs/RELEASING.md`):** machine-checked release gates covering 4-platform CI green, Stage 1 == Stage 2 fixed-point hash, sanitizer pass, clean repo root, automated version-stamp sync across `README.md`/tags/tarballs, 3-gate Code → Streamline → Security sign-off, and live site sync verification
- [x] **Professional documentation & `memelang-site` (`memelang.hardytech.us`) integration:**
  - Split the monolithic `WRITING_GUIDE.md` into structured, public-ready versioned docs (Quick Start, Language Tour, Language Reference, Standard Library, Toolchain Guide for `memelang`/`memesh`/`meme-tui`, Cookbook, Architecture, Security Model, Contributing — native-first with zero Python clutter)
  - Wire automated repo → `memelang-site` (Cloudflare Workers) publishing via GitHub Actions so tagging a release or updating `docs/` automatically syncs versioned docs, `install.sh` latest version/checksums, download cards, and runnable examples on `memelang.hardytech.us`

### `v0.8.2` — Systems Wave S3: Math, PRNG, Binary Buffers & File Stat

*Unblocks `meme-nn`, `auto-file` (`detector.py`, `naming.py`, `security.py`), and lays the numeric/clock foundation for `all-seeing-eye`.*

- [x] Core & transcendental math builtins: `abs`, `min`, `max`, `clamp`, `floor`, `ceil`, `round`, `int of`, `math pi`, `sqrt`, `pow`, `exp`, `log`, `tanh`, `sin`, `cos`, `atan2`, `hypot` *(Wave S3A)*
- [x] Seeded PRNG + OS-backed CSPRNG: deterministic float/int RNG for `meme-nn` & rendering, plus cryptographic random hex/bytes for nonces and UUIDs *(Wave S3B)*
- [x] First-class `Bytes` buffer: NUL-safe binary file read/write, chunked streaming reads, streaming `sha256 of file` (64 KB chunks), and strict RFC 4648 `base64 encode` / `base64 decode` *(Wave S3C-1)*
- [x] First-class `FloatBuffer` contiguous float buffer for numeric/ML workloads *(Wave S3C-2)*
- [x] Filesystem metadata & monotonic timing: `file stat` (`FileStat`: `size`, `mtime`, `ctime`, `is_file`, `is_dir`, `is_symlink`), `realpath` / symlink-containment verification, and high-resolution `monotonic ms` clock *(Wave S3D)*

### `v0.8.3` — Systems Wave S4: Calendar Date/Time, Bounded Regex & Unicode Hardening

*Unblocks `auto-file` (`understander.py`, `naming.py`, `security.py`, `router.py`).*

- [ ] Calendar date & time: civil-date parsing and validation (leap years, days-in-month), epoch ↔ UTC/local ISO-8601 formatting, civil-date arithmetic, and filename date templates
- [ ] Bounded regular expressions (linear-time NFA / ReDoS-safe subset): match, search, capture groups, replace, and case-insensitive matching
- [ ] Unicode & text-hardening builtins: codepoint-aware stripping of invisible Unicode tags (`U+E0000..U+E007F`), bidi overrides, zero-width formatters, and ASCII control chars, plus NFKD-to-ASCII folding for safe filename slugs and prompt-injection defense

### `v0.8.4` — Systems Wave S5: Structured Concurrency, Signals, Managed Processes & File Watching

*Unblocks `auto-file` (`watcher.py`, `LlamaServerManager`, `GraphifyUpdater`) and provides the concurrency foundation for `all-seeing-eye`.*

- [ ] **Structured concurrency** (data-race-free by construction via CoW value semantics): scoped task nurseries (`spawn task`), `parallel for`, typed `Channel<T>`, thread-safe `Shared<T>` / atomic snapshot cells, timers, and cooperative cancellation
- [ ] **Managed background child processes** (extending Wave S1): non-blocking `spawn process` returning `ProcessHandle` (`pid`, `is alive`, `terminate`, `kill`, `wait`) plus `atexit` shutdown hooks for managing on-demand servers like `llama-server`
- [ ] **Signal handling:** clean `SIGINT` / `SIGTERM` handler registration for graceful daemon shutdown and cleanup
- [ ] **File watching:** Linux `inotify`-backed recursive directory watcher with debounce/stability primitives (plus portable `list files in` + `file stat` polling fallback)

### `v0.8.5` — Systems Wave S6: Explicit C FFI, HTTP Client/Server, Dynamic JSON & Native SQLite

*Unblocks `auto-file` (`storage/audit.py`, `understander.py`, `graphing.py`) and provides the HTTP/FFI backbone for `all-seeing-eye`.*

- [ ] **Explicit C FFI boundary (`extern`):** clean, isolated C ABI binding mechanism so Memelang can wrap native system libraries (`libsqlite3`, V4L2, `libjpeg-turbo`, ONNX Runtime, SDL3) without polluting pure Memelang semantics
- [ ] **HTTP/1.1 client & concurrent server:** `GET`/`POST` client (headers, timeouts, status codes, binary `Bytes` bodies) and multi-connection HTTP server (localhost & `0.0.0.0`, Bearer auth helpers, binary responses — unblocks `_GraphifyPromptProxy` and `all-seeing-eye` servers)
- [ ] **Dynamic `JsonValue` support:** complement typed `Record` JSON I/O with dynamic JSON objects/arrays/nulls for arbitrary API payloads (OpenAI chat completions, proxy hardening, settings updates)
- [ ] **Native SQLite bindings** (via C FFI / bundled `sqlite3`): parameterized queries, WAL mode, `busy_timeout`, foreign keys, and ACID transactions for `auto-file`'s reversible audit ledger

### `v0.9.0` — Native Neural Network Compiler (`meme-nn` v1) & `meme-tui` Coding Harness v1

- [ ] Native tensor/autodiff training + inference engine written in Memelang/C (zero Python, zero external ML frameworks, built on Wave S3), supporting integer-addition **BitNet b1.58 ternary weights (`{-1, 0, +1}`)** and a **hybrid SSM-Transformer backbone** (~85% SSM/Mamba-style sequence mixing + ~15% sparse attention for 4×–10× smaller KV cache)
- [ ] **AST-aligned micro-vocabulary (4k–8k tokens):** fixed token IDs for every canonical Memelang keyword, operator, type, and builtin, plus a small byte-level BPE fallback for identifiers, string literals, and English prompts
- [ ] **Compiled CFG-constrained decoding:** wire Memelang's deterministic canonical grammar directly into the `meme-nn` sampler (invalid-token logit masking to `-inf`) so generated code is syntactically valid by construction, strictly gated by the deterministic parser, static verifier, and ambiguity-halt
- [ ] **Compiler-in-the-loop training pipeline:** synthetic transpilation of test-backed programs into Memelang (filtered for compile + test pass) + **RLVR (RL with verifiable rewards)** scored by `memelang check`, test pass rate, and token efficiency; also supports compact classifier inference for `auto-file`'s tool-dispatch stage
- [ ] **`meme-tui` Coding Harness v1:** evolve `meme-tui` from a static TUI IDE into an interactive home-grown coding harness — prompt-to-Memelang generation, CFG-constrained inline completions, and automated compile → check → repair loops inside the TUI

### `v0.9.5` — Target 2 Delivery: `auto-file` 100% Native Memelang Port

Port decisions recorded: `folder_structure.yaml` migrates to `folder_structure.json`; binary document metadata extraction uses Wave S3 binary buffers + endorsed subprocess extractors (`file`, `pdftotext`, `pdftoppm`, `exiftool`, `tesseract`) via Wave S1.

- [ ] Port all six `auto-file` stages to 100% native Memelang: Detect (magic bytes + `file stat` + streaming `sha256 of file`), Dispatch (`meme-nn` / deterministic), Extract, Understand (`LlamaServerManager` via Wave S5/S6 + calendar validation + prompt-injection defense), Route (JSON taxonomy + dynamic entity folders + containment checks), Execute & Audit (atomic move + SHA-256 verification + SQLite WAL ledger + verified `undo` rollback)
- [ ] Port `FolderWatcher` (`inotify` + debounce/stability + loop guard), `GraphifyUpdater` (debounced background updates + escalation ledger + localhost `_GraphifyPromptProxy`), and full CLI (`setup`, `sort`, `watch`, `history`, `undo`, `config`, `graph`)
- [ ] Full parity verification against the Python `auto-file` test suite (pipeline, security/injection gates, symlink containment, rollback, watcher, and graph proxy all green)

### `v1.0.0` — Milestone Release: Self-Sufficient Memelang & Target 2 (`auto-file`) Hit

- [ ] **Target 2 Gate (`auto-file`):** Runs in production as a single native Memelang binary with zero Python
- [ ] **Target 1 Gate (`memelang` v1):** Single native toolchain shipping `memelang`, `memelang-compiler`, `memesh`, `meme-tui` (Coding Harness v1), and `meme-nn` v1, with Waves S1–S6 complete
- [ ] **Pure-Memelang Repo & Public Launch:** remove/archive `legacy/python-workshop/` (zero Python remaining in the repository, CI, or releases) and publish full `v1.0.0` user documentation + one-line installer on `memelang.hardytech.us`
- [ ] **Release Gate:** All native CI/CD release criteria green across 4 platforms (native test suite + corpus + reflexive fixed-point proof + sanitizers), 3-gate review (Code → Streamline → Security), and end-to-end live `auto-file` & `install.sh` verification

---

## Horizon 3: Modern Computing, Formal Verification & Target 3 (`all-seeing-eye`) (`v1.1.0` -> `v2.0.0`)

Extends Memelang across the remaining pillars of modern computing — data-oriented compiler infrastructure, AI-agent repair loops, capability security, SIMD/GPU heterogeneous compute, and Rattle-class compile-time formal verification — culminating in **all three targets (`memelang`, `auto-file`, and `all-seeing-eye`) hit at `v2.0.0`**.

### `v1.1.0` — Data-Oriented Compiler Core, Structured Diagnostics & Incremental Daemon

- [ ] **Flat, 32-bit integer-indexed SoA IR** inside the self-hosted compiler (`meme-transpiler-c` / `meme-verify`) for cache-friendly, high-throughput compilation
- [ ] **Structured machine-readable diagnostics (`memelang check --json`):** compact JSON output carrying exact source spans, expected vs. actual types (and record fields), and valid in-scope symbols for coding-agent repair loops and `meme-tui`
- [ ] **Typed holes (`todo` / `___`):** static verifier reports exact expected type (and in `v1.2+`/`v1.6+` active effects and contract obligations) at each hole
- [ ] **Co-located `test` blocks:** inline `test` blocks beside functions and contracts executed natively via `memelang test`
- [ ] **Incremental compiler daemon & MCP server (`memelang serve`):** SHA-256 content-hashed query caching for sub-50ms type/hole/diagnostic queries from `meme-tui` and AI coding agents
- [ ] **`meme-tui` Coding Harness v2 (compiler-guided):** connect the `meme-tui` harness to `memelang serve` for **prefix-trie symbol-table & type-constrained decoding** (preventing undefined-symbol hallucinations), one-keystroke typed-hole (`todo`) filling, multi-file patching, and automated `check --json` + co-located `memelang test` repair loops

### `v1.2.0` — Explicit Effects, Capability Safety & Landlock Auto-Sandboxing

- [ ] **Explicit effect & capability annotations** (7-artifact rule + native): `pure function` plus capability clauses (`uses files, process, env, network, ffi, gpu`) checked statically across call graphs
- [ ] **Effect-mocking in co-located `test` blocks:** deterministic local mocking of declared capabilities (`files`, `network`, `process`, `env`) without global mutable state
- [ ] **Effect-driven Linux OS sandboxing by construction:** C runtime automatically applies kernel-enforced `Landlock` / `seccomp` least-privilege policies derived directly from a binary's declared effect signatures

### `v1.3.0` — Systems Wave S7: Media, SoA Buffers, 2D Graphics & Real-Time Streaming

*Core runtime primitives for Target 3 (`all-seeing-eye`).*

- [ ] **SoA collections (`soa List<Record>`) & typed 2D image buffers** (`ImageBuf` RGB/RGBA/Gray) with flat contiguous memory layout
- [ ] **Image codecs** (native/C FFI via `stb_image`/`libjpeg-turbo`/`libpng`): in-memory JPEG encode/decode, PNG decode, and multi-frame GIF decode
- [ ] **2D procedural rendering & image ops:** Catmull-Rom splines, anti-aliased lines/circles/rectangles, alpha blending, Gaussian blur, Lanczos resampling, affine warps, orientation flips, and overlay text/crosshair drawing
- [ ] **Real-time streaming & camera/display I/O:** HTTP `multipart/x-mixed-replace` MJPEG producer & zero-lag MJPEG HTTP client consumer (IP Webcam), Linux V4L2 local USB webcam C FFI module, and optional native SDL3 fullscreen HDMI window output

### `v1.4.0` — Modern Silicon: CPU SIMD & GPU Compute Kernels (`Strata`-lite)

- [ ] **CPU SIMD acceleration** over `FloatBuffer`, `ImageBuf`, and `soa List<Record>`
- [ ] **Restricted GPU `kernel function` subset** (canonical plain-English surface): `uniform` vs. `varying` values, explicit divergent `mask`, SoA global buffers, and built-in parallel reductions/scans (`sum`, `scan`)
- [ ] **GPU compute backend:** compile `kernel function` to **Vulkan SPIR-V** (with optional CUDA/ROCm backend and automatic CPU SIMD fallback), verified for byte-equivalent numeric parity within defined float tolerances

### `v1.5.0` — `meme-nn` v2: GPU-Accelerated Vision & Real-Time Object Detection

- [ ] Extend `meme-nn` with CNN/vision layers (Conv2D, strided/depthwise conv, upsample, concat, SiLU/ReLU, NMS) accelerated by `v1.4.0` GPU compute kernels
- [ ] Optional `uses ffi` ONNX Runtime adapter for running standard `.onnx` weights on CPU/CUDA/ROCm alongside pure-Memelang GPU inference
- [ ] Real-time **YOLOv8n** object detection benchmark (person + vehicle classes, 640×480 frames) hitting live tracking latency targets natively in Memelang
- [ ] **GPU-accelerated `meme-nn` coding model (4–6 GB VRAM envelope):** accelerate the BitNet 1.58-bit ternary / hybrid SSM-Transformer coding model on `v1.4.0` GPU compute kernels for interactive multi-file generation inside `meme-tui`

### `v1.6.0` — Design-by-Contract & SMT Verification (`memelang prove`)

- [ ] **Plain-English contracts** (7-artifact rule + native): `requires <bool>`, `ensures <bool>`, loop & record `invariant <bool>`, statically constrained to `pure` expressions (`v1.2.0`)
- [ ] **Tier A (zero external dependencies):** runtime contract checks across all 6 targets + static discharge of simple obligations (list bounds, non-nothing `Optional<T>`, integer ranges) in `verifier.py` and native `meme-verify`
- [ ] **Tier B (`memelang prove` / `--prove`):** deterministic lowering of typed IR + contracts to SMT-LIB2 checked via Z3/cvc5, enabling verified elision of proved bounds checks and `Optional<T>` unwraps while keeping the default native compiler binary dependency-free

### `v1.7.0` — Dependent Refinements, Proof Kernel & Proof Sidecars (`.meme.proof`)

- [ ] **Totality/termination checking & proof-checking kernel:** small, deterministic, Memelang-authored proof-checking kernel (zero LLM in the verification path) supporting dependent/refinement obligations
- [ ] **Proof sidecar workflow (`.meme.proof` + `build.lock`-pinned proof certificates):** `.meme` source stays concise, human-auditable English while automated provers or AI agents synthesize machine-checkable proof witnesses verified offline by the compiler (unproved or violated obligations halt compilation, mirroring ambiguity-halt)
- [ ] **Proof-guided `meme-tui` harness & RLVR:** extend the `meme-tui` coding harness and RLVR reward loop to synthesize `requires`/`ensures`/`invariant` contracts and `.meme.proof` witnesses automatically, gated by `memelang prove` and the proof kernel

### `v1.8.0` — Verified Compilation Backend Path (CompCert C11) & Optional WASM Target

- [ ] **Verified C11 codegen subset + CompCert (`ccomp`) backend path** via `MEMELANG_CC` (`--verified-build`), extending correctness guarantees from emitted C11 down to machine code without sacrificing cross-platform portability
- [ ] **Verified-build parity gate:** confirm verified-subset C11 output compiles cleanly under CompCert and preserves byte-identical behavior against standard C11 and reference backends
- [ ] **Optional `wasm32` / WASI target** from the flat IR for browser-hosted UIs, portable sandboxed plugins, and an interactive browser Memelang playground on `memelang.hardytech.us`

### `v1.9.0` — Target 3 Delivery: `all-seeing-eye` 100% Native Memelang Port & `auto-file` v2 Hardening

- [ ] Port **`all-seeing-eye`** to 100% native Memelang (zero Python):
  - Zero-lag background camera reader (IP Webcam MJPEG HTTP + V4L2 local USB) with automatic reconnect (`v0.8.4` + `v1.3.0`)
  - Real-time GPU YOLOv8n detection (`v1.5.0`) + multi-object tracking + smart parked-vehicle drift rejection, guarded by `v1.6.0` contracts
  - All 12 eye modes (`human`, `monster`, `zombie`, `dragon`, `snake`, `spider`, `bug`, `creepy_figure`, `joker`, `skull` multi-frame GIF + parallax warp, `dancing_skeleton`, `uga_logo`) rendered at 30–60 FPS on SIMD/GPU buffers
  - Concurrent MJPEG + snapshot display stream server (`:8000`) and authenticated live web tuning dashboard (`:8090`, including IP Webcam HTTP camera control proxy & live JSON settings persistence)
  - Optional direct HDMI fullscreen output via SDL3 (replacing Tkinter)
  - Explicit effect signature (`uses network, gpu, files`) with Landlock auto-sandboxing
- [ ] Upgrade **`auto-file`** to `v2` guarantees: explicit effect clauses, Landlock auto-sandboxing, and formally verified contracts on path containment, slug sanitization, and SHA-256 rollback invariants

### `v2.0.0` — Milestone Release: Formally Verified, Modern-Computing Memelang — ALL 3 Targets Hit

- [ ] **Target 1 Gate (`memelang` v2):** Self-hosted flat-IR compiler, incremental daemon/MCP, explicit effects + Landlock sandboxing, SIMD/GPU `kernel function` compute, `meme-tui` proof-guided coding harness, custom low-VRAM BitNet/hybrid SSM-Transformer `meme-nn` v2, design-by-contract + SMT + proof kernel + `.meme.proof` sidecars, and CompCert verified C11 backend path
- [ ] **Target 2 Gate (`auto-file` v2):** Running natively in Memelang with explicit effects, Landlock sandboxing, and verified safety/rollback contracts
- [ ] **Target 3 Gate (`all-seeing-eye`):** Running natively in Memelang at 30–60 FPS with zero Python across camera ingestion, GPU YOLOv8n tracking, 12-eye procedural rendering, and concurrent stream/dashboard servers
- [ ] **Release Gate:** Automated 4-platform native CI/CD gates green (reflexive fixed-point, sanitizers, Landlock, `memelang prove`, CompCert parity), full 3-gate review (Code → Streamline → Security), live end-to-end verification of all 3 targets, and synced `v2.0.0` docs/playground on `memelang.hardytech.us`
