# Track 1B / Wave S2: Terminal Control, Key Input & Timing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement all 7 Wave S2 constructs (`enter raw mode`, `exit raw mode`, `is terminal`, `terminal size`, `read key` / `read key within <ms> milliseconds`, `print without newline <exprs>`, `sleep <ms> milliseconds`) plus the `TerminalSize(rows: Int, cols: Int)` built-in record across all 7 umbrella artifacts (`src/memelang/`), ship a locked canonical example and docs, and achieve full native parity in `projects/meme-transpiler-c` and `projects/meme-transpiler`.

**Architecture:** `TerminalSize` joins `BUILTIN_RECORDS` in `src/memelang/ir/schema.py` (mirrored in `checker.meme`), with user redefinition statically refused and lazy emission driven by `used_builtin_records(ir)` in `src/memelang/codegen/base.py`. All 6 reference backends and both self-hosted transpilers implement identical POSIX termios raw-mode bitmasks (preserving `c_oflag`), `atexit`/exit-handler restoration, `TIOCGWINSZ` stdout-then-stdin queries, monotonic-deadline `EINTR`-safe polling with a deterministic canonical key decoder (25 ms ESC follow-up poll, 16-byte CSI cap, strict UTF-8 validation), flushed non-newline printing, and `EINTR`-safe millisecond sleep using zero external runtime dependencies.

**Tech Stack:** Python 3.12+ (`pytest`, Pydantic v2), C11 (`gcc -std=c11 -O2 -lm`), C++20 (`g++ -std=c++20 -O2`), Rust (`rustc --edition=2021 -O`), Go (`go build`, stdlib only), TypeScript/Node (`tsc --target es2022 --module node16`, `node`), self-hosted Memelang (`.meme`).

**Spec:** [2026-12-22-wave-s2-terminal-and-timing-design.md](file:///mnt/ssd/projects/meme/docs/superpowers/specs/2026-12-22-wave-s2-terminal-and-timing-design.md)

## Global Constraints

1. **Agents never commit (`AGENTS.md` Rule 4):** All `git commit` steps are omitted intentionally. Leave the umbrella repo, `projects/meme-transpiler-c`, and `projects/meme-transpiler` uncommitted for coordinator review and commit.
2. **User-locked contracts:** Error channel is `Optional<T>` (never `Result<T, E>`); C++ contract is `g++ -std=c++20`; deterministic heuristic/native parser is the single source of truth; existing locked examples must never change output; all `.meme` files are pure ASCII.
3. **Sandbox command paths:** Inside the sandbox, invoke `/mnt/ssd/projects/meme/.venv/bin/pytest`, `/mnt/ssd/projects/meme/.venv/bin/python`, and `/mnt/ssd/projects/meme/.venv/bin/meme` directly (`uv run` attempts DNS resolution inside the sandbox).
4. **Local Node environment note:** `/usr/bin/node` currently fails to launch due to missing `libsimdjson.so.39`. Always run `tsc --noEmit` to type-check generated TypeScript; run Node runtime parity whenever a working `node` is available, and record TS runtime verification status explicitly if unavailable.
5. **Lockfiles:** Always generate `.meme.lock` files from `/mnt/ssd/projects/meme` because lock source keys are CWD-relative.
6. **Submodule boundary:** Edit `projects/meme-transpiler-c` and `projects/meme-transpiler` inside their own submodule directories, keeping `lexer.meme`, `expr.meme`, `stmt.meme`, and `checker.meme` byte-identical (`diff -q` exit 0).

## Review Focus

The following five failure modes are most likely to bite users and are explicitly assigned to owning tasks and tests:

1. **C/C++ declaration ordering for `TerminalSize` and `meme_opt_TerminalSize`:** `_meme_terminal_size` returns `meme_opt_TerminalSize` (C) or `std::optional<TerminalSize>` (C++). Emitting it before record structs and `opt_types` typedefs breaks compilation. Owned by **Tasks 3, 4, 7** (tested with and without user-defined records).
2. **Automatic raw-mode restore on abnormal exit (`exit with code N`, `fail with`, bounds panic) across all targets including Go:** Go's `os.Exit` skips `defer`, so Go must route exits through `_meme_exit(code int)` calling `_meme_exit_raw_mode()` before `os.Exit(code)`. Owned by **Tasks 3, 4, 5, 7** (tested via `pty.openpty()` asserting cooked flags restored after `exit with code 7`).
3. **Standalone `ESC` vs `ESC [` / `ESC O` EOF/timeout boundaries and >16-byte hostile CSI cap:** `0x1b` + silence -> `"escape"`, `0x1b [` + EOF/silence -> `"alt+["`, `0x1b O` + EOF/silence -> `"alt+O"`, >16 CSI bytes -> `"unknown"` without hanging or overflowing buffers. Owned by **Tasks 3, 4, 5, 7, 8**.
4. **Transitive `TerminalSize` lazy emission without `terminal size`:** Programs constructing `TerminalSize(rows=24, cols=80)` or declaring `Optional<TerminalSize>` / `List<TerminalSize>` without calling `terminal size` must still emit the `TerminalSize` record definition. Owned by **Tasks 1, 3, 4, 5, 7, 8**.
5. **Interactive TTY attachment in `runner/executor.py`:** `program_uses_input(ir)` must return `True` for `ReadKeyExpr` and `EnterRawModeStmt` (including nested inside blocks/functions) so `meme run` attaches interactive stdio. Owned by **Task 1**.

---

### Task 1: IR Schema, Exports, `BUILTIN_RECORDS`, Static Verifier, Base Type Inference & Runner Input Detection

**Files:**
- Modify: `src/memelang/ir/schema.py`
- Modify: `src/memelang/ir/__init__.py`
- Modify: `src/memelang/analyzer/verifier.py`
- Modify: `src/memelang/codegen/base.py`
- Modify: `src/memelang/runner/executor.py`
- Create: `tests/test_wave_s2_ir_verifier.py`

**Interfaces:**
- Consumes: existing `BUILTIN_RECORDS`, `builtin_record_stmt`, `iter_child_exprs`, `iter_stmt_bodies`, `used_builtin_records`, `_expr_uses_input`.
- Produces:
  - `BUILTIN_RECORDS["TerminalSize"] = (("rows", "Int"), ("cols", "Int"))`
  - Expressions: `IsTerminalExpr(expr_type="is_terminal")`, `TerminalSizeExpr(expr_type="terminal_size")`, `ReadKeyExpr(expr_type="read_key", timeout_ms: IRExpr | None = None)`
  - Statements: `EnterRawModeStmt(op="enter_raw_mode", source_line: int | None = None)`, `ExitRawModeStmt(op="exit_raw_mode", source_line: int | None = None)`, `PrintRawStmt(op="print_raw", expressions: list[IRExpr], source_line: int | None = None)`, `SleepMsStmt(op="sleep_ms", duration_ms: IRExpr, source_line: int | None = None)`

- [ ] **Step 1: Write failing tests in `tests/test_wave_s2_ir_verifier.py`**

Cover:
- Pydantic construction and `model_dump()` for all 7 nodes.
- `iter_child_exprs` yields `ReadKeyExpr.timeout_ms` (when set), all `PrintRawStmt.expressions`, and `SleepMsStmt.duration_ms` (confirming `src/memelang/ir/walk.py` traverses them automatically without edits).
- Verifier accepts valid programs:
  - `enter raw mode`, `exit raw mode`.
  - `is terminal` -> `Bool`.
  - `terminal size` -> `Optional<TerminalSize>`, `.rows` (`Int`), `.cols` (`Int`).
  - `TerminalSize(rows=24, cols=80)`, `Optional<TerminalSize>`, `List<TerminalSize>` without `terminal size`.
  - `read key` -> `Optional<String>`; `read key within 50 milliseconds` -> `Optional<String>`.
  - `print without newline "a", 1` -> valid.
  - `sleep 10 milliseconds` -> valid.
- Verifier rejects:
  - `record TerminalSize:` (top-level and imported module) with `"cannot redefine built-in record TerminalSize"`.
  - `read key within "fast" milliseconds`, `sleep 1.5 milliseconds`, `sleep "10" milliseconds`.
  - `print without newline` calling a `Void` function.
- `used_builtin_records(ir)` returns `[builtin_record_stmt("TerminalSize")]` for `TerminalSizeExpr`, `RecordLiteralExpr(record_name="TerminalSize", ...)`, `VarDeclStmt(var_type="Optional<TerminalSize>", ...)`, `EmptyListExpr(element_type="TerminalSize")`, and `[]` otherwise.
- `program_uses_input(ir)` returns `True` for `ReadKeyExpr` and `EnterRawModeStmt` (including nested inside `IfStmt` and `FuncDefStmt`).

- [ ] **Step 2: Run test to verify it fails**

Run: `/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s2_ir_verifier.py`
Expected: `ImportError` / `FAILED` because the new IR classes and `TerminalSize` do not exist yet.

- [ ] **Step 3: Implement schema, exports, verifier, base helpers, and runner detection**

- `src/memelang/ir/schema.py`: add `"TerminalSize": (("rows", "Int"), ("cols", "Int"))` to `BUILTIN_RECORDS`; define the 3 expression classes in `IRExpr` and 4 statement classes in `IRStatement`; call `.model_rebuild()` on all 7.
- `src/memelang/ir/__init__.py`: import and add all 7 classes to `__all__`.
- `src/memelang/analyzer/verifier.py`: import all 7 classes; `BUILTIN_RECORDS` seeding and redefinition refusal automatically cover `TerminalSize` — verify the exact error message `"cannot redefine built-in record TerminalSize"`. Add `_infer_expr_type` cases for `IsTerminalExpr` (`"Bool"`), `TerminalSizeExpr` (`"Optional<TerminalSize>"`), `ReadKeyExpr` (check `timeout_ms` is `"Int"` when not `None`, return `"Optional<String>"`). Add `_verify_stmt` cases for `EnterRawModeStmt` / `ExitRawModeStmt` (no-op), `PrintRawStmt` (same non-`Void` checks as `PrintStmt`), and `SleepMsStmt` (check `duration_ms` is `"Int"`).
- `src/memelang/codegen/base.py`: import `IsTerminalExpr`, `TerminalSizeExpr`, `ReadKeyExpr`; add `TerminalSizeExpr` to `_scan_expr_builtin_records` (so `used_builtin_records(ir)` includes `TerminalSize` whenever `terminal size` appears); add `infer_type` cases returning `"Bool"`, `"Optional<TerminalSize>"`, `"Optional<String>"`.
- `src/memelang/runner/executor.py`: import `EnterRawModeStmt`, `ReadKeyExpr`; return `True` in `_expr_uses_input` for `ReadKeyExpr` and in `_stmts_use_input` for `EnterRawModeStmt`.

- [ ] **Step 4: Run tests to verify pass**

Run: `/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s2_ir_verifier.py tests/test_ir_and_canonical.py tests/test_verifier.py`
Expected: All pass.

---

### Task 2: Deterministic Heuristic Parser, Canonical Decompiler, & LLM Prompt / GBNF

**Files:**
- Modify: `src/memelang/llm/heuristic.py`
- Modify: `src/memelang/ir/canonical.py`
- Modify: `src/memelang/llm/base.py`
- Modify: `src/memelang/llm/llama_cpp.py`
- Create: `tests/test_wave_s2_parser_canonical.py`

**Interfaces:**
- Consumes: Task 1 IR classes.
- Produces: heuristic parsing and `format_expr`/`format_stmt` canonical emission for all 7 Wave S2 constructs; updated LLM prompt/GBNF grammars.

- [ ] **Step 1: Write failing tests in `tests/test_wave_s2_parser_canonical.py`**

Cover:
- Parsing all 7 canonical constructs under `HeuristicProvider` into exact IR nodes.
- Disambiguation & precedence:
  - `define k: String as read key within dt + 10 milliseconds or else ""` parses `ReadKeyExpr(timeout_ms=dt + 10)` wrapped in `OptionalUnwrapOrDefaultExpr`.
  - `define k: Optional<String> as read key or else nothing` and `if is terminal and true:`.
  - `print without newline "a", x + 1` parses as `PrintRawStmt`; bare `print without newline` fails cleanly (does not fall through to `PrintStmt`).
  - `exit raw mode` parses as `ExitRawModeStmt`; `exit with code 3` still parses as `ExitStmt`.
  - Identifiers named `raw`, `enter`, `sleep`, `terminal`, `size` still parse normally in `define`/`set`/`print`/expressions (e.g. `define enter: Int as 1`, `define sleep: Int as 2`, `define raw: String as "ok"`, `define terminal: Bool as false`, `define size: Int as 80`).
  - `is digit "5"`, `is upper "A"`, `is lower "a"`, `is letter "z"`, `read line`, `read line or else nothing`, and `read string from file "x"` remain unchanged.
- Canonical round-trip invariant: `parse(emit(parse(src))) == parse(src)` for all 7 constructs (both `read key` and `read key within ... milliseconds`).
- LLM prompt / GBNF smoke check: `SYSTEM_PROMPT` (or base prompt builder) and GBNF grammar in `llama_cpp.py` contain all 7 `op`/`expr_type` names (`enter_raw_mode`, `exit_raw_mode`, `is_terminal`, `terminal_size`, `read_key`, `print_raw`, `sleep_ms`).

- [ ] **Step 2: Run test to verify it fails**

Run: `/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s2_parser_canonical.py`
Expected: `FAILED` on missing parser/canonical/GBNF support.

- [ ] **Step 3: Implement parser, canonical decompiler, and prompt/GBNF rules**

- `src/memelang/llm/heuristic.py`:
  - Statement ordering: check `enter raw mode` (exact match, case-insensitive), `exit raw mode` (exact match before `exit with code`), `sleep <expr> milliseconds` (non-empty `<expr>`), and `print without newline <expr1>, ...` (checked before `print <expr>`). Reject bare `print without newline` (raises parse error / opaque).
  - Expression ordering: check `is terminal` before `is digit`/`is upper`/`is lower`/`is letter`; check `terminal size` as exact zero-arg primary; check `read key within <expr> milliseconds` (scanning closing `milliseconds` at depth 0) before bare `read key`, both before `read line`/`read string`/`read json`.
  - Do NOT add `enter` or `sleep` to any reserved keyword set.
- `src/memelang/ir/canonical.py`:
  - `format_expr`: `IsTerminalExpr` -> `"is terminal"`, `TerminalSizeExpr` -> `"terminal size"`, `ReadKeyExpr` -> `"read key"` if `timeout_ms is None` else `f"read key within {format_expr(expr.timeout_ms)} milliseconds"`.
  - `format_stmt`: `EnterRawModeStmt` -> `"enter raw mode"`, `ExitRawModeStmt` -> `"exit raw mode"`, `PrintRawStmt` -> `f"print without newline {', '.join(format_expr(e) for e in stmt.expressions)}"`, `SleepMsStmt` -> `f"sleep {format_expr(stmt.duration_ms)} milliseconds"`.
- `src/memelang/llm/base.py` and `src/memelang/llm/llama_cpp.py`: add all 7 IR `op`/`expr_type` names and canonical syntax templates.

- [ ] **Step 4: Run tests to verify pass**

Run: `/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s2_parser_canonical.py tests/test_heuristic_parser.py tests/test_ir_and_canonical.py`
Expected: All pass.

---

### Task 3: Python & C Codegen + Runtime Helpers

**Files:**
- Modify: `src/memelang/codegen/python_gen.py`
- Modify: `src/memelang/codegen/c_gen.py`
- Create: `tests/test_wave_s2_runtime.py`

**Interfaces:**
- Consumes: Task 1 IR nodes + `used_builtin_records(ir)`; Task 2 heuristic parser.
- Produces: full Wave S2 codegen + runtime helpers in `python_gen.py` and `c_gen.py`; reusable cross-target test suite `tests/test_wave_s2_runtime.py` parameterized over `TARGETS` (starting with `["python", "c"]`).

- [ ] **Step 1: Write failing runtime & PTY tests in `tests/test_wave_s2_runtime.py`**

Parameterize `TARGETS = ["python", "c"]` and test:
- **Piped-stdin key decoder matrix** (feed raw bytes via stdin, read until `nothing`):
  - printable ASCII (`"a"`, `" "`, `"~"`)
  - `\r`, `\n` -> `"enter"`; `\t` -> `"tab"`; `0x7f`, `0x08` -> `"backspace"`
  - `0x00` -> `"ctrl+space"`; `0x03` -> `"ctrl+c"`; `0x1a` -> `"ctrl+z"`
  - CSI/SS3: `ESC [ A/B/C/D`, `ESC O A/B/C/D`, `home`/`end` (all variants), `insert`, `delete`, `page_up`, `page_down`, `shift+tab` (`ESC [ Z`), `f1`..`f12` (both SS3 and CSI variants)
  - `ESC` + `"x"` -> `"alt+x"`; standalone `ESC` at EOF -> `"escape"`; `ESC [` at EOF -> `"alt+["`; `ESC O` at EOF -> `"alt+O"`
  - hostile 20-byte CSI (`ESC [ 1;2;3;4;5;6;7;8;9 m`) -> `"unknown"` (terminates cleanly, no hang/overflow)
  - unknown CSI (`ESC [ 9 9 ~`) -> `"unknown"`
  - valid UTF-8 (`"é"`, `"€"`, `"😀"`) -> exact decoded UTF-8 string
  - invalid UTF-8 (overlong `0xC0 0xAF`, surrogate `0xED 0xA0 0x80`, lone continuation `0x80`, truncated `0xE2 0x82`) -> `"unknown"`
- **Timeout & sleep**:
  - `read key within -5 milliseconds` returns `nothing` immediately on empty pipe.
  - `read key within 25 milliseconds` returns `nothing` on idle PTY within bounded wall time (`>= 20 ms`, `< 500 ms`).
  - `sleep -10 milliseconds` and `sleep 0 milliseconds` return immediately; `sleep 30 milliseconds` waits `>= 25 ms`.
- **Non-newline write**:
  - `print without newline "A", 1` followed by `print without newline "B"` outputs exact `"A 1B"` (no trailing `\n`).
  - ANSI escape via `character of 27` + `"[31mhi"` + `character of 27` + `"[0m"` round-trips byte-identically.
- **Record-only / ordering**:
  - Program using `TerminalSize(rows=24, cols=80)` and `List<TerminalSize>` *without* `terminal size` compiles and prints fields.
  - Program using `terminal size` *without* any user-defined records compiles cleanly (C declaration ordering).
- **Non-TTY piped behavior**:
  - `is terminal` is `false`, `terminal size` is `nothing`, `enter raw mode` and `exit raw mode` are clean no-ops.
- **Real-PTY test (`pty.openpty()`, `termios`, `fcntl.ioctl(TIOCSWINSZ)`)**:
  - Set PTY size to `(40, 120)`: `is terminal` is `true`, `terminal size` returns `rows=40, cols=120`.
  - Verify `enter raw mode` clears `ECHO | ICANON | IEXTEN | ISIG` and `BRKINT | ICRNL | INPCK | ISTRIP | IXON`, sets `CS8`, leaves `OPOST` untouched; `exit raw mode` restores original flags.
  - Verify abnormal `exit with code 7` while in raw mode automatically restores original `termios` flags.
  - Verify real-time standalone `ESC` followed by `sleep 60 milliseconds` returns `"escape"` (25 ms follow-up poll), and chunked `ESC [ A` returns `"up"`.

- [ ] **Step 2: Run test to verify failure**

Run: `/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s2_runtime.py`
Expected: `FAILED` (unsupported IR nodes in `python_gen.py` and `c_gen.py`).

- [ ] **Step 3: Implement `python_gen.py` and `c_gen.py`**

Implement all 7 constructs per Spec Section 5:
- Exact POSIX `termios` masks (`OPOST`/`ONLCR` preserved, `TCSAFLUSH`), idempotency, `atexit` restore, safe no-op if `!isatty(0)`.
- `is terminal` = `isatty(0) && isatty(1)`; `terminal size` = `TIOCGWINSZ` on stdout fallback stdin, `nothing` if `rows <= 0 || cols <= 0`.
- Complete canonical key decoder matching Spec Section 5.3 table (25 ms ESC poll, 16-byte CSI cap, strict UTF-8 rejecting overlongs/surrogates/>`U+10FFFF`, monotonic deadline + `EINTR` retry, negative timeout clamped to `0`).
- `print without newline`: space-separated identical formatting, no `\n`, immediate flush.
- `sleep <ms> milliseconds`: `<= 0` no-op, `EINTR`-safe (`time.sleep` / `nanosleep` loop).
- In `c_gen.py`: register `TerminalSize` and `Optional<TerminalSize>` and `Optional<String>` in type collection; emit `_meme_terminal_size` **after** record struct definitions and `meme_opt_TerminalSize` typedefs; emit helpers only when Wave S2 nodes are used (zero bloat on existing programs).

- [ ] **Step 4: Run tests to verify pass**

Run: `/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s2_runtime.py`
Expected: All `python` and `c` tests pass (including real-PTY tests).

---

### Task 4: C++20 & Rust Codegen + Runtime Helpers

**Files:**
- Modify: `src/memelang/codegen/cpp_gen.py`
- Modify: `src/memelang/codegen/rust_gen.py`
- Modify: `tests/test_wave_s2_runtime.py`

**Interfaces:**
- Consumes: Task 1 IR nodes + `used_builtin_records(ir)`; Task 3 test matrix.
- Produces: full Wave S2 codegen + runtime helpers in `cpp_gen.py` (`g++ -std=c++20 -O2`) and standalone zero-crate `rust_gen.py` (`rustc --edition=2021 -O`); `TARGETS` expanded to `["python", "c", "cpp", "rust"]`.

- [ ] **Step 1: Expand `TARGETS` in `tests/test_wave_s2_runtime.py` to include `"cpp"` and `"rust"`**

- [ ] **Step 2: Run test to verify failure**

Run: `/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s2_runtime.py -k "cpp or rust"`
Expected: `FAILED` (unsupported IR nodes in `cpp_gen.py` and `rust_gen.py`).

- [ ] **Step 3: Implement `cpp_gen.py` and `rust_gen.py`**

- `src/memelang/codegen/cpp_gen.py`: mirror C11 POSIX runtime cleanly in C++20 (`<termios.h>`, `<sys/ioctl.h>`, `<poll.h>`, `<time.h>`, `<unistd.h>`, `<cstdlib>`, `<cerrno>`), emit `TerminalSize` / `std::optional<TerminalSize>` before `_meme_terminal_size()`, flush `std::cout << std::flush`.
- `src/memelang/codegen/rust_gen.py`: `std::thread::sleep`, `std::io::Write::flush`, `std::time::Instant`, and minimal `extern "C"` POSIX bindings (`isatty`, `ioctl`, `tcgetattr`, `tcsetattr`, `poll`, `read`, `atexit`) with `#[cfg(target_os = "linux")]` (`u32` `tcflag_t`, `NCCS = 32`, `VMIN = 6`, `VTIME = 5`) and `#[cfg(target_os = "macos")]` (`u64` `tcflag_t`, `NCCS = 20`, `VMIN = 16`, `VTIME = 17`) struct layouts and constants. Implement identical canonical key decoder + strict UTF-8 validation + 25 ms ESC poll + 16-byte CSI cap + `atexit` restore.

- [ ] **Step 4: Run tests to verify pass**

Run: `/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s2_runtime.py`
Expected: All `python`, `c`, `cpp`, and `rust` tests pass (including real-PTY tests).

---

### Task 5: Go & TypeScript Codegen + Runtime Helpers

**Files:**
- Modify: `src/memelang/codegen/go_gen.py`
- Modify: `src/memelang/codegen/ts_gen.py`
- Modify: `tests/test_wave_s2_runtime.py`

**Interfaces:**
- Consumes: Task 1 IR nodes + `used_builtin_records(ir)`; Task 3 test matrix.
- Produces: full Wave S2 codegen + runtime helpers in single-file `go_gen.py` (stdlib only, Linux + macOS) and `ts_gen.py` (Node.js stdlib, zero npm deps); `TARGETS` expanded to all 6 targets.

- [ ] **Step 1: Expand `TARGETS` in `tests/test_wave_s2_runtime.py` to include `"go"` and `"ts"`**

For `"ts"`: always compile with `tsc --target es2022 --module node16 --noEmit` (or emit JS) to prove type-safety; probe whether `node -e "console.log(1)"` works on the host, and skip *only* runtime execution with an explicit `pytest.skip` message referencing `libsimdjson.so.39` if host `node` cannot load shared libraries.

- [ ] **Step 2: Run test to verify failure**

Run: `/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s2_runtime.py -k "go or ts"`
Expected: `FAILED` (unsupported IR nodes in `go_gen.py` and `ts_gen.py`).

- [ ] **Step 3: Implement `go_gen.py` and `ts_gen.py`**

- `src/memelang/codegen/go_gen.py`:
  - Single-file stdlib implementation (`syscall`, `runtime`, `time`, `os`, `unsafe`, `fmt`).
  - `runtime.GOOS`-selected ioctl constants (`0x5413`/`0x5401`/`0x5404` on Linux amd64/arm64; `0x40087468`/`0x40487413`/`0x80487414` on Darwin) and GOOS-selected termios flag/index constants so no build-tag file splits are needed.
  - Route `exit with code N`, `fail with`, assertions, and runtime bounds/parse aborts through `_meme_exit(code int)` which calls `_meme_exit_raw_mode()` before `os.Exit(code)`, plus `defer _meme_exit_raw_mode()` in `main()`.
  - Implement bounded monotonic poll on fd 0 (`syscall.Poll` on Linux via `SYS_POLL`/`SYS_PPOLL` or non-blocking fd + `syscall.SetNonblock` restoring original blocking state) and identical canonical key decoder + strict UTF-8 validation.
- `src/memelang/codegen/ts_gen.py`:
  - `Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms)` for `sleep` (`<= 0` no-op).
  - `process.stdout.write` for `print without newline` (immediate flush).
  - `Boolean(process.stdin.isTTY && process.stdout.isTTY)` for `is terminal`.
  - `process.stdout.rows`/`columns` falling back to `process.stdin.rows`/`columns` for `terminal size` (`null` if `<= 0`).
  - `process.stdin.setRawMode(true/false)` + `process.on("exit", _meme_exit_raw_mode)` for raw mode (idempotent, silent no-op if not TTY).
  - Synchronous fd-0 read (`_fs.readSync(0, byteBuf, 0, 1, null)`) with bounded monotonic timeout polling (handling `EAGAIN`/`EWOULDBLOCK` with short `Atomics.wait` backoff) and identical canonical key decoder + strict UTF-8 validation.

- [ ] **Step 4: Run tests to verify pass**

Run: `/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s2_runtime.py`
Expected: All `python`, `c`, `cpp`, `rust`, `go` tests pass (including real-PTY tests), and `ts` passes `tsc` (plus runtime if working `node` exists).

---

### Task 6: Locked Canonical Example, Docs & Umbrella Corpus Gate

**Files:**
- Create: `examples/advanced/543_terminal_and_timing.meme`
- Create: `examples/advanced/543_terminal_and_timing.meme.lock`
- Modify: `docs/WRITING_GUIDE.md`
- Modify: `docs/COOKBOOK.md`
- Modify: `docs/roadmap.md`

**Interfaces:**
- Consumes: Tasks 1–5 complete umbrella implementation.
- Produces: locked canonical corpus example verified across targets + updated language docs + Wave S2 roadmap checkbox updated once verified.

- [ ] **Step 1: Write `examples/advanced/543_terminal_and_timing.meme`**

Deterministic under non-TTY / piped stdin (no stdin required, exits 0 cleanly):
- Exercises `is terminal`, `terminal size or else TerminalSize(rows=24, cols=80)`, `sz.rows`, `sz.cols`, `enter raw mode`, `exit raw mode`, `print without newline` (including `character of 27` ANSI reset marker or plain non-newline segments keeping stdout clean ASCII for corpus parity), `sleep 0 milliseconds`, `sleep 1 milliseconds`, and `read key within 5 milliseconds or else "none"` (wrapped in `if is terminal:` or verified deterministic when stdin is `/dev/null` -> `"none"`).
- Keep all output strictly deterministic across all 6 targets regardless of whether stdin is `/dev/null` or an empty pipe.

- [ ] **Step 2: Generate lockfile from repo root (`/mnt/ssd/projects/meme`)**

Run: `/mnt/ssd/projects/meme/.venv/bin/meme lock examples/advanced/543_terminal_and_timing.meme --provider heuristic` (or `/mnt/ssd/projects/meme/.venv/bin/meme compile examples/advanced/543_terminal_and_timing.meme --provider heuristic --target python -o /tmp/s2_543.py --lockfile examples/advanced/543_terminal_and_timing.meme.lock`).
Verify lockfile source key is `examples/advanced/543_terminal_and_timing.meme` (CWD-relative).

- [ ] **Step 3: Update `docs/WRITING_GUIDE.md`, `docs/COOKBOOK.md`, and `docs/roadmap.md`**

- Document `TerminalSize(rows: Int, cols: Int)` and all 7 Wave S2 constructs (exact syntax, types, raw-mode restore semantics, canonical key name table, and ANSI color recipe using `print without newline` + `character of 27`).
- Check off **only** the Wave S2 bullet in `docs/roadmap.md` (leave the uncommitted Horizon 3 section untouched).

- [ ] **Step 4: Run umbrella test suite and corpus gate**

Run:
`/mnt/ssd/projects/meme/.venv/bin/pytest -q`
`/mnt/ssd/projects/meme/.venv/bin/python scripts/run_corpus.py --all-targets`
Expected: All unit tests pass and all corpus examples pass (recording TS runtime skip explicitly if host `node` lacks `libsimdjson.so.39`).

---

### Task 7: Native Parity in `projects/meme-transpiler-c` & Static Compiler Rebuild

**Files:**
- Modify (inside `projects/meme-transpiler-c/`): `expr.meme`, `stmt.meme`, `checker.meme`, `cgen.meme`, `cgen_prelude.meme`
- Create (inside `projects/meme-transpiler-c/`): `tests/meme/07_wave_s2_test.meme`, Wave S2 oracle fixtures (`tests/fixtures/wave_s2_*.meme`)
- Modify (inside `projects/meme-transpiler-c/`): `tests/run_oracle_tests.sh`
- Rebuild (inside `projects/meme-transpiler-c/`): `transpiler_c_bin` and static `dist/memelang-compiler`

**Interfaces:**
- Consumes: Task 1–3 exact Wave S2 grammar, verifier rules, and C11 runtime semantics from `c_gen.py`.
- Produces: updated pure-ASCII frontend (`expr.meme`, `stmt.meme`, `checker.meme`), native C transpiler supporting all 7 Wave S2 constructs + `TerminalSize`, rebuilt `transpiler_c_bin` and `dist/memelang-compiler`, and 2 GB-capped Stage 1/2 fixed-point reflexive proof.

- [ ] **Step 1: Add Wave S2 unit test `tests/meme/07_wave_s2_test.meme` and oracle fixtures**

Add fixtures for:
- positive: `wave_s2_terminal.meme` (all 7 constructs + `TerminalSize` fields), `wave_s2_record_only.meme` (`TerminalSize` literal/list without `terminal size`), `wave_s2_key_matrix.meme` (reads keys until `nothing` and prints each).
- negative: `wave_s2_redefine_terminal_size_err.meme`, `wave_s2_bad_timeout_err.meme`, `wave_s2_bad_sleep_err.meme`, `wave_s2_bare_print_raw_err.meme`.

- [ ] **Step 2: Implement frontend + checker updates (`expr.meme`, `stmt.meme`, `checker.meme`)**

Keep all `.meme` code strictly ASCII:
- `expr.meme`: `is terminal`, `terminal size`, `read key within <ms> milliseconds` (before `read key`, before `read line`/`read string`/`read json`).
- `stmt.meme`: `enter raw mode`, `exit raw mode` (before `exit with code`), `print without newline <exprs>` (before `print`), `sleep <ms> milliseconds` (`enter`/`sleep` NOT reserved).
- `checker.meme`: add `"TerminalSize"` to `is_builtin_record_name` and `TerminalSize(rows: Int, cols: Int)` to `builtin_record_defs`; add type checks for all 7 constructs (matching `verifier.py` error messages).

- [ ] **Step 3: Implement C backend updates (`cgen_prelude.meme`, `cgen.meme`)**

- `cgen_prelude.meme`: emit exact POSIX termios/ioctl/poll/nanosleep helpers, `atexit` restore, and canonical key decoder matching `c_gen.py` semantics (gated cleanly so existing non-S2 oracle output stays unchanged).
- `cgen.meme`: register `TerminalSize`, `Optional<TerminalSize>`, and `Optional<String>` in type collection; emit `_meme_terminal_size` after record structs and `opt_types` typedefs; emit C11 code for all 7 constructs.

- [ ] **Step 4: Rebuild `transpiler_c_bin` and run 2 GB-capped Stage 1/2 reflexive proof**

From `projects/meme-transpiler-c/`:
- Transpile `main.meme` with existing `transpiler_c_bin` -> compile Stage 1 binary with `gcc -std=c11 -O2`.
- Under `RLIMIT_AS = 2 GiB`, run Stage 1 `transpile main.meme` -> `stage1.c`, compile Stage 2 binary with `gcc -std=c11 -O2`.
- Under `RLIMIT_AS = 2 GiB`, run Stage 2 `transpile main.meme` -> `stage2.c`.
- Verify `diff -u stage1.c stage2.c` is 0 bytes with identical SHA-256 checksums.
- Promote Stage 2 as `transpiler_c_bin` and rebuild stripped static `dist/memelang-compiler`.

- [ ] **Step 5: Run `meme test` and expanded `tests/run_oracle_tests.sh`**

From `projects/meme-transpiler-c/`:
- `/mnt/ssd/projects/meme/.venv/bin/meme test --target python` (verifies `07_wave_s2_test.meme` and existing tests).
- `bash tests/run_oracle_tests.sh` (existing oracle + Wave S2 piped matrix + real-PTY test + negative static checks).
Expected: 100% pass, 0 diffs vs reference `c_gen.py` output.

---

### Task 8: Native Parity in `projects/meme-transpiler`

**Files:**
- Modify (inside `projects/meme-transpiler/`): sync `lexer.meme`, `expr.meme`, `stmt.meme`, `checker.meme` byte-identically from `projects/meme-transpiler-c/`; update `transpile.meme`
- Create (inside `projects/meme-transpiler/`): `tests/meme/07_wave_s2_test.meme`
- Rebuild (inside `projects/meme-transpiler/`): `transpiler_bin`

**Interfaces:**
- Consumes: Task 7 byte-identical frontend (`lexer.meme`, `expr.meme`, `stmt.meme`, `checker.meme`); Task 3 Python runtime semantics from `python_gen.py`.
- Produces: updated Python transpiler `transpiler_bin` passing Wave S2 Python oracle parity (piped + PTY + negative static checks).

- [ ] **Step 1: Sync frontend byte-identically from `projects/meme-transpiler-c/`**

Copy `lexer.meme`, `expr.meme`, `stmt.meme`, `checker.meme` and verify:
`for f in lexer.meme expr.meme stmt.meme checker.meme; do diff -q "projects/meme-transpiler-c/$f" "projects/meme-transpiler/$f"; done`
Expected: exit 0 on all 4 files.

- [ ] **Step 2: Update `transpile.meme` with Wave S2 Python codegen & helpers**

Emit lazy `TerminalSize` dataclass + JSON codec whenever referenced (`TerminalSizeExpr` or type annotation/literal), stdlib termios/select/fcntl/struct/atexit runtime helpers matching `python_gen.py`, and codegen for all 7 constructs.

- [ ] **Step 3: Add `tests/meme/07_wave_s2_test.meme`, rebuild `transpiler_bin`, and run Python oracle parity**

- Compile `main.meme` via `transpiler_c_bin` (or `meme build --provider heuristic`) to update `transpiler_bin`.
- Run `/mnt/ssd/projects/meme/.venv/bin/meme test --target python` inside `projects/meme-transpiler/`.
- Run Wave S2 Python oracle parity comparing `meme compile --provider heuristic --target python` vs `./transpiler_bin transpile` across piped key matrix, non-newline flush, sleep, `TerminalSize` record-only, real-PTY test (including exit restore), and negative static checks.
Expected: 100% pass, byte-identical stdout and exit codes.

---

### Task 9: Final Verification & Hygiene Gate

**Files:** none modified (verification only).

- [ ] **Step 1: Run umbrella suite and corpus gate**

Run:
`/mnt/ssd/projects/meme/.venv/bin/pytest -q`
`/mnt/ssd/projects/meme/.venv/bin/python scripts/run_corpus.py --all-targets`
Expected: green (with explicit note on Node `libsimdjson.so.39` if TS runtime execution is blocked by host env).

- [ ] **Step 2: Cross-target byte-parity spot-check on `examples/advanced/543_terminal_and_timing.meme`**

Compile to isolated per-target scratch directories under `/tmp/wave_s2_parity/`, run each binary in its own subdir, and compare `sha256sum` of stdout across Python, C, C++20, Rust, Go (and native `memelang-compiler` C output, plus Node if available).

- [ ] **Step 3: Verify submodule frontend parity, clean `/tmp`, and confirm zero commits**

- `for f in lexer.meme expr.meme stmt.meme checker.meme; do diff -q "projects/meme-transpiler-c/$f" "projects/meme-transpiler/$f"; done`
- `rm -rf /tmp/wave_s2_parity /tmp/s2_543.py`
- `git status --short && git log -n 1 --oneline` in `/mnt/ssd/projects/meme`, `projects/meme-transpiler-c`, and `projects/meme-transpiler`.
Expected: zero stray build/scratch files, HEAD unchanged (zero commits).
