# Track 1B / Wave S2: Terminal Control, Key Input & Timing Design

Date: 2026-12-22
Status: Draft — awaiting user review before implementation planning

---

## 1. Intent, Context, and Roadmap Alignment

### Why Wave S2 Comes Next

Closing out Horizon 2 (`v1.0`) follows the roadmap order:

1. **Wave S2 (this spec)** — terminal control, key input, non-newline output, and millisecond sleep.
2. **`meme-tui` (`v0.8.0-beta`)** — single-binary terminal IDE & compiler TUI written in Memelang.
3. **Wave S3** — transcendental math, seeded PRNG, and binary byte/float buffer I/O.
4. **`meme-nn` (`v0.9.0-beta`)** — native tensor/autodiff training + inference engine and small neural frontend gated by the deterministic parser, verifier, and ambiguity-halt.
5. **Wave S4 + auto-file systems backlog** — calendar date/time, bounded regex/pattern matching, concurrency, and remaining backlog items (native or endorsed interim patterns).
6. **`v1.0.0` release gate** — 3-gate review (Code -> Streamline -> Security), full corpus, reflexive proof, and release packaging.

Wave S2 directly unblocks:
- **Track 3 (`meme-tui`)**: raw TTY input loop, non-blocking resize/diagnostic refresh, cursor/ANSI rendering without newline glitches, and clean terminal restoration on exit or error.
- **Future `memesh` raw-TTY line editing**: arrow keys, history navigation, and interactive prompts in Memeshell.
- **TTY ANSI color output**: rides directly on `print without newline` combined with `character of 27` (no separate ANSI/color builtin needed).
- **Wave S4 file-watching polling interim**: `sleep <ms> milliseconds` pairs with `list files in` and `current epoch seconds` for bounded polling loops.

---

## 2. User-Locked Decisions

1. **Decoded canonical key names (`Optional<String>`), not raw byte integers**:
   - `read key` and `read key within <ms> milliseconds` decode incoming bytes/escape sequences into canonical string names (`"enter"`, `"escape"`, `"up"`, `"ctrl+c"`, `"a"`, etc.) instead of returning raw `0..255` integer bytes.
   - Preserves C NUL-terminated `String` safety (no embedded `\0` bytes in strings) and gives clean `match key:` ergonomics in `meme-tui` and user programs.
2. **TUI-ready 7-construct surface (no high-level ANSI wrappers)**:
   - Ships exactly seven constructs: `enter raw mode`, `exit raw mode`, `is terminal`, `terminal size`, `read key` / `read key within <ms> milliseconds`, `print without newline <exprs>`, and `sleep <ms> milliseconds`.
   - High-level alternate-screen, cursor-movement, and color statements are intentionally omitted (YAGNI); plain ANSI escape strings ride on `print without newline`.
3. **Repository & compiler non-negotiables preserved (`AGENTS.md`)**:
   - The deterministic heuristic/native parser is the single source of truth; no LLM-only constructs.
   - The error channel is `Optional<T>`, never `Result<T, E>`.
   - The C++ reference contract remains `g++ -std=c++20`.
   - Every new language construct ships all 7 umbrella artifacts (schema/walk, verifier, canonical decompiler, all 6 codegens, parity/security tests, parser/prompt/GBNF rules, docs + locked example) **plus** native parity in `projects/meme-transpiler-c` and `projects/meme-transpiler`.
   - Agents never commit; working trees remain uncommitted for coordinator review.

---

## 3. Built-in Record (`TerminalSize`)

Extend the shared `BUILTIN_RECORDS` registry introduced in Wave S1 in `src/memelang/ir/schema.py` and mirrored in `checker.meme`:

```python
BUILTIN_RECORDS: dict[str, tuple[tuple[str, str], ...]] = {
    "ProcessResult": (
        ("exit_code", "Int"),
        ("stdout", "String"),
        ("stderr", "String"),
    ),
    "TerminalSize": (
        ("rows", "Int"),
        ("cols", "Int"),
    ),
}
```

### Verification & Codegen Rules

1. **Always available without declaration**: `verifier.py` and `checker.meme` seed `TerminalSize` alongside user-defined records so `TerminalSize`, `Optional<TerminalSize>`, `List<TerminalSize>`, `Map<String, TerminalSize>`, record fields, and function parameters/returns of type `TerminalSize` type-check cleanly.
2. **Redefinition forbidden**: Defining `record TerminalSize:` in user code or an imported module fails static verification with `"cannot redefine built-in record TerminalSize"` in both `verifier.py` and `checker.meme`.
3. **Field access & literals**: `sz.rows` (`Int`), `sz.cols` (`Int`), equality (`==`/`!=`), `print`, JSON serialization/parsing, and explicit `TerminalSize(rows=24, cols=80)` construction work through each backend's existing record pipeline.
4. **Lazy emission**: Every backend (Python, C, C++, Rust, Go, TypeScript, plus `cgen.meme` and `transpile.meme`) lazily emits the `TerminalSize` record definition (`dataclass` / `struct` / `interface`) and any required `Optional<TerminalSize>` wrapper whenever `TerminalSize` or `TerminalSizeExpr` is referenced anywhere in the program (including transitively via collections, optionals, fields, or imported modules).

---

## 4. Canonical Language Surface, IR Schema, Static Verification & Parser Disambiguation

All 7 constructs live in the canonical English surface, Pydantic IR (`src/memelang/ir/schema.py`), `ir/walk.py`, `ir/__init__.py`, `ir/canonical.py`, `analyzer/verifier.py`, `llm/heuristic.py`, `llm/base.py`, `llm/llama_cpp.py`, and self-hosted `expr.meme` / `stmt.meme` / `checker.meme`.

| Construct | Kind | Canonical Syntax | IR Node & Fields | Static Type Constraints | Return / Effect |
|---|---|---|---|---|---|
| Enter raw TTY | Stmt | `enter raw mode` | `EnterRawModeStmt(op="enter_raw_mode", source_line: int \| None = None)` | none | `Void` (safe no-op if non-TTY; idempotent; registers auto-restore) |
| Exit raw TTY | Stmt | `exit raw mode` | `ExitRawModeStmt(op="exit_raw_mode", source_line: int \| None = None)` | none | `Void` (idempotent safe no-op if not active) |
| TTY detection | Expr | `is terminal` | `IsTerminalExpr(expr_type="is_terminal")` | none | `Bool` |
| Terminal dimensions | Expr | `terminal size` | `TerminalSizeExpr(expr_type="terminal_size")` | none | `Optional<TerminalSize>` |
| Key input | Expr | `read key` / `read key within <ms> milliseconds` | `ReadKeyExpr(expr_type="read_key", timeout_ms: IRExpr \| None = None)` | `timeout_ms` must have type `Int` when present | `Optional<String>` (`nothing` on EOF or timeout) |
| Non-newline write | Stmt | `print without newline <e1>, <e2>, ...` | `PrintRawStmt(op="print_raw", expressions: list[IRExpr], source_line: int \| None = None)` | same as `PrintStmt` (each expr non-`Void`) | `Void` (space-separated, no trailing `\n`, immediate flush) |
| Millisecond sleep | Stmt | `sleep <ms> milliseconds` | `SleepMsStmt(op="sleep_ms", duration_ms: IRExpr, source_line: int \| None = None)` | `duration_ms` must have type `Int` | `Void` (`<= 0` is immediate no-op; `EINTR`-safe) |

### IR Walk, Canonical Emission, and LLM Rules

- `src/memelang/ir/schema.py`: add `IsTerminalExpr`, `TerminalSizeExpr`, `ReadKeyExpr` to `IRExpr`, and `EnterRawModeStmt`, `ExitRawModeStmt`, `PrintRawStmt`, `SleepMsStmt` to `IRStatement`. Export all 7 classes from `src/memelang/ir/__init__.py` and call `model_rebuild()` on each.
- `src/memelang/ir/walk.py`: traverse `ReadKeyExpr.timeout_ms` (when not `None`), `PrintRawStmt.expressions`, and `SleepMsStmt.duration_ms` so opaque checks, identifier scans, and static passes visit all sub-expressions.
- `src/memelang/ir/canonical.py`: emit each node strictly in the canonical syntax above, guaranteeing `parse(emit(parse(src))) == parse(src)`. For `ReadKeyExpr`: emit `read key` when `timeout_ms is None`, otherwise `read key within <timeout_ms> milliseconds`.
- `src/memelang/llm/base.py` and `src/memelang/llm/llama_cpp.py`: register all 7 IR `op`/`expr_type` names and canonical syntax templates in prompt instructions and GBNF grammar rules.

### Deterministic Parser & Self-Hosted Disambiguation Rules

1. **`print without newline <e1>, <e2>, ...` checked before `print <exprs>`**:
   - Avoids colliding with existing variables named `raw` in the locked corpus (`examples/advanced/515_string_toolbox_pipeline.meme`, `examples/advanced/523_csv_inventory_conversion_pipeline.meme`, `examples/cs104/314_csv_strip_quotes.meme`, `examples/cs104/331_string_trim_leading_spaces.meme`, `examples/cs104/332_string_trim_trailing_spaces.meme`).
   - Requires at least one expression after `print without newline` (rejects bare `print without newline`).
2. **`exit raw mode` checked before `exit with code <expr>`**:
   - Exact 3-token match (case-insensitive in heuristic parser, exact tokens in `stmt.meme`).
3. **`enter` and `sleep` are NOT added to reserved keywords**:
   - Matched only in the full statement forms `enter raw mode` (exact 3 tokens) and `sleep <expr> milliseconds` (leading `sleep` and trailing `milliseconds` token with non-empty `<expr>` between them). Variables or functions named `enter` or `sleep` remain valid identifiers.
4. **`is terminal` matched before `is digit` / `is upper` / `is lower` / `is letter`**:
   - Exact 2-token zero-arg primary expression.
5. **`terminal size` matched as an exact 2-token zero-arg primary expression**:
   - Does not shadow variables named `terminal` or `size` when used independently.
6. **`read key within <ms> milliseconds` checked before `read key`, both checked before `read line` / `read string` / `read json`**:
   - For `read key within <ms> milliseconds`, scan for the closing `milliseconds` token at bracket/brace/paren depth `0` so compound arithmetic and trailing `or else` parse cleanly (for example, `read key within dt + 10 milliseconds or else ""`).
   - Bare `read key` stops cleanly at comparison, logical, and `or else` boundaries (matching `current directory` / `read line or else` precedence).

---

## 5. Cross-Target Runtime Semantics, Key Decoder & Security Contract

Every runtime helper below must produce identical observable behavior across Python, C, C++, Rust, Go, TypeScript, and the self-hosted C/Python transpilers.

### 5.1 Raw TTY Mode (`enter raw mode`, `exit raw mode`)

- **Check**: If stdin (`fd 0`) is not a TTY (`!isatty(0)`), both `enter raw mode` and `exit raw mode` are clean, silent no-ops.
- **Exact POSIX `termios` configuration** (consistent across all 6 targets, matching Node/libuv `setRawMode(true)`):
  - Save the original `struct termios` once on first activation.
  - `c_iflag &= ~(BRKINT | ICRNL | INPCK | ISTRIP | IXON)`
  - `c_cflag |= CS8`
  - `c_lflag &= ~(ECHO | ICANON | IEXTEN | ISIG)`
  - `c_cc[VMIN] = 1; c_cc[VTIME] = 0;`
  - Leave `c_oflag` untouched so `OPOST`/`ONLCR` remain active (preventing staircased error messages or `print` output while ANSI cursor positioning continues to work identically across targets).
  - Apply via `tcsetattr(STDIN_FILENO, TCSAFLUSH, &raw)`.
- **Idempotency & automatic restore**:
  - Calling `enter raw mode` while already active is a no-op (does not overwrite the saved original `termios`).
  - Calling `exit raw mode` while inactive is a no-op; when active, restores the saved `termios` via `TCSAFLUSH` and clears the active flag.
  - Register an exit handler on first activation (`atexit` in C/C++/Python/Rust, `defer`/exit hook in Go, `process.on("exit", ...)` in Node/TS) so `fail with`, `exit with code N`, assertions, or bounds-check errors never leave the user's terminal stuck in raw mode.
  - In Go, `os.Exit` bypasses `defer`, so wrap `os.Exit` calls inside a generated `_meme_exit(code int)` helper that runs `_meme_exit_raw_mode()` before calling `os.Exit(code)`, and return cleanly from `main()` after restoring raw mode.

### 5.2 Terminal Detection & Dimensions (`is terminal`, `terminal size`)

- **`is terminal`**: Returns `true` iff **both** stdin and stdout are interactive TTYs (`isatty(STDIN_FILENO) && isatty(STDOUT_FILENO)`).
- **`terminal size`**: Queries `TIOCGWINSZ` on stdout first, falling back to stdin if stdout is not a TTY or fails. Returns `optional TerminalSize(rows=ws_row, cols=ws_col)` iff `ws_row > 0 && ws_col > 0`; otherwise returns `nothing`.

### 5.3 Key Input & Canonical Decoder (`read key`, `read key within <ms> milliseconds`)

- **Timeout & polling semantics**:
  - Uses a monotonic clock deadline (`CLOCK_MONOTONIC` / `time.monotonic()` / `Instant::now()` / `time.Now()` / `performance.now()` or `process.hrtime.bigint()`).
  - `timeout_ms == None` (`read key`): blocks indefinitely until 1 byte arrives or EOF (`poll` timeout `-1`).
  - `timeout_ms < 0`: clamped to `0` (instant non-blocking poll).
  - Retries `poll` / `read` on `EINTR` while preserving the remaining monotonic deadline.
  - Returns `nothing` on EOF (read returns `0` bytes) or timeout expiry before the first byte arrives.
  - Avoid interleaving buffered `read line` and unbuffered fd-0 `read key` on pipes, as stdio buffering can consume bytes ahead of fd-0 reads.
- **Follow-up ESC polling**:
  - When the first byte is `0x1b` (ESC), poll up to `25 ms` (monotonic deadline, `EINTR`-safe) for follow-up bytes. If no byte arrives (or EOF), return `"escape"`.
  - CSI (`ESC [`) and SS3 (`ESC O`) sequences read up to **16 bytes total** after `ESC` (with a `25 ms` per-byte timeout) so malformed or hostile streams can never hang or allocate unboundedly.
- **Complete canonical key table** (identical across all 6 targets + native C/Python):

  | Input Bytes | Returned String |
  |---|---|
  | `0x0d` (`\r`), `0x0a` (`\n`) | `"enter"` |
  | `0x09` (`\t`) | `"tab"` |
  | `0x7f`, `0x08` (`\b`) | `"backspace"` |
  | `0x00` | `"ctrl+space"` |
  | `0x01..0x1a` (excluding `0x08`, `0x09`, `0x0a`, `0x0d`) | `"ctrl+a"` .. `"ctrl+z"` (`byte + 0x60`) |
  | `0x1b` alone (no byte within 25 ms) | `"escape"` |
  | `ESC [ A` / `ESC O A` | `"up"` |
  | `ESC [ B` / `ESC O B` | `"down"` |
  | `ESC [ C` / `ESC O C` | `"right"` |
  | `ESC [ D` / `ESC O D` | `"left"` |
  | `ESC [ H` / `ESC O H` / `ESC [ 1 ~` / `ESC [ 7 ~` | `"home"` |
  | `ESC [ F` / `ESC O F` / `ESC [ 4 ~` / `ESC [ 8 ~` | `"end"` |
  | `ESC [ 2 ~` | `"insert"` |
  | `ESC [ 3 ~` | `"delete"` |
  | `ESC [ 5 ~` | `"page_up"` |
  | `ESC [ 6 ~` | `"page_down"` |
  | `ESC [ Z` | `"shift+tab"` |
  | `ESC O P` / `ESC [ 1 1 ~` | `"f1"` |
  | `ESC O Q` / `ESC [ 1 2 ~` | `"f2"` |
  | `ESC O R` / `ESC [ 1 3 ~` | `"f3"` |
  | `ESC O S` / `ESC [ 1 4 ~` | `"f4"` |
  | `ESC [ 1 5 ~` | `"f5"` |
  | `ESC [ 1 7 ~` | `"f6"` |
  | `ESC [ 1 8 ~` | `"f7"` |
  | `ESC [ 1 9 ~` | `"f8"` |
  | `ESC [ 2 0 ~` | `"f9"` |
  | `ESC [ 2 1 ~` | `"f10"` |
  | `ESC [ 2 3 ~` | `"f11"` |
  | `ESC [ 2 4 ~` | `"f12"` |
  | Any other CSI (`ESC [` .. `0x40..0x7e`) or SS3 (`ESC O` + byte) or >16-byte CSI | `"unknown"` |
  | `ESC` + printable ASCII `0x20..0x7e` (not `[` or `O` sequence) | `"alt+<ch>"` |
  | `ESC` + non-printable / invalid byte | `"unknown"` |
  | Printable ASCII `0x20..0x7e` | 1-char string (`"a"`, `" "`, `"~"`, etc.) |
  | Valid UTF-8 lead `0xC2..0xF4` + 1..3 valid continuation bytes (`0x80..0xBF`, rejecting overlong encodings, surrogates `U+D800..U+DFFF`, and codepoints `> U+10FFFF`) | decoded UTF-8 character string |
  | Any other invalid / truncated / lone continuation byte (`0x1c..0x1f`, `0x80..0xC1`, `0xF5..0xFF`, bad UTF-8 continuation) | `"unknown"` |

  Note on CSI termination: while reading after `ESC [`, stop immediately upon receiving a final byte in `0x40..0x7e`, on timeout, on EOF, or when 16 bytes after `ESC` have been read. For `ESC O`, wait for 1 more byte (up to 25 ms); if none arrives, return `"alt+O"`. Note: when `ESC [` receives no follow-up byte within 25 ms, return `"alt+["`.

### 5.4 Non-Newline Output (`print without newline`)

- Formats each expression identically to `print` (exact same `_meme_format_*` helpers, single ASCII space separator between multiple expressions).
- Emits no trailing `\n`.
- Flushes stdout immediately after writing (`fflush(stdout)` in C/C++, `sys.stdout.flush()` in Python, `io::stdout().flush()` in Rust, unbuffered `fmt.Print` to `os.Stdout` in Go, `process.stdout.write` in Node/TS).

### 5.5 Millisecond Sleep (`sleep <ms> milliseconds`)

- `duration_ms <= 0`: immediate no-op.
- `EINTR`-safe:
  - **C / C++**: `nanosleep` loop retrying while `errno == EINTR` using remaining `timespec`.
  - **Python**: `time.sleep(ms / 1000.0)` (PEP 475 retries `EINTR`).
  - **Rust**: `std::thread::sleep(std::time::Duration::from_millis(ms as u64))`.
  - **Go**: `time.Sleep(time.Duration(ms) * time.Millisecond)`.
  - **TypeScript (Node)**: `Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms)`.

### 5.6 Per-Target Zero-Dependency Implementation Notes

- **C / C++ reference & native `cgen_prelude.meme`**: POSIX `<termios.h>`, `<sys/ioctl.h>`, `<poll.h>`, `<time.h>`, `<unistd.h>`, `<stdlib.h>`, `<errno.h>`. Guard `clock_gettime(CLOCK_MONOTONIC, ...)` and `TIOCGWINSZ` with standard POSIX headers; compiles cleanly under `gcc -std=c11 -O2` and `g++ -std=c++20 -O2` with zero extra linker flags.
- **Python reference & native `transpile.meme`**: stdlib only (`termios`, `select`, `fcntl`, `struct`, `os`, `sys`, `time`, `atexit`). Uses `fcntl.ioctl` with `termios.TIOCGWINSZ` and `struct.unpack("HHHH", ...)`, `select.poll()` where available with `select.select()` fallback, and `os.read(0, 1)` so reads stay unbuffered on fd 0.
- **Rust (`rustc` standalone, zero crates)**: `std::thread::sleep`, `std::io::Write::flush`, `std::time::Instant`, and minimal `extern "C"` POSIX bindings (`isatty`, `ioctl`, `tcgetattr`, `tcsetattr`, `poll`, `read`, `atexit`) with `#[cfg(target_os = "linux")]` and `#[cfg(target_os = "macos")]` definitions for `termios` layout and `TIOCGWINSZ` / `TCSAFLUSH` / flag constants. Note: `c_lflag`/`c_iflag`/`c_oflag`/`c_cflag` are `u32` on Linux x86_64/aarch64 and `u64` on macOS (Darwin `tcflag_t`); `NCCS` is 32 on Linux and 20 on macOS; `VMIN`/`VTIME` indices differ (`6`/`5` on Linux vs `16`/`17` on macOS).
- **Go (standalone single-file `.go`, stdlib only)**: `time.Sleep`, `os.Stdout`, `syscall.Syscall(syscall.SYS_IOCTL, ...)` with `runtime.GOOS`-selected ioctl constants (`0x5413`/`0x5401`/`0x5404` on Linux amd64/arm64, `0x40087468`/`0x40487413`/`0x80487416` on Darwin) and GOOS-selected termios structs/flags so a single generated `.go` file compiles cleanly on both Linux and macOS without build-tag file splits. Use `syscall.Poll` (or `syscall.Select` fallback / non-blocking fd + monotonic deadline) for timeout reads on fd 0, restoring fd blocking flags on exit.
- **TypeScript (Node.js stdlib, zero npm deps)**: `Atomics.wait` for `sleep`, `process.stdout.write` for non-newline flush, `process.stdin.isTTY && process.stdout.isTTY` for `is terminal`, `process.stdout.rows`/`columns` (falling back to `process.stdin.rows`/`columns`) for `terminal size`, `process.stdin.setRawMode(true/false)` + `process.on("exit", ...)` for raw mode, and synchronous `fs.readSync(0, byteBuf, 0, 1, null)` with bounded non-blocking / `EAGAIN` retry polling against `Date.now()` / `process.hrtime.bigint()` for `read key within <ms> milliseconds`.

---

## 6. Deliverables: 7-Artifact Rule + Native Parity

### Umbrella (`src/memelang/`) — 7 Artifacts

1. **Schema & IR Walk**:
   - `src/memelang/ir/schema.py` (`TerminalSize` in `BUILTIN_RECORDS`, `EnterRawModeStmt`, `ExitRawModeStmt`, `IsTerminalExpr`, `TerminalSizeExpr`, `ReadKeyExpr`, `PrintRawStmt`, `SleepMsStmt`).
   - `src/memelang/ir/walk.py`.
   - `src/memelang/ir/__init__.py`.
2. **Verifier**:
   - `src/memelang/analyzer/verifier.py` (automatic `TerminalSize` seeding, redefinition refusal, type checking for all 7 constructs).
3. **Canonical Decompiler**:
   - `src/memelang/ir/canonical.py` (exact round-trip emission for all 7 constructs).
4. **All 6 Codegens (+ shared helpers)**:
   - `src/memelang/codegen/base.py` (ensure `used_builtin_records` tracks `TerminalSize` / `TerminalSizeExpr`).
   - `src/memelang/codegen/python_gen.py`
   - `src/memelang/codegen/c_gen.py`
   - `src/memelang/codegen/cpp_gen.py`
   - `src/memelang/codegen/rust_gen.py`
   - `src/memelang/codegen/go_gen.py`
   - `src/memelang/codegen/ts_gen.py`
5. **Parity & PTY Tests**:
   - `tests/test_wave_s2.py` — parser/canonical round-trip, static errors (`TerminalSize` redefinition, non-`Int` timeout/sleep, `Void` in `print without newline`), cross-target piped-stdin key-decoder matrix (ASCII, control keys, ESC, CSI/SS3 arrows/nav/F1..F12, `alt+`, UTF-8, invalid/truncated bytes, >16-byte CSI cap), non-newline flush + ANSI output, sleep `<= 0` and positive bounds, and real-PTY tests via `pty.openpty()` (`is terminal`, `terminal size`, raw mode entry & automatic exit restore, escape sequences).
6. **Deterministic Parser & LLM Prompt / GBNF**:
   - `src/memelang/llm/heuristic.py`
   - `src/memelang/llm/base.py`
   - `src/memelang/llm/llama_cpp.py`
7. **Docs & Locked Example**:
   - `examples/advanced/543_terminal_and_timing.meme` + `examples/advanced/543_terminal_and_timing.meme.lock` (deterministic under piped stdin so `scripts/run_corpus.py --all-targets` runs identically across all 6 targets).
   - `docs/WRITING_GUIDE.md` and `docs/COOKBOOK.md` updated with all 7 Wave S2 constructs and `TerminalSize`.
   - `docs/roadmap.md` updated to check off Wave S2 once verified.

### Native Parity (`projects/meme-transpiler-c` & `projects/meme-transpiler`)

- **Shared byte-identical frontend** (`expr.meme`, `stmt.meme`, `checker.meme`):
  - Wave S2 expression parsing (`is terminal`, `terminal size`, `read key`, `read key within <ms> milliseconds`), statement parsing (`enter raw mode`, `exit raw mode`, `print without newline`, `sleep <ms> milliseconds`), and `TerminalSize` built-in record + type checks, synced byte-identically across both transpilers (`diff -q` exit 0).
- **Self-hosted C backend (`projects/meme-transpiler-c`)**:
  - `cgen_prelude.meme` (POSIX termios/ioctl/poll/nanosleep helpers, `atexit` restore, canonical key decoder).
  - `cgen.meme` (lazy `TerminalSize` struct + `Optional<TerminalSize>` / `Optional<String>` type collection, IR codegen for all 7 constructs).
  - `tests/run_oracle_tests.sh` expanded with Wave S2 positive (piped + PTY) and negative static-check cases.
  - `tests/meme/07_wave_s2_test.meme`.
  - Rebuilt static `dist/memelang-compiler` (plus updated `transpiler_c_bin`).
- **Self-hosted Python backend (`projects/meme-transpiler`)**:
  - `transpile.meme` (stdlib termios/select/fcntl/struct/atexit helpers, lazy `TerminalSize` dataclass + JSON codec, IR codegen for all 7 constructs).
  - `tests/meme/07_wave_s2_test.meme`.

---

## 7. Verification Contract

Before claiming Wave S2 complete (all working trees left uncommitted per `AGENTS.md` Rule 4):

1. **Umbrella test suite & corpus gate**:
   - `uv run pytest -q` — 100% pass (including `tests/test_wave_s2.py` piped + real-PTY tests).
   - `uv run python scripts/run_corpus.py --all-targets` — 100% pass across all canonical examples × 6 targets (including `543_terminal_and_timing.meme` and untouched outputs on all existing locked examples).
   - *Environment note*: local `/usr/bin/node` currently fails to launch due to missing `libsimdjson.so.39`; if no working alternate `node` is present when verifying, record TypeScript runtime verification status explicitly (still verifying `tsc` type-checking).
2. **Self-hosted C & Python oracle parity**:
   - Native C oracle (`projects/meme-transpiler-c/tests/run_oracle_tests.sh`) with Wave S2 positive (piped + PTY) and negative static-check cases — 100% pass.
   - Python Wave S2 oracle parity (`meme compile --provider heuristic --target python` vs `transpiler_bin transpile`) across piped + PTY + negative cases — 100% pass.
   - `meme test --target python` in both `projects/meme-transpiler-c` and `projects/meme-transpiler` (including `07_wave_s2_test.meme`) — 0 failures.
3. **2 GB-capped reflexive C self-compilation proof**:
   - Stage 1 (`./transpiler_c_bin transpile main.meme`) under `RLIMIT_AS = 2 GiB`, compile with `gcc -std=c11 -O2`, Stage 2 under `RLIMIT_AS = 2 GiB`, confirm `diff -u` is 0 bytes with identical SHA-256 checksums.
4. **Hygiene**:
   - Confirm `diff -q` byte-identity on `lexer.meme`, `expr.meme`, `stmt.meme`, `checker.meme` across both transpiler submodules.
   - Confirm `git status --short` has no stray build/scratch artifacts and zero commits were created.
