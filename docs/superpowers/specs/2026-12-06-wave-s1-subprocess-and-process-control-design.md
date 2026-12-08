# Track 1B / Wave S1: Subprocess Execution & Process Control Design

Date: 2026-12-06
Status: Draft — awaiting user review before implementation planning

---

## 1. Intent, Context, and Multi-Wave Roadmap Alignment

### Why Wave S1 Comes First

User feedback highlighted two gaps:
1. Documentation drift in `docs/WRITING_GUIDE.md` and `docs/COOKBOOK.md` still labels Batch C1–C3 constructs (`Map<K, V>`, `list files in`, `move`/`copy`/`rename file`, `create directory`, `append ... to file`, `read lines from file`, `current epoch seconds`, `environment variable`, `fail with`, `sort`, `filter`, `match`/`when`/`otherwise`) as **"Python toolchain only"** even though they now work natively (`76/76` C oracle + `11/11` Python C3 oracle + 2 GB reflexive proof).
2. Four genuinely missing systems capability groups remain absent across all generated targets:
   - **Wave S1 (this spec) — Subprocess Execution & Process Control**: captured and interactive subprocess execution, `current directory`, `change directory`, `try change directory`, `set environment variable`, and EOF-aware `read line`.
   - **Wave 2 — Raw Bytes I/O & File Metadata** *(future dedicated spec)*: binary byte reads/writes, byte slicing / integer decoding, and file stat queries (`file size`, `modified time`, `is directory`) for native binary parsers (e.g., EXIF / PDF / PNG headers).
   - **Wave 3 — HTTP Client** *(future dedicated spec)*: `http get` / `http post` across all six targets + native C (including single-binary TLS strategy).
   - **Wave 4 — Directory Watching & Sleep** *(future dedicated spec)*: millisecond sleep and directory change polling/events.

Note that domain decoders such as **PDF text extraction** and **EXIF parsing** belong at the library or application level rather than as compiler builtins. Wave S1 immediately lets Memelang programs shell out to established system utilities (such as `pdftotext` or `exiftool`) while also directly unblocking **Track 2 (`memesh` / Memeshell)** in `docs/roadmap.md`.

---

## 2. User-Locked Decisions

1. **Argv-list subprocess invocation only (`List<String>`)**: External commands take a structured `List<String>` (`argv`), never an implicit shell string. Every backend executes `argv` directly without invoking `/bin/sh` or `cmd.exe`, eliminating shell-injection vulnerabilities by construction. Callers who explicitly want shell pipelines or globs pass `["sh", "-c", "..."]`.
2. **Always-`Optional` subprocess return channels**:
   - `run command <argv>` returns `Optional<ProcessResult>`.
   - `run interactive <argv>` returns `Optional<Int>`.
   - Both return `nothing` when `argv` is empty, `argv[0]` is empty, or the process fails to spawn (`ENOENT`, `EACCES`, `ENOTDIR`, etc.), and return a present value for any spawned process regardless of whether its exit code is zero or non-zero.
3. **Dual `change directory` surface for scripts vs shells**:
   - `change directory <path>` (statement): changes the process working directory or prints an error and exits with code `1` on failure (consistent with `create directory` and `move file`).
   - `try change directory <path>` (expression -> `Bool`): changes the process working directory and returns `true` on success or `false` on failure without terminating interactive shells or REPLs.
4. **Repository & compiler non-negotiables preserved (`AGENTS.md`)**:
   - The deterministic heuristic/native parser is the single source of truth; no LLM-only constructs.
   - Error channel is `Optional<T>`, never `Result<T, E>`.
   - The C++ reference contract remains `g++ -std=c++20`.
   - Every new language construct ships all 7 umbrella artifacts (schema/walk, verifier, canonical decompiler, all 6 codegens, parity/security tests, parser/prompt/GBNF rules, docs + locked example) **plus** native parity in `projects/meme-transpiler-c` and `projects/meme-transpiler`.
   - Agents never commit; working trees remain uncommitted for coordinator review.

---

## 3. Architecture: Shared `BUILTIN_RECORDS` Registry

Rather than hardcoding `ProcessResult` as an ad-hoc primitive type duplicated across 8 codegens, both the static verifier and all code generators share a canonical built-in record registry (`BUILTIN_RECORDS`), designed to scale cleanly to future `FileInfo` (Wave 2), `HttpResponse` (Wave 3), and `DirEvent` (Wave 4):

```python
BUILTIN_RECORDS: dict[str, tuple[tuple[str, str], ...]] = {
    "ProcessResult": (
        ("exit_code", "Int"),
        ("stdout", "String"),
        ("stderr", "String"),
    ),
}
```

### Verification & Static Rules

1. **Always available without declaration**: `verifier.py` and `checker.meme` seed `BUILTIN_RECORDS` alongside user-defined records so `ProcessResult`, `Optional<ProcessResult>`, `List<ProcessResult>`, `Map<String, ProcessResult>`, record fields of type `ProcessResult`, and functions accepting/returning `ProcessResult` type-check cleanly.
2. **Redefinition forbidden**: Defining `record ProcessResult:` in user code or an imported module fails static verification with `"cannot redefine built-in record ProcessResult"` in both `verifier.py` and `checker.meme`.
3. **Field access & literals**: `res.exit_code` (`Int`), `res.stdout` (`String`), `res.stderr` (`String`), record equality (`==`/`!=`), `print`, JSON serialization/parsing (excluding unsupported types as usual), and explicit `ProcessResult(exit_code=0, stdout="", stderr="")` construction work through each backend's existing record pipeline.

### Lazy Codegen Emission

- Every backend (Python, C, C++, Rust, Go, TypeScript, plus `cgen.meme` and `transpile.meme`) collects type usage across the AST/IR and lazily prepends the `ProcessResult` record definition (`dataclass` / `struct` / `interface`) using its existing record emitter whenever either `"ProcessResult"` or `RunCommandExpr` appears anywhere in the program (including transitively inside `Optional<ProcessResult>` or helper modules).
- C/C++/Rust/Go/TS/Python helper functions for `run command` return `Optional<ProcessResult>` constructed from that exact generated `ProcessResult` record type (e.g., `meme_opt_ProcessResult` in C).

---

## 4. Canonical Language Surface, IR Schema, and Static Verification

All 7 new constructs live in the canonical English surface, Pydantic IR (`src/memelang/ir/schema.py`), `walk.py`, `ir/canonical.py`, `verifier.py`, `llm/heuristic.py`, `llm/base.py`, `llm/llama_cpp.py`, and self-hosted `expr.meme` / `stmt.meme` / `checker.meme`.

| Construct | Kind | Canonical Syntax | IR Node & Fields | Static Type Constraints | Return / Effect |
|---|---|---|---|---|---|
| Captured subprocess | Expr | `run command <argv>` | `RunCommandExpr(expr_type="run_command", argv: IRExpr)` | `argv` must have type `List<String>` | `Optional<ProcessResult>` |
| Passthrough subprocess | Expr | `run interactive <argv>` | `RunInteractiveExpr(expr_type="run_interactive", argv: IRExpr)` | `argv` must have type `List<String>` | `Optional<Int>` |
| Query cwd | Expr | `current directory` | `CurrentDirExpr(expr_type="current_dir")` | none | `String` |
| Change cwd (halt) | Stmt | `change directory <path>` | `ChangeDirStmt(op="change_dir", path: IRExpr, source_line: int \| None = None)` | `path` must have type `String` | `Void` (exits 1 on failure) |
| Change cwd (fallible) | Expr | `try change directory <path>` | `TryChangeDirExpr(expr_type="try_change_dir", path: IRExpr)` | `path` must have type `String` | `Bool` |
| Set env var | Stmt | `set environment variable <name> to <value>` | `SetEnvVarStmt(op="set_env_var", var_name: IRExpr, value: IRExpr, source_line: int \| None = None)` | `var_name` and `value` must both have type `String` | `Void` (exits 1 on invalid name) |
| EOF-aware stdin line | Expr | `read line or else nothing` / `read line or else <default>` | `ReadLineOptExpr(expr_type="read_line_opt", prompt: str = "", default_val: IRExpr \| None = None)` | When `default_val is not None` and not `OptionalNoneExpr`: `default_val` must have type `String` | `Optional<String>` when `default_val is None` or `OptionalNoneExpr`; `String` otherwise |

### Schema, IR Walk, & Canonical Emitter Notes

- In `src/memelang/ir/schema.py`, add `RunCommandExpr`, `RunInteractiveExpr`, `CurrentDirExpr`, `TryChangeDirExpr`, `ReadLineOptExpr` to `IRExpr`, and `ChangeDirStmt`, `SetEnvVarStmt` to `IRStatement`.
- `ReadLineOptExpr.default_val` representation mirrors `ReadFileStringExpr` and `EnvVarExpr`:
  - `read line or else nothing` parses with `default_val=OptionalNoneExpr()` (static type `Optional<String>`).
  - `read line or else <expr>` parses with `default_val=<expr>` (static type `String`, verified as `String`).
  - Plain `read line` (with optional prompt) remains `ReadInputExpr` untouched, preserving zero behavioral change on all existing programs and lockfiles.
- Update `walk.py` (`walk_expr` / `walk_stmt`) so opaque checks, identifier scans, and static passes traverse `argv`, `path`, `var_name`, `value`, and `default_val`.
- Canonical emission (`ir/canonical.py`) formats each node deterministically in its canonical syntax above, guaranteeing `parse(emit(parse(src))) == parse(src)`.
- LLM JSON grammar & prompt rules (`llm/base.py`, `llm/llama_cpp.py`) include all 7 IR ops/expr_types and canonical phrase templates in GBNF and system instructions.

### Deterministic Parser & Self-Hosted Disambiguation Rules

1. **`set environment variable <name> to <value>`**: Must be checked in statement parsing (`heuristic.py` and `stmt.meme`) **before** the generic `set <target> to <expr>` assignment branch (otherwise `"environment variable ..."` would be misread as an assignment target). Scan `to` at bracket/brace/paren depth 0 tracking `slice_skip` (consistent with `set` / `append` / `copy`). Allow both `set environment variable ...` and `set environment var ...` in input if trivial, canonicalizing to `set environment variable <name> to <value>`.
2. **`read line or else ...`**: Must match **before** generic `read line` in `heuristic.py` and `expr.meme` (ahead of `read_file` / `read_file_lines` fallback) so `"or else"` is attached to `ReadLineOptExpr` cleanly and does not hit `read_file` or get split. Note that chained `read line or else environment variable "D" or else "fallback"` parses right-associatively (`or else` precedence).
3. **`run command <argv>`, `run interactive <argv>`, `try change directory <path>`**: Parsed as prefix expressions stopping cleanly at comparison/logical/`or else` boundaries (matching `parse_fs_env_prefix_expr` in `expr.meme` and expression precedence in `heuristic.py`), so constructs like `define res as run command ["echo", a + b] or else nothing` and `if try change directory base + "/sub":` parse cleanly without extra parentheses.
4. **Type-collection in C codegen (`c_gen.py`, `cgen.meme`)**: Ensure `Optional<ProcessResult>`, `ProcessResult`, `Optional<Int>`, and `Optional<String>` are automatically registered in `all_types` / type collection whenever the corresponding IR nodes appear so the required `meme_opt_*` wrapper structs are always emitted.

---

## 5. Cross-Target Runtime Semantics & Security Contract

Every runtime helper below must produce identical observable behavior across Python, C, C++, Rust, Go, TypeScript, and the self-hosted C/Python transpilers.

### 5.1 Captured & Interactive Subprocess (`run command`, `run interactive`)

- **No shell invocation**:
  - **C / C++**: `fork()` + `execvp(argv_c[0], argv_c)`.
  - **Python**: `_meme_subprocess.run(argv, shell=False, ...)`
  - **Rust**: `std::process::Command::new(&argv[0]).args(&argv[1..])`
  - **Go**: `exec.Command(argv[0], argv[1:]...)`
  - **TypeScript (Node)**: `child_process.spawnSync(argv[0], argv.slice(1), { shell: false, ... })`
- **Pre-spawn / spawn failure (`nothing`)**:
  - If `len(argv) == 0` or `argv[0] == ""`, immediately return `nothing` (`None` / `{0}` / `std::nullopt` / `null`) without calling `fork`/`exec`.
  - If an intermediate path element of `argv` contains an interior NUL byte (impossible in C `const char*` but possible in Python/Rust/Go/Node strings), reject cleanly as spawn failure (`nothing`).
  - On `fork`/`exec`/spawn failure (`ENOENT`, `EACCES`, `ENOTDIR`, `EPERM`, etc.), return `nothing`.
- **Deadlock-free pipe capture & exec-error channel in C / C++**:
  - Create three pipes via `pipe()`: `out_pipe[2]` (stdout), `err_pipe[2]` (stderr), and `exec_pipe[2]` (with `fcntl(exec_pipe[1], F_SETFD, FD_CLOEXEC)`).
  - In `run command`, redirect child stdin to `/dev/null` (`open("/dev/null", O_RDONLY)` + `dup2`) so non-interactive child commands never hang reading parent stdin; in `run interactive`, inherit parent `STDIN_FILENO`, `STDOUT_FILENO`, and `STDERR_FILENO` verbatim.
  - In child for `run command`: `dup2(out_pipe[1], STDOUT_FILENO)`, `dup2(err_pipe[1], STDERR_FILENO)`, close all pipe fds except `exec_pipe[1]` (which closes automatically on successful `execvp` thanks to `FD_CLOEXEC`). If `execvp` fails, child writes `errno` (`int`) to `exec_pipe[1]` and calls `_exit(127)`.
  - Parent closes write ends of `out_pipe`, `err_pipe`, and `exec_pipe[1]`, drains `out_pipe[0]` and `err_pipe[0]` concurrently using `poll()` (`<poll.h>`) into dynamically grown buffers (checked `realloc` exiting `1` on OOM, appending `'\0'`), and reads `exec_pipe[0]`: if `exec_pipe[0]` yielded an `errno` integer, `waitpid` reaps child, buffers are freed, and parent returns `nothing`.
  - Use the exact same `exec_pipe[2]` (`FD_CLOEXEC`) mechanism for `run interactive` (`fork` + `execvp` inheriting stdin/stdout/stderr) so failed `execvp` reliably returns `nothing` rather than `optional 127`.
- **Signal & exit-code normalization**:
  - `WIFEXITED(status)` -> `WEXITSTATUS(status)` (`0..255`).
  - `WIFSIGNALED(status)` -> `128 + WTERMSIG(status)`.
  - Apply matching normalization in Python (`rc < 0` -> `128 + (-rc)`), Rust (`status.code().unwrap_or_else(|| 128 + status.signal().unwrap_or(15))` via `std::os::unix::process::ExitStatusExt` with safe fallback), Go (`if err == nil { 0 } else if ExitError { ws := ee.Sys().(syscall.WaitStatus); if ws.Signaled() { 128 + int(ws.Signal()) } else { ee.ExitCode() } }`), and TypeScript (`res.status !== null ? res.status : (res.signal ? 128 + (os.constants.signals[res.signal] ?? 15) : 1)`).
- **Output preservation & buffer limits**:
  - `stdout` and `stderr` strings preserve exact raw text emitted by the child (including trailing newlines and `\r\n`).
  - In TypeScript/Node, pass `maxBuffer: 64 * 1024 * 1024` (64 MiB) instead of Node's tiny default 1 MiB limit so large command outputs do not artificially fail.
  - Decode stdout/stderr as UTF-8 (`errors="replace"` in Python, lossy UTF-8 in Rust, raw UTF-8 strings in C/C++/Go) and retry `EINTR` loops on `poll`/`read`/`waitpid`.

### 5.2 Working Directory (`current directory`, `change directory`, `try change directory`)

- **`current directory`**: Calls OS `getcwd` (using a dynamically grown loop in C — never a fixed-size stack overflow or truncation — or `getcwd` wrapped in `std::string` / `os.getcwd()` / `env::current_dir()` / `os.Getwd()` / `process.cwd()`). On OS failure, prints `"Error getting current directory"` and exits with code `1`. Returns exact normalized OS path string (POSIX physical/logical cwd parity).
- **`change directory <path>` / `try change directory <path>`**:
  - Trims leading/trailing whitespace from `<path>` (matching all other path operations in Memelang).
  - Operates strictly on the real working directory (**no** `MEME_SOURCE_DIR` fallback redirection).
  - Rejects empty trimmed path as failure.
  - Note on symlinks: unlike destructive file overwrites (`O_NOFOLLOW`), POSIX directory symlinks (e.g., `/tmp` or workspace aliases) are routinely traversed by `chdir`/`cd`, so standard `chdir` semantics apply consistently across all 6 targets.
  - `change directory <path>`: on failure, prints `f"Error changing directory: {path}"` and exits with code `1`.
  - `try change directory <path>`: returns `true` on success, `false` on failure.

### 5.3 Environment Mutation (`set environment variable <name> to <value>`)

- Validates `<name>` strictly without trimming: rejects empty string `""` and any name containing `'='` or interior `'\0'`. Notice `environment variable` lookup keys are exact names (`PATH`, `FOO`), so checking `!name || name[0] == '\0' || strchr(name, '=') != NULL` in C (and `'=' in name or '\0' in name or name == ""` across higher-level runtimes) prevents invalid `setenv` keys consistently.
- On invalid key or OS `setenv` error, prints `f"Error setting environment variable: {name}"` and exits with code `1`.
- Updates the process environment in-place (`setenv(name, value ? value : "", 1)` in C/C++, `_meme_os.environ[name] = value`, `std::env::set_var` — noting Rust Edition 2021 vs safe wrapper, `os.Setenv`, `process.env[name] = value`).
- Safety interaction with `environment variable` (`_meme_env_var`): Because Batch C3 security hardening updated `_meme_env_var` and `_meme_env_var_or` in C to copy `getenv()` results onto the heap, calling `setenv()` afterwards cannot invalidate previously returned `String` values (zero UAF).

### 5.4 EOF-Aware Stdin Reading (`read line or else ...`)

- Preserves prompt suppression when `MEME_QUIET_PROMPTS` is `1` / `true` / `yes` (identical to existing `_meme_read_line`, though canonical Wave S1 forms have `prompt=""`).
- Reads a single line from stdin up to `'\n'` or EOF using a dynamically resizing buffer in C/C++ (so lines longer than 4096 bytes never split across calls; checked `realloc` exits 1 on OOM).
- **EOF vs blank line distinction**:
  - If EOF occurs before *any* byte is read, returns `nothing` (and for `read line or else <default>`, evaluates `<default>` lazily and returns it).
  - If a blank line (`"\n"` or `"\r\n"`) is read, at least 1 byte was read: trailing `"\n"` and any `"\r"` immediately preceding it are stripped, returning `optional ""` (`is nothing == false`).
  - If the final line before EOF has text without a trailing newline (e.g. `"abc"` followed immediately by EOF), returns `optional "abc"`. Subsequent read returns `nothing`.
- Strips trailing `"\r"` / `"\n"` identically across all 6 targets: Python strips single trailing `\r\n` or `\n` via `sys.stdin.readline()` (`""` = EOF -> `None`; `line[:-1]` if ends with `\n`, then `line[:-1]` if ends with `\r`), matching C (`if (len > 0 && buf[len-1] == '\n') len--; if (len > 0 && buf[len-1] == '\r') len--;`), Rust (`BufRead::read_line`), Go (`bufio.Reader.ReadString('\n')`), and TypeScript (shared synchronous line reader consuming stdin bytes cleanly without buffering ahead across subprocesses!).
  - *Important TypeScript / Node.js detail*: Do **not** buffer all of stdin up front via `fs.readFileSync(0)`, because a program mixing `read line or else nothing` and `run interactive` must consume only one line at a time from fd `0` (`fs.readSync(0, byteBuf, 0, 1, null)` loop until `\n` or EOF), matching single-line C `getline` / Python `sys.stdin.readline()` behavior without advancing past subsequent interactive child input.

---

## 6. Deliverables: 7-Artifact Rule + Native Parity + Batch C1–C3 Docs Truth-Up

### Umbrella (`src/memelang/`) — 7 Artifacts

1. **Schema & IR Walk**: `src/memelang/ir/schema.py` (`RunCommandExpr`, `RunInteractiveExpr`, `CurrentDirExpr`, `TryChangeDirExpr`, `ReadLineOptExpr`, `ChangeDirStmt`, `SetEnvVarStmt`) and `src/memelang/ir/walk.py`.
2. **Verifier & Built-in Record Registry**: `src/memelang/analyzer/verifier.py` (`BUILTIN_RECORDS` with `ProcessResult`, collision refusal, type checking for all 7 constructs).
3. **Canonical Decompiler**: `src/memelang/ir/canonical.py` (exact round-trip emission for all 7 constructs).
4. **All 6 Codegens**:
   - `src/memelang/codegen/python_gen.py`
   - `src/memelang/codegen/c_gen.py`
   - `src/memelang/codegen/cpp_gen.py`
   - `src/memelang/codegen/rust_gen.py`
   - `src/memelang/codegen/go_gen.py`
   - `src/memelang/codegen/ts_gen.py`
   *(Plus shared record/type collection support in `codegen/base.py` / per-target generators.)*
5. **Parity & Security Tests**: Cross-target 6-way runtime tests in `tests/` (pipe deadlock >128 KB, shell-metacharacter literal preservation, signal/exit codes, missing binary `nothing`, `current directory` / `change directory` / `try change directory`, `set environment variable` invalid-name rejection & child visibility, `read line or else` blank-line vs EOF, `ProcessResult` redefinition rejection).
6. **Deterministic Parser & LLM Prompt / GBNF**: `src/memelang/llm/heuristic.py`, `src/memelang/llm/base.py`, `src/memelang/llm/llama_cpp.py`.
7. **Docs & Locked Example**:
   - New canonical example `examples/advanced/542_subprocess_and_process_control.meme` + generated `.meme.lock` verified across all 6 targets via `scripts/run_corpus.py --all-targets`.
   - **Docs Truth-Up**: Update `docs/WRITING_GUIDE.md` and `docs/COOKBOOK.md` to:
     - Remove stale *"Python toolchain only"* markers from Batch C1–C3 features now native (`Map<K, V>`, `empty Set<T>` / `remove from set`, `match`/`when`/`otherwise`, `sort`, `filter`, `read json file ... as List<T>`, `write List<Record> as json`, `append`/`copy`/`move`/`rename file`, `create directory`, `list files in`, `read lines from file`, `current epoch seconds`, `environment variable`, `fail with`, string/char builtins). Keep accurate *"Python toolchain only"* notes only where constructs remain Python-only (e.g., set literal syntax `{5, 1}`, conversational/interactive headers, 1-based `list item 1`, etc. as verified against `projects/meme-transpiler-c`).
     - Document all Wave S1 constructs (`run command`, `run interactive`, `ProcessResult`, `current directory`, `change directory`, `try change directory`, `set environment variable`, `read line or else ...`).
   - Update `docs/roadmap.md` to check off Wave S1 once verified.

### Native Parity (`projects/meme-transpiler-c` & `projects/meme-transpiler`)

- **Shared byte-identical frontend**: Add Wave S1 expression parsing (`expr.meme`), statement parsing (`stmt.meme`), `BUILTIN_RECORDS` + type checks (`checker.meme`), synced byte-identically across `projects/meme-transpiler-c` and `projects/meme-transpiler` (`diff -q` exit 0).
- **Self-hosted C backend**: Update `cgen_prelude.meme` (POSIX `fork`/`execvp`/`poll` helpers, `getcwd`, `chdir`, `setenv`, `getline` EOF-aware reader) and `cgen.meme` (lazy `ProcessResult` struct emission, `Optional<ProcessResult>` / `Optional<Int>` type collection, IR codegen), rebuild `transpiler_c_bin`.
- **Self-hosted Python backend**: Update `transpile.meme` (`subprocess` import + helpers, lazy `ProcessResult` dataclass + parser/serializer, IR codegen), rebuild `transpiler_bin`.

---

## 7. Verification Contract

Before claiming Wave S1 complete (working trees still uncommitted per `AGENTS.md` Rule 4):

1. **Umbrella suite & corpus gate**:
   - `pytest -q` (and `pytest -q tests/test_llm_providers.py` if CUDA shared libs require unsandboxed run) — 100% pass.
   - `python scripts/run_corpus.py --all-targets` — 100% pass across all canonical examples × 6 targets (including new `542_subprocess_and_process_control.meme` and untouched outputs on all existing locked examples).
2. **Self-hosted C & Python oracle parity**:
   - Expand `projects/meme-transpiler-c/tests/run_oracle_tests.sh` with Wave S1 positive (oracle + native C11) and negative static-check cases (empty argv / missing binary, stdout+stderr capture >128 KB pipe stress, shell metacharacters, `run interactive`, `current directory` / `change directory` / `try change directory`, `set environment variable` invalid `=` rejection & child visibility, `read line or else` blank-line vs EOF, `ProcessResult` redefinition refusal) — 100% pass.
   - Run Python Wave S1 oracle parity (`meme compile --provider heuristic --target python` vs `transpiler_bin transpile`) across all Wave S1 positive + negative cases — 100% pass.
   - Run `meme test --target python` in both `projects/meme-transpiler-c` and `projects/meme-transpiler` (adding `06_wave_s1_test.meme`) — 0 failures.
3. **2 GB-capped reflexive C self-compilation proof**:
   - Run Stage 1 (`./transpiler_c_bin transpile main.meme`) under `RLIMIT_AS = 2 GiB`, compile with `gcc -std=c11 -O2`, run Stage 2 under `RLIMIT_AS = 2 GiB`, and confirm `diff -u` is 0 bytes with identical SHA-256 checksums.
4. **Hygiene**:
   - Verify `diff -q` byte-identity on `lexer.meme`, `expr.meme`, `stmt.meme`, `checker.meme` across both transpiler submodules, clean all `/tmp` scratch outputs, and confirm `git status --short` shows zero unintended files and zero commits.
