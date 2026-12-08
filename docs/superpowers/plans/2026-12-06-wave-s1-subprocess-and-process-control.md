# Track 1B / Wave S1: Subprocess Execution & Process Control Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement all 7 Wave S1 constructs (`run command`, `run interactive`, `current directory`, `change directory`, `try change directory`, `set environment variable`, `read line or else ...`) plus the shared `BUILTIN_RECORDS` (`ProcessResult`) registry across all 7 umbrella artifacts (`src/memelang/`), ship a new locked canonical example + Batch C1–C3 & Wave S1 docs truth-up, and achieve full native parity in `projects/meme-transpiler-c` and `projects/meme-transpiler`.

**Architecture:** `BUILTIN_RECORDS` in `src/memelang/ir/schema.py` (mirrored in `checker.meme`) registers `ProcessResult(exit_code: Int, stdout: String, stderr: String)` cleanly alongside user records while rejecting user redefinition. Each backend lazily prepends `ProcessResult` into its existing record pipeline via `used_builtin_records(ir)` in `src/memelang/codegen/base.py`. Subprocess execution is strictly argv-list (`List<String>`) with zero shell invocation, `Optional<T>` error channels (`nothing` on empty argv / empty `argv[0]` / NUL byte / spawn failure), concurrent `poll()` + `FD_CLOEXEC` exec-error pipe in C/C++, and byte-at-a-time fd-0 reading in Node/Go to preserve subsequent `run interactive` stdin.

**Tech Stack:** Python 3.12+ (`pytest`, Pydantic v2), C11 (`gcc -std=c11 -O2 -lm`), C++20 (`g++ -std=c++20 -O2`), Rust (`rustc --edition=2021 -O`), Go (`go build`), TypeScript/Node (`tsc --target es2022 --module node16`, `node`), self-hosted Memelang (`.meme`).

**Spec:** [2026-12-06-wave-s1-subprocess-and-process-control-design.md](file:///mnt/ssd/projects/meme/docs/superpowers/specs/2026-12-06-wave-s1-subprocess-and-process-control-design.md)

## Global Constraints (Non-Negotiable)

1. **Agents never commit (`AGENTS.md` Rule 4):** All `git commit` steps are omitted intentionally. Leave the umbrella repo, `projects/meme-transpiler-c`, and `projects/meme-transpiler` uncommitted for coordinator review and commit.
2. **User-locked contracts:** Error channel is `Optional<T>` (never `Result<T, E>`); C++ contract is `g++ -std=c++20`; deterministic heuristic/native parser is the single source of truth; existing locked examples must never change output; all `.meme` files are pure ASCII.
3. **Sandbox command paths:** Inside the sandbox, invoke `/mnt/ssd/projects/meme/.venv/bin/pytest`, `/mnt/ssd/projects/meme/.venv/bin/python`, and `/mnt/ssd/projects/meme/.venv/bin/meme` directly (`uv run` attempts PyPI DNS resolution). The 3 `llama_cpp` tests in `tests/test_llm_providers.py` require host `libcudart.so.13` and must be verified outside the sandbox if needed.
4. **Lockfiles:** Always generate `.meme.lock` files from `/mnt/ssd/projects/meme` because lock source keys are CWD-relative.
5. **Submodule boundary:** Edit `projects/meme-transpiler-c` and `projects/meme-transpiler` inside their own submodule directories, keeping `lexer.meme`, `expr.meme`, `stmt.meme`, and `checker.meme` byte-identical (`diff -q` exit 0).

## Review Focus

The following 5 concrete failure modes are not itemized in the spec checklist and are explicitly owned and tested below:

1. **C/C++ declaration ordering for `ProcessResult` and `meme_opt_ProcessResult`:** `_meme_run_command` returns `meme_opt_ProcessResult` (C) or `std::optional<ProcessResult>` (C++). Emitting `_meme_run_command` before record structs and `opt_types` structs/typedefs breaks compilation. Owned by **Tasks 3, 4, 7** (verified with programs using `run command` both with and without user-defined records).
2. **Subprocess stdout+stderr >128 KB pipe deadlock & `EINTR` retry:** Sequential draining of stdout before stderr deadlocks once stderr fills the 64 KB Linux pipe buffer. Owned by **Tasks 3, 4, 5, 7** (dedicated >128 KB interleaved stdout+stderr child test across all 6 reference targets and native C/Python).
3. **Node.js `read line or else` stdin over-buffering vs `run interactive`:** Calling `fs.readFileSync(0)` consumes all of stdin up front and starves subsequent `run interactive` children. Owned by **Task 5** (byte-at-a-time `fs.readSync(0, buf, 0, 1, null)` retrying `EAGAIN`, verified by mixing `read line or else` before `run interactive` / multi-line EOF).
4. **Transitive `ProcessResult` lazy emission without `run command`:** Programs that declare `ProcessResult`, `Optional<ProcessResult>`, `List<ProcessResult>`, or construct `ProcessResult(exit_code=0, stdout="", stderr="")` without calling `run command` must still emit the `ProcessResult` record definition. Owned by **Tasks 1, 3, 4, 5, 7, 8** (dedicated `ProcessResult`-without-`run_command` test).
5. **Interactive stdin detection in `runner/executor.py` & `cli.py`:** `program_uses_input` only checks `ReadInputExpr`, so `meme run` on a TTY would not attach interactive stdio for `ReadLineOptExpr` or `RunInteractiveExpr`. Owned by **Task 1** (`_expr_uses_input` updated in `src/memelang/runner/executor.py` + unit test in `tests/test_wave_s1_ir_verifier.py`).

---

### Task 1: IR Schema, Exports, `BUILTIN_RECORDS`, Static Verifier, Base Type Inference & Runner Input Detection

**Files:**
- Modify: `src/memelang/ir/schema.py`
- Modify: `src/memelang/ir/__init__.py`
- Modify: `src/memelang/analyzer/verifier.py`
- Modify: `src/memelang/codegen/base.py`
- Modify: `src/memelang/runner/executor.py`
- Create: `tests/test_wave_s1_ir_verifier.py`

- [ ] **Step 1: Write failing tests for IR schema, `walk.py`, `BUILTIN_RECORDS`, `used_builtin_records`, verifier rules, and `program_uses_input`**

Create `tests/test_wave_s1_ir_verifier.py` covering:
- Construction and Pydantic validation of all 7 nodes (`RunCommandExpr`, `RunInteractiveExpr`, `CurrentDirExpr`, `TryChangeDirExpr`, `ReadLineOptExpr`, `ChangeDirStmt`, `SetEnvVarStmt`).
- `iter_child_exprs` traversal over `argv`, `path`, `var_name`, `value`, and `default_val` (confirming `src/memelang/ir/walk.py` visits all child expressions).
- Static verification accepts:
  - `run command ["echo", "hi"]` -> `Optional<ProcessResult>`, field `.exit_code` (`Int`), `.stdout` (`String`), `.stderr` (`String`).
  - `ProcessResult(exit_code=0, stdout="", stderr="")` and `List<ProcessResult>` / `Optional<ProcessResult>` without `run command`.
  - `run interactive ["true"]` -> `Optional<Int>`.
  - `current directory` -> `String`.
  - `change directory "/tmp"` and `try change directory "/tmp"` (`Bool`).
  - `set environment variable "FOO" to "bar"`.
  - `read line or else nothing` -> `Optional<String>`; `read line or else "dflt"` -> `String`.
- Static verification rejects:
  - `record ProcessResult:` (top-level and via imported module) with `"cannot redefine built-in record ProcessResult"`.
  - `run command [1, 2]` (non-`List<String>`), `run interactive "ls"` (non-`List<String>`), `change directory 42`, `try change directory true`, `set environment variable 1 to "a"`, `set environment variable "a" to 1`, `read line or else 123`.
- `used_builtin_records(ir)` returns `[RecordDefStmt(name="ProcessResult", ...)]` when `RunCommandExpr` is used OR when `"ProcessResult"` appears in `VarDeclStmt`, `FuncDefStmt`, `RecordDefStmt`, `RecordLiteralExpr`, `EmptyListExpr`, `ParseJsonExpr`, or `ReadJsonRecordExpr`, and returns `[]` otherwise.
- `program_uses_input(ir)` returns `True` for `ReadLineOptExpr` and `RunInteractiveExpr` (even nested inside `IfStmt`).

- [ ] **Step 2: Run test to verify failure**

Run:
`/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s1_ir_verifier.py`
Expected: `ImportError` / `FAILED` because the new IR classes and `BUILTIN_RECORDS` do not exist yet.

- [ ] **Step 3: Add `BUILTIN_RECORDS`, `builtin_record_stmt`, and the 7 IR nodes to `src/memelang/ir/schema.py` & `src/memelang/ir/__init__.py`**

In `src/memelang/ir/schema.py`:
- Add `BUILTIN_RECORDS`:
```python
BUILTIN_RECORDS: dict[str, tuple[tuple[str, str], ...]] = {
    "ProcessResult": (
        ("exit_code", "Int"),
        ("stdout", "String"),
        ("stderr", "String"),
    ),
}
```
- Add expression classes:
  - `RunCommandExpr`: `expr_type: Literal["run_command"] = "run_command"`, `argv: IRExpr`
  - `RunInteractiveExpr`: `expr_type: Literal["run_interactive"] = "run_interactive"`, `argv: IRExpr`
  - `CurrentDirExpr`: `expr_type: Literal["current_dir"] = "current_dir"`
  - `TryChangeDirExpr`: `expr_type: Literal["try_change_dir"] = "try_change_dir"`, `path: IRExpr`
  - `ReadLineOptExpr`: `expr_type: Literal["read_line_opt"] = "read_line_opt"`, `prompt: str = ""`, `default_val: IRExpr | None = None`
- Add statement classes:
  - `ChangeDirStmt`: `op: Literal["change_dir"] = "change_dir"`, `path: IRExpr`, `source_line: int | None = None`
  - `SetEnvVarStmt`: `op: Literal["set_env_var"] = "set_env_var"`, `var_name: IRExpr`, `value: IRExpr`, `source_line: int | None = None`
- Register all 5 expressions in `IRExpr`, both statements in `IRStatement`, and call `.model_rebuild()` at the bottom of `schema.py`.
- Add helper `builtin_record_stmt(name: str) -> RecordDefStmt` constructing `RecordDefStmt(name=name, fields=[RecordFieldDef(name=fn, field_type=ft) for fn, ft in BUILTIN_RECORDS[name]])`.
- Export `BUILTIN_RECORDS`, `builtin_record_stmt`, and all 7 classes in `src/memelang/ir/__init__.py` (`import` + `__all__`).

- [ ] **Step 4: Update `src/memelang/analyzer/verifier.py`, `src/memelang/codegen/base.py`, and `src/memelang/runner/executor.py`**

In `src/memelang/analyzer/verifier.py`:
- Import `BUILTIN_RECORDS` and all 7 new IR classes.
- Seed `self.records: dict[str, dict[str, MemeType]]` in `__init__` with `{name: {fn: ft for fn, ft in fields} for name, fields in BUILTIN_RECORDS.items()}`.
- In both module pre-registration (`_load_module` / imported definitions handling) and statement verification (`RecordDefStmt`), reject `stmt.name in BUILTIN_RECORDS` with error `"cannot redefine built-in record {stmt.name}"`.
- Add `_infer_expr_type` branches for `RunCommandExpr` (verify `argv` == `"List<String>"`, return `"Optional<ProcessResult>"`), `RunInteractiveExpr` (verify `argv` == `"List<String>"`, return `"Optional<Int>"`), `CurrentDirExpr` (return `"String"`), `TryChangeDirExpr` (verify `path` == `"String"`, return `"Bool"`), `ReadLineOptExpr` (if `default_val is not None` and not `isinstance(default_val, OptionalNoneExpr)`, verify `default_val` == `"String"` and return `"String"`; else return `"Optional<String>"`).
- Add `_verify_stmt` branches for `ChangeDirStmt` (verify `path` == `"String"`) and `SetEnvVarStmt` (verify `var_name` == `"String"` and `value` == `"String"`).
- Note: also update verifier record equality / JSON / return / assign checks if any helper iterates only AST `RecordDefStmt` rather than `self.records`.

In `src/memelang/codegen/base.py`:
- Import all 5 new `IRExpr` classes, `BUILTIN_RECORDS`, `builtin_record_stmt`, and collection/JSON/walk helpers (`iter_child_exprs`, `iter_stmt_bodies`, `OptionalNoneExpr`).
- Update `infer_type` for `RunCommandExpr`, `RunInteractiveExpr`, `CurrentDirExpr`, `TryChangeDirExpr`, `ReadLineOptExpr`.
- Add `used_builtin_records(ir: ProgramIR) -> list[RecordDefStmt]` that scans all statements + `imported_definitions` (expressions via `iter_child_exprs` including `RunCommandExpr`, `RecordLiteralExpr`, `EmptyListExpr`/`EmptyMapExpr`/`EmptySetExpr`, `ParseJsonExpr`, `ReadJsonRecordExpr`, `ReadJsonRecordsExpr`, plus declared types in `VarDeclStmt`, `FuncDefStmt`, `RecordDefStmt`) for references to any key in `BUILTIN_RECORDS` (including inside `Optional<...>` / `List<...>` / `Map<...>` / `Set<...>`) and returns `builtin_record_stmt(name)` in deterministic `BUILTIN_RECORDS` order.

In `src/memelang/runner/executor.py`:
- Update `_expr_uses_input` to return `True` for `isinstance(expr, (ReadInputExpr, ReadLineOptExpr, RunInteractiveExpr))`.

- [ ] **Step 5: Run tests to verify green**

Run:
`/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s1_ir_verifier.py tests/test_ir_and_canonical.py tests/test_verifier.py`
Expected: All pass.

---

### Task 2: Deterministic Heuristic Parser, Canonical Decompiler, & LLM Prompt / GBNF

**Files:**
- Modify: `src/memelang/llm/heuristic.py`
- Modify: `src/memelang/ir/canonical.py`
- Modify: `src/memelang/llm/base.py`
- Modify: `src/memelang/llm/llama_cpp.py`
- Create: `tests/test_wave_s1_parser_canonical.py`

- [ ] **Step 1: Write failing tests for heuristic parsing, disambiguation precedence, canonical round-trip, and GBNF validity**

Create `tests/test_wave_s1_parser_canonical.py` covering:
- Heuristic parse of all 7 constructs:
  - `run command ["printf", "hi"]` and `run command args`
  - Precedence/boundary: `define res as run command ["echo", a + b] or else ProcessResult(exit_code=1, stdout="", stderr="")` parses `or else ...` OUTSIDE `RunCommandExpr` (`OptionalUnwrapOrDefaultExpr(optional_expr=RunCommandExpr(...), default_val=RecordLiteralExpr(...))`); `if try change directory base + "/sub":` keeps `+` inside `TryChangeDirExpr.path`; `run interactive ["sh", "-c", "true"] or else -1` parses `-1` outside `RunInteractiveExpr`.
  - `current directory`
  - `change directory "/tmp"` and `change directory dir + "/sub"`
  - `try change directory "/tmp"` (expression, inside `if` / `define` / `while`)
  - `set environment variable "FOO" to "bar"` and `set environment var "FOO" to "bar"` (verify it does NOT collide with `set env to "x"` or `set user_map["to"] to "to_val"`!)
  - `read line or else nothing` (`ReadLineOptExpr(default_val=OptionalNoneExpr())`), `read line or else "fallback"`, chained `read line or else environment variable "X" or else "d"`, AND regression check that plain `read line` still produces `ReadInputExpr`!
- Canonical round-trip check `parse(to_canonical_meme(parse(src))) == parse(src)` for every construct above (verifying canonical output uses `"set environment variable ... to ..."`).
- GBNF grammar check: compile/validate `MEMELANG_IR_GRAMMAR` in `src/memelang/llm/llama_cpp.py` contains all 7 discriminators (`run_command`, `run_interactive`, `current_dir`, `try_change_dir`, `read_line_opt`, `change_dir`, `set_env_var`) and `llama_cpp` schema check (or structural regex/parse check if `llama_cpp` GBNF validator is available in test suite).

- [ ] **Step 2: Run test to verify failure**

Run:
`/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s1_parser_canonical.py`
Expected: `FAILED` on unparsed statements/expressions.

- [ ] **Step 3: Implement deterministic parsing in `src/memelang/llm/heuristic.py`**

In `src/memelang/llm/heuristic.py`:
- Import all 7 new IR classes.
- **Statements (`_parse_stmt` / `_try_parse_stmt`):**
  - Check `set environment variable <name> to <value>` (and `set environment var <name> to <value>`) **before** generic `set <target> to <expr>`: scan `" to "` at depth 0 (outside strings and `[]`/`()`/`{}`) matching the `slice_skip` pattern used by `copy`/`move`/`set`.
  - Check `change directory <path>` -> `ChangeDirStmt`.
- **Expressions (`_parse_prefix_expr` / `_parse_primary`):**
  - Match `read line or else <rhs>` **before** plain `read line` (`ReadInputExpr`) and before `read ... from ...`:
    - If `<rhs>` is `"nothing"`, construct `ReadLineOptExpr(prompt="", default_val=OptionalNoneExpr())`.
    - Otherwise parse `<rhs>` as an expression (which naturally handles right-associative `or else` chaining) and construct `ReadLineOptExpr(prompt="", default_val=rhs_expr)`.
  - Match `current directory` -> `CurrentDirExpr()`.
  - Match prefix forms `run command <argv>`, `run interactive <argv>`, and `try change directory <path>` using the same precedence boundary helper (`_parse_prefix_arg` / before `or else`, binary comparison, and logical operators) so binary/arithmetic subexpressions like `base + "/sub"` stay inside the operand while `or else ...` / `and` / `==` remain outside!

- [ ] **Step 4: Implement canonical emission in `src/memelang/ir/canonical.py` and prompt/GBNF in `src/memelang/llm/base.py` & `src/memelang/llm/llama_cpp.py`**

In `src/memelang/ir/canonical.py`:
- Emit:
  - `RunCommandExpr` -> `f"run command {format_expr(expr.argv)}"`
  - `RunInteractiveExpr` -> `f"run interactive {format_expr(expr.argv)}"`
  - `CurrentDirExpr` -> `"current directory"`
  - `TryChangeDirExpr` -> `f"try change directory {format_expr(expr.path)}"`
  - `ReadLineOptExpr`: if `expr.default_val is None or isinstance(expr.default_val, OptionalNoneExpr)` -> `"read line or else nothing"`; else -> `f"read line or else {format_expr(expr.default_val)}"` (respecting `or else` associativity/parenthesization if needed for round-trip)
  - `ChangeDirStmt` -> `f"change directory {format_expr(stmt.path)}"`
  - `SetEnvVarStmt` -> `f"set environment variable {format_expr(stmt.var_name)} to {format_expr(stmt.value)}"`
In `src/memelang/llm/base.py`:
- Document `ProcessResult` built-in record and all 7 new IR shapes & canonical English phrases alongside `current_epoch`, `env_var`, and `create_directory`.
In `src/memelang/llm/llama_cpp.py`:
- Add all 5 expr rules to `ir-expr` and both stmt rules to `ir-stmt` in `MEMELANG_IR_GRAMMAR`.

- [ ] **Step 5: Run tests to verify green**

Run:
`/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s1_parser_canonical.py tests/test_ir_and_canonical.py`
Expected: All pass.

---

### Task 3: Reference Python & C Codegens + Security / Pipe-Deadlock / Lifetime Tests

**Files:**
- Modify: `src/memelang/codegen/python_gen.py`
- Modify: `src/memelang/codegen/c_gen.py`
- Create: `tests/test_wave_s1_codegen_py_c.py`

- [ ] **Step 1: Write failing execution & security tests in `tests/test_wave_s1_codegen_py_c.py`**

Test both `"python"` and `"c"` via `execute_ir` on:
1. **Captured subprocess (`run command`)**:
   - Captures `stdout` (preserving `\r\n` and trailing newlines), `stderr`, and `exit_code` (0 and non-zero e.g. 7).
   - **Shell metacharacter immunity**: `run command ["printf", "%s", "; echo PWNED $(id)"]` prints exact literal `"; echo PWNED $(id)"` without executing shell subcommands.
   - **>128 KB interleaved stdout+stderr pipe stress (Review Focus #2)**: Spawn Python one-liner writing 200 KB alternating stdout and stderr chunks without deadlock; assert exact byte lengths and contents!
   - **Signal exit code**: Spawn child that sends `SIGTERM` to itself (`kill -TERM $$` via `["sh", "-c", "kill -TERM $$"]`); assert `exit_code == 128 + 15` (`143`).
   - **Missing binary / empty argv / empty `argv[0]`**: Each returns `nothing` (`is nothing == true`), never 127 or crash.
2. **Declaration ordering & standalone `ProcessResult` (Review Focus #1 & #4)**:
   - Program using `run command` with NO user records.
   - Program using `run command` WITH user records.
   - Program defining `define r as ProcessResult(exit_code=0, stdout="ok", stderr="")` and `List<ProcessResult>` WITHOUT calling `run command`.
3. **Interactive subprocess (`run interactive`)**:
   - `run interactive ["true"]` -> `optional 0`; `run interactive ["false"]` -> `optional 1`; `run interactive ["/nonexistent/bin"]` -> `nothing`.
   - Passes parent stdin through to child (feed `stdin_text="child_line\n"` into `["cat"]`, verify `"child_line\n"` appears directly on parent stdout!).
4. **Working directory (`current directory`, `change directory`, `try change directory`)**:
   - Create temp subdir `sub`; `current directory` before, `change directory sub` -> `current directory` matches resolved `sub`; `try change directory "/nonexistent/dir_s1"` returns `false`; `change directory "/nonexistent/dir_s1"` exits with code 1 and `"Error changing directory:"`.
   - Symlinked directory traversal works via `try change directory`.
5. **Environment mutation (`set environment variable`) + UAF check**:
   - Read existing `environment variable "MEME_S1_VAR"` into `before`, then `set environment variable "MEME_S1_VAR" to "new_val"`, check `before` wasn't corrupted (C UAF check) and spawned child `["sh", "-c", "printf '%s' \"$MEME_S1_VAR\""]` observes `"new_val"`.
   - Invalid key `"BAD=KEY"` and `""` exit with code 1 and `"Error setting environment variable:"`.
6. **EOF-aware stdin (`read line or else ...`)**:
   - Input `"hello\r\n\nlast_no_nl"`:
     - First `read line or else nothing` -> `optional "hello"`
     - Second `read line or else nothing` -> `optional ""` (blank line, NOT `nothing`!)
     - Third `read line or else nothing` -> `optional "last_no_nl"`
     - Fourth `read line or else nothing` -> `nothing` (EOF)
     - Fifth `read line or else fallback()` -> calls lazy `fallback()` once and returns its string.

- [ ] **Step 2: Run test to verify failure**

Run:
`/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s1_codegen_py_c.py`
Expected: `FAILED` (unimplemented codegen branches).

- [ ] **Step 3: Implement Wave S1 in `src/memelang/codegen/python_gen.py`**

- Import `used_builtin_records` and all 7 new IR classes.
- Track flags on `_PyGen`: `uses_subprocess = False`, `uses_process_helpers = False` (or granular flags matching `python_gen.py` style).
- Prepend `used_builtin_records(ir)` into `[RecordDefStmt ..., *ir.imported_definitions, *ir.statements]` before registering `gen.records` and emitting `record_lines` (setting `gen.uses_dataclass = True` when non-empty).
- Add lazy helpers:
  - `_meme_run_command(argv)`: checks `not argv or not argv[0] or '\x00' in any arg`; runs `_meme_subprocess.run(argv, shell=False, stdin=_meme_subprocess.DEVNULL, capture_output=True)`; handles `OSError`/`ValueError` -> `None`; decodes `stdout`/`stderr` with `.decode("utf-8", "replace")`; normalizes negative `returncode` via `128 + (-rc)`; returns `ProcessResult(exit_code=..., stdout=..., stderr=...)`.
  - `_meme_run_interactive(argv)`: same pre-checks + `_meme_subprocess.run(argv, shell=False)`; returns `int | None` with signal normalization.
  - `_meme_current_dir()`, `_meme_change_dir(path)` (strips whitespace, rejects empty, `_meme_os.chdir`, no `MEME_SOURCE_DIR`, prints `"Error changing directory: ..."` and `sys.exit(1)`), `_meme_try_change_dir(path) -> bool`, `_meme_set_env_var(name, value)` (no trim; rejects empty / `'='` / `'\0'`, prints `"Error setting environment variable: ..."` and `sys.exit(1)`, assigns `_meme_os.environ[name] = value`), `_meme_read_line_opt(prompt="")` (`_meme_sys.stdin.readline()`, `""` -> `None`, strips single trailing `\n` then `\r`, respects `MEME_QUIET_PROMPTS` when prompt is non-empty).
- Emit `gen_expr` and `gen_stmt` cases; ensure `ReadLineOptExpr` with non-`nothing` default uses `_meme_unwrap_or_else(_meme_read_line_opt(...), lambda: <default>)` for lazy fallback evaluation!

- [ ] **Step 4: Implement Wave S1 in `src/memelang/codegen/c_gen.py`**

- Import `used_builtin_records` and all 7 new IR classes.
- Prepend `used_builtin_records(ir)` to `all_stmts` right at the start of `generate_c` so `ProcessResult` enters `records`, `gen.records`, `record_fwd_decls`, `used_types`, `opt_types`, and `list_elem_types` identically to user records.
- Update `_collect_types_from_expr` and `_collect_types_from_stmt`:
  - `RunCommandExpr`: `out.add("ProcessResult"); out.add("Optional<ProcessResult>"); out.add("List<String>"); _collect_types_from_expr(expr.argv, out)`
  - `RunInteractiveExpr`: `out.add("Optional<Int>"); out.add("List<String>"); _collect_types_from_expr(expr.argv, out)`
  - `CurrentDirExpr`: `out.add("String")`
  - `TryChangeDirExpr`: `out.add("Bool"); _collect_types_from_expr(expr.path, out)`
  - `ReadLineOptExpr`: `out.add("Optional<String>"); out.add("String")` + recurse `default_val`
  - `ChangeDirStmt` / `SetEnvVarStmt`: recurse `path` / `var_name`, `value`.
- Add `#include <poll.h>` and `#include <sys/wait.h>` in `headers`.
- Emit C runtime helpers **after** `helper_bodies` / `opt_file_helpers` (Review Focus #1: `ProcessResult`, `meme_opt_ProcessResult`, `meme_opt_Int`, `meme_opt_String` are all defined cleanly by this point!):
  - `_meme_read_all_pipes_and_reap` / `_meme_run_command(meme_list_String argv)`:
    - Reject `argv.len == 0 || !argv.data[0] || argv.data[0][0] == '\0'`.
    - Create `out_pipe[2]`, `err_pipe[2]`, `exec_pipe[2]` (`fcntl(exec_pipe[1], F_SETFD, FD_CLOEXEC)`).
    - `fork()`: child opens `"/dev/null"` (`O_RDONLY`, fallback `close(STDIN_FILENO)` if open fails), `dup2` `out_pipe[1]` -> `STDOUT_FILENO`, `err_pipe[1]` -> `STDERR_FILENO`, closes unused fds, builds NULL-terminated `char**` argv copy (note: avoid calling `malloc` after `fork` in multi-threaded safety style — build `char** c_argv` **before** `fork()` and free in parent!), calls `execvp(c_argv[0], c_argv)`, writes `int err = errno` to `exec_pipe[1]` on failure and `_exit(127)`.
    - Parent closes write ends, uses `struct pollfd fds[2]` with `POLLIN`/`POLLHUP`/`POLLERR` in `while (open_count > 0)` retrying `errno == EINTR`, reads chunks with `read()` (`EINTR` retry) appending into dynamically resized `char*` buffers (`realloc` OOM exits 1) + trailing `'\0'`, reads `exec_pipe[0]` (`EINTR` retry), calls `waitpid(pid, &status, 0)` (`EINTR` retry), if exec failed frees buffers and returns `(meme_opt_ProcessResult){0}`, else normalizes `WIFEXITED` / `128 + WTERMSIG` and returns `(meme_opt_ProcessResult){ .present = true, .value = (ProcessResult){ .exit_code = ..., .stdout = out_buf, .stderr = err_buf } }`.
  - `_meme_run_interactive(meme_list_String argv)`: builds `c_argv` before `fork()`, uses `exec_pipe` (`FD_CLOEXEC`), inherits stdio verbatim, `waitpid`, signal normalization -> `meme_opt_Int`.
  - `_meme_current_dir(void)`: dynamically doubling `getcwd` buffer loop, exit 1 on error.
  - `_meme_change_dir(const char* path)` & `_meme_try_change_dir(const char* path)`: trims whitespace with `_meme_str_trim`, rejects empty, calls `chdir(trimmed)` (no `MEME_SOURCE_DIR`).
  - `_meme_set_env_var(const char* name, const char* val)`: no trim; rejects `!name || name[0] == '\0' || strchr(name, '=') != NULL`, calls `setenv(name, val ? val : "", 1)`, exits 1 on failure.
  - `_meme_read_line_opt(const char* prompt)`: prints prompt unless `MEME_QUIET_PROMPTS`, reads dynamic line (`getline(&line, &cap, stdin)` or `fgetc` dynamic loop handling `EINTR` + checked OOM); returns `(meme_opt_String){0}` on immediate EOF (`n == 0`), else strips single `\n` then `\r` and returns `{ .present = true, .value = buf }`.
- Emit `gen_expr` / `gen_stmt`; use unique `tmp_o = f"_meme_o_{self._next_tmp()}"` for `ReadLineOptExpr` with non-`nothing` default!

- [ ] **Step 5: Run tests to verify green**

Run:
`/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s1_codegen_py_c.py tests/test_security_audit_fixes.py`
Expected: All pass.

---

### Task 4: Reference C++20 (`g++ -std=c++20`) & Rust (`rustc --edition=2021`) Codegens

**Files:**
- Modify: `src/memelang/codegen/cpp_gen.py`
- Modify: `src/memelang/codegen/rust_gen.py`
- Create: `tests/test_wave_s1_codegen_cpp_rs.py`

- [ ] **Step 1: Write failing parity tests for `"cpp"` and `"rust"` in `tests/test_wave_s1_codegen_cpp_rs.py`**

Reuse or parameterize the comprehensive Wave S1 runtime matrix (captured stdout/stderr/exit code, shell metacharacters, >128 KB interleaved pipe stress, `SIGTERM` signal normalization `143`, missing binary/empty `argv` `nothing`, `run interactive` + stdin passthrough, `current directory`/`change directory`/`try change directory`, `set environment variable` + `=`/empty error + child inheritance, `read line or else` blank-line vs EOF vs no-newline vs lazy fallback, standalone `ProcessResult` record usage) across `["cpp", "rust"]`.

- [ ] **Step 2: Run test to verify failure**

Run:
`/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s1_codegen_cpp_rs.py`
Expected: `FAILED`.

- [ ] **Step 3: Implement Wave S1 in `src/memelang/codegen/cpp_gen.py`**

- Import `used_builtin_records` and all 7 new IR classes.
- Prepend `used_builtin_records(ir)` into `all_stmts` in `generate_cpp` so `ProcessResult` is emitted cleanly into `record_fwd_decls` and `record_blocks`.
- Add conditional headers (`<poll.h>`, `<sys/wait.h>`, `<fcntl.h>`, `<unistd.h>`, `<cerrno>`, `<cstdlib>` — or emit unconditionally if compatible with existing `cpp_gen.py` header block).
- Emit Wave S1 helper block (`process_helpers`) **after** `record_blocks` in `out` (Review Focus #1: `ProcessResult` struct and `std::optional<ProcessResult>` require `ProcessResult` to be a complete type):
  - `_meme_run_command(const _MemeCow<std::vector<std::string>>& argv) -> std::optional<ProcessResult>`: POSIX `fork` + `execvp` + `poll` + `FD_CLOEXEC` pipe matching `c_gen.py` identically (pre-build `std::vector<char*>` `c_argv` before `fork()`, `/dev/null` child stdin, `EINTR`-safe loops, signal normalization `128 + WTERMSIG`).
  - `_meme_run_interactive(...) -> std::optional<int64_t>`
  - `_meme_current_dir()`, `_meme_change_dir(const std::string&)`, `_meme_try_change_dir(const std::string&)`, `_meme_set_env_var(const std::string&, const std::string&)`, `_meme_read_line_opt(const std::string&) -> std::optional<std::string>` (reads stdin using `std::getline` on `std::cin` after printing optional prompt — verify behavior when last line lacks `\n` and when line ends with `\r\n`, and check `std::cin.eof() && line.empty() && !got_nl` carefully! Using `std::cin.get(ch)` or `POSIX` `getline` on `stdin` guarantees exact `\r\n` and `run interactive` fd-0 parity with C without C++ iostream buffering pitfalls!).
- Add `gen_expr` and `gen_stmt` cases; ensure lazy evaluation for `ReadLineOptExpr` with default using `.value_or` ONLY for pure fallback or a `[&]() { auto _o = _meme_read_line_opt(...); return _o ? *_o : (<default>); }()` IIFE so `<default>` evaluates lazily!

- [ ] **Step 4: Implement Wave S1 in `src/memelang/codegen/rust_gen.py`**

- Import `used_builtin_records` and all 7 new IR classes.
- Prepend `used_builtin_records(ir)` into `all_stmts` in `generate_rust`.
- Implement helpers (lazily or gated when used):
  - `_meme_run_command(argv: &[String]) -> Option<ProcessResult>`: check `argv.is_empty() || argv[0].is_empty() || argv.iter().any(|s| s.as_bytes().contains(&0))` -> `None`; run `std::process::Command::new(&argv[0]).args(&argv[1..]).stdin(std::process::Stdio::null()).output()`; `Err(_)` -> `None`; extract exit code (`#[cfg(unix)] use std::os::unix::process::ExitStatusExt; status.code().map(|c| c as i64).unwrap_or_else(|| status.signal().map(|s| 128 + s as i64).unwrap_or(1))`); decode `stdout`/`stderr` with `String::from_utf8_lossy(&out.stdout).into_owned()`.
  - `_meme_run_interactive(argv: &[String]) -> Option<i64>`: `.stdin(Stdio::inherit()).stdout(Stdio::inherit()).stderr(Stdio::inherit()).status()`.
  - `_meme_current_dir() -> String`: `std::env::current_dir()`, exit 1 with `"Error getting current directory"` on error.
  - `_meme_change_dir(path: &str)` / `_meme_try_change_dir(path: &str) -> bool`: `.trim()`, reject empty, `std::env::set_current_dir`.
  - `_meme_set_env_var(name: &str, val: &str)`: reject `name.is_empty() || name.contains('=') || name.as_bytes().contains(&0) || val.as_bytes().contains(&0)` -> `eprintln!` / `println!("Error setting environment variable: {}", name); std::process::exit(1);` (note: match exact stream `stderr` vs `stdout` of `c_gen.py` / `python_gen.py` error messages — inspect `_meme_create_directory` in all 6 generators so error stream matches existing conventions!); call `std::env::set_var(name, val)`.
  - `_meme_read_line_opt(prompt: &str) -> Option<String>`: flush prompt unless `MEME_QUIET_PROMPTS`, read single line via `std::io::BufRead::read_line` on `std::io::stdin().lock()` (`0` bytes -> `None`, else pop single `'\n'` then `'\r'`).
- Add `gen_expr` and `gen_stmt` cases; ensure lazy evaluation for `ReadLineOptExpr` with default using `.unwrap_or_else(|| ...)`.

- [ ] **Step 5: Run tests to verify green**

Run:
`/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s1_codegen_cpp_rs.py`
Expected: All pass.

---

### Task 5: Reference Go & TypeScript Codegens + Full 6-Target Cross-Target Parity Suite

**Files:**
- Modify: `src/memelang/codegen/go_gen.py`
- Modify: `src/memelang/codegen/ts_gen.py`
- Create: `tests/test_wave_s1_parity.py`

- [ ] **Step 1: Write failing 6-target byte-parity test suite in `tests/test_wave_s1_parity.py`**

Parameterize and cross-compare all 6 targets `["python", "c", "cpp", "rust", "go", "ts"]` (asserting exact byte-for-byte identical `stdout`, `stderr`, and `returncode` across all 6):
1. Combined Wave S1 showcase: `run command` (stdout, stderr, exit code 0 & non-zero, shell metacharacters, `SIGTERM` signal `143`, missing binary `nothing`, empty argv `nothing`), `run interactive` (`["true"]`, `["false"]`, missing binary), `current directory`, `try change directory` (valid & invalid + symlinked dir), `change directory`, `set environment variable` + child verification.
2. **>128 KB interleaved stdout+stderr pipe stress** (Review Focus #2) across all 6 targets.
3. **Interleaved `read line or else` + `run interactive` stdin test** (Review Focus #3): program reads line 1 with `read line or else nothing`, runs `run interactive ["cat"]` which reads line 2 directly from stdin, then reads line 3 (blank) -> `optional ""`, then EOF -> `nothing`, then lazy `read line or else fallback()`.
4. **Standalone `ProcessResult` without `run command`** (Review Focus #4).
5. Failure exit-code (`1`) parity on invalid `change directory` and invalid `set environment variable` (`"BAD=KEY"`, `""`).

- [ ] **Step 2: Run test to verify failure**

Run:
`/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s1_parity.py`
Expected: `FAILED` on `"go"` and `"ts"`.

- [ ] **Step 3: Implement Wave S1 in `src/memelang/codegen/go_gen.py`**

- Import `used_builtin_records` and all 7 new IR classes.
- Prepend `used_builtin_records(ir)` into `all_stmts` in `generate_go`.
- Track conditional Go imports cleanly (`gen.uses_exec`, `gen.uses_syscall`, `gen.uses_bytes`, `gen.uses_io`, `gen.uses_strings`, `gen.uses_os`, `gen.uses_fmt`) so unused-import compile errors never happen when Wave S1 features are not used!
- Implement:
  - `_memeRunCommand(argv []string) *ProcessResult`: empty / empty `argv[0]` / `\x00` -> `nil`; `exec.Command(argv[0], argv[1:]...)`; `var outBuf, errBuf bytes.Buffer`; `cmd.Stdout = &outBuf; cmd.Stderr = &errBuf`; inspect `err`: if `*exec.ExitError` -> extract `syscall.WaitStatus` (`Signaled()` -> `128 + int64(ws.Signal())`, else `int64(ee.ExitCode())`), else spawn error -> `nil`; return `&ProcessResult{Exit_code: code, Stdout: outBuf.String(), Stderr: errBuf.String()}`. (Check exact Go record struct field capitalization `_go_ident(f.name)` in `go_gen.py:1404`!).
  - `_memeRunInteractive(argv []string) *int64`: `cmd.Stdin = os.Stdin; cmd.Stdout = os.Stdout; cmd.Stderr = os.Stderr`, same signal/spawn handling.
  - `_memeCurrentDir()`, `_memeChangeDir(path string)`, `_memeTryChangeDir(path string) bool`, `_memeSetEnvVar(name, val string)`.
  - `_memeReadLineOpt(prompt string) *string`: read 1 byte at a time from `os.Stdin` (`var b [1]byte; n, err := os.Stdin.Read(b[:])`) until `'\n'` or EOF so Go `bufio.Reader` never steals bytes ahead of `run interactive`; EOF with 0 bytes -> `nil`; strip single trailing `\n` then `\r`.
- Emit `gen_expr` and `gen_stmt` (lazy IIFE `func() string { ... }()` for `ReadLineOptExpr` with default).

- [ ] **Step 4: Implement Wave S1 in `src/memelang/codegen/ts_gen.py`**

- Import `used_builtin_records` and all 7 new IR classes.
- Prepend `used_builtin_records(ir)` into `all_stmts` in `generate_ts`.
- Extend the ambient `declare const process: { ... }` block in `ts_gen.py` with `cwd(): string; chdir(directory: string): void;`!
- Add `const _cp = require("node:child_process");` and `const _os = require("node:os");` (either lazily or in the preamble matching `_fs`/`_path`/`_crypto`).
- Implement:
  - `_meme_run_command(argv: string[]): ProcessResult | null`: reject empty / `argv[0] === ""` / `\0`; `_cp.spawnSync(argv[0], argv.slice(1), { shell: false, stdio: ["ignore", "pipe", "pipe"], encoding: "utf8", maxBuffer: 64 * 1024 * 1024 })`; if `res.error` -> `null`; exit code `res.status !== null ? res.status : (res.signal ? 128 + (_os.constants.signals[res.signal] ?? 15) : 1)`; return `{ exit_code: code, stdout: res.stdout ?? "", stderr: res.stderr ?? "" }`.
  - `_meme_run_interactive(argv: string[]): number | null`: same with `stdio: "inherit"`.
  - `_meme_current_dir()`, `_meme_change_dir(p: string)`, `_meme_try_change_dir(p: string): boolean`, `_meme_set_env_var(name: string, val: string)`.
  - `_meme_read_line_opt(prompt: string): string | null`: print prompt unless `MEME_QUIET_PROMPTS`, read fd `0` one byte at a time with `_fs.readSync(0, byteBuf, 0, 1, null)` catching `EAGAIN` (Review Focus #3), returning `null` if 0 bytes read before EOF, otherwise accumulating bytes (`Buffer.concat` -> UTF-8 string) and stripping single trailing `\n` then `\r`.
- Emit `gen_expr` and `gen_stmt` (`(() => { const _o = _meme_read_line_opt(...); return _o !== null ? _o : (<default>); })()` for lazy fallback).

- [ ] **Step 5: Run full 6-target parity test suite**

Run:
`/mnt/ssd/projects/meme/.venv/bin/pytest -q tests/test_wave_s1_parity.py`
Expected: All pass across all 6 targets with 0 diffs.

---

### Task 6: Locked Canonical Example, Corpus Gate, & Batch C1–C3 + Wave S1 Docs Truth-Up

**Files:**
- Create: `examples/advanced/542_subprocess_and_process_control.meme`
- Create: `examples/advanced/542_subprocess_and_process_control.meme.lock`
- Modify: `docs/WRITING_GUIDE.md`
- Modify: `docs/COOKBOOK.md`

- [ ] **Step 1: Inspect `scripts/run_corpus.py` and existing examples (`540`/`541`) to match corpus execution conventions**

Read `scripts/run_corpus.py` around example invocation and stdin/temp-dir handling so `542_subprocess_and_process_control.meme` runs deterministically without relying on host-specific absolute cwd paths (e.g., compare `current directory` before and after `change directory "/tmp"` or a newly created subdirectory, restore cwd, assert `try change directory` returns `false` on a missing path, exercise `set environment variable` + child verification via `run command ["/bin/sh", "-c", "printf '%s' \"$MEME_S1_DEMO\""]`, exercise `run command` metacharacters/stderr/exit_code/missing binary `nothing`, `run interactive ["true"]` / `["false"]` / missing binary, and `read line or else "eof-default"` / `read line or else nothing` with closed stdin returning `nothing` / `"eof-default"` deterministically in `run_corpus.py`!).

- [ ] **Step 2: Author `examples/advanced/542_subprocess_and_process_control.meme` (ASCII-only) and generate its `.meme.lock` from repo root**

Run from `/mnt/ssd/projects/meme`:
`/mnt/ssd/projects/meme/.venv/bin/meme compile examples/advanced/542_subprocess_and_process_control.meme --provider heuristic --target python -o /tmp/s1_542.py --lockfile examples/advanced/542_subprocess_and_process_control.meme.lock`
Remove `/tmp/s1_542.py` immediately after generating the lock.

- [ ] **Step 3: Run full corpus gate across all 6 targets**

Run:
`/mnt/ssd/projects/meme/.venv/bin/python scripts/run_corpus.py --all-targets`
Expected: 100% pass across all corpus examples × 6 targets (and zero changes on any pre-existing example).

- [ ] **Step 4: Perform Batch C1–C3 & Wave S1 Docs Truth-Up in `docs/WRITING_GUIDE.md` and `docs/COOKBOOK.md`**

Audit every occurrence of `"Python toolchain"` / `"Python toolchain only"` in `docs/WRITING_GUIDE.md` and `docs/COOKBOOK.md` against what `projects/meme-transpiler-c` actually implements:
- Update Batch C1–C3 features to **native**:
  - `Map<K, V>` (`map_literal`, `empty Map<K, V>`, key lookup, insertion, sorted iteration)
  - `empty Set<T>` / `empty set of <T>`, `remove from set`
  - `match` / `when` / `otherwise`
  - `sort`, `filter`
  - `read json file ... as List<Record>` / single `Record`, `write List<Record> as json`
  - `append ... to file`, `copy file`, `move file`, `rename file`, `create directory`, `list files in`, `read lines from file`
  - `current epoch seconds`, `environment variable`
  - `fail with`, string/char builtins (`split`, `join`, `replace`, `slice`, `index of`, `char at`, `trim`, `upper`, `lower`, `starts with`, `ends with`, `contains`, `is digit`/`is letter`/`is upper`/`is lower`, `sha256`)
- Keep accurate `"Python toolchain only"` notes strictly for constructs not supported by `meme-transpiler-c` (such as set literals `{5, 1}`, `this runs in the shell` interactive header, 1-based `list item 1`, etc. — verify against `projects/meme-transpiler-c/expr.meme` & `stmt.meme`).
- Document `ProcessResult` built-in record and all 7 Wave S1 constructs in `docs/WRITING_GUIDE.md` (with quick-reference table entries) and `docs/COOKBOOK.md` (practical recipe: safe argv-list `run command ["pdftotext", pdf_path, "-"]` / `exiftool`, handling `nothing`, plus interactive shell loop with `read line or else nothing`, `try change directory`, `set environment variable`, and `run interactive`).

- [ ] **Step 5: Re-run corpus gate + doc code snippet sanity check**

Run:
`/mnt/ssd/projects/meme/.venv/bin/python scripts/run_corpus.py --all-targets`
Expected: 100% pass.

---

### Task 7: Self-Hosted Shared Frontend & C Backend (`projects/meme-transpiler-c`) + C Oracle + 2 GB Reflexive Proof

**Files (inside `projects/meme-transpiler-c/`):**
- Modify: `expr.meme`
- Modify: `stmt.meme`
- Modify: `checker.meme`
- Modify: `cgen_prelude.meme`
- Modify: `cgen.meme`
- Modify: `tests/run_oracle_tests.sh`
- Create: `tests/fixtures/wave_s1_*.meme`
- Rebuild: `transpiler_c_bin`

- [ ] **Step 1: Add failing Wave S1 fixtures to `projects/meme-transpiler-c/tests/fixtures/` & `tests/run_oracle_tests.sh`**

Add positive fixtures (comparing reference `c_gen.py` output vs native `./transpiler_c_bin` C11 output) and negative checker fixtures:
- `wave_s1_process.meme`: `run command` (stdout, stderr, exit code 0/non-zero, shell metacharacters, `>128 KB` pipe stress, signal exit code `143`, missing binary/empty argv `nothing`), `run interactive`, `ProcessResult` field access.
- `wave_s1_cwd_env_stdin.meme`: `current directory`, `try change directory`, `change directory`, `set environment variable` + child check + `environment variable` before/after, `read line or else` blank-line vs EOF vs lazy default.
- `wave_s1_record_only.meme`: uses `ProcessResult` and `List<ProcessResult>` without `run command` (Review Focus #4).
- Negative static-check cases in `run_oracle_tests.sh`: `record ProcessResult:` redefinition rejected, bad `argv` type rejected, bad `set environment variable` key type rejected.

Run `cd /mnt/ssd/projects/meme/projects/meme-transpiler-c && ./tests/run_oracle_tests.sh` and confirm the new fixtures fail as expected before implementation.

- [ ] **Step 2: Implement Wave S1 parsing & static checking in `expr.meme`, `stmt.meme`, and `checker.meme`**

In `projects/meme-transpiler-c/expr.meme`:
- Parse `current directory` -> `builtin` `"current_dir"`.
- Parse `run command <argv>` -> `builtin` `"run_command"` via `parse_fs_env_prefix_expr` (stops before `or else`, comparisons, logical ops).
- Parse `run interactive <argv>` -> `builtin` `"run_interactive"` via `parse_fs_env_prefix_expr`.
- Parse `try change directory <path>` -> `builtin` `"try_change_dir"` via `parse_fs_env_prefix_expr`.
- Parse `read line or else ...` **ahead** of generic `read line` / `read ... from file` -> `builtin` `"read_line_opt"` paired with `or_else` node (`nothing` or `<default>` expr), preserving plain `read line` untouched!

In `projects/meme-transpiler-c/stmt.meme`:
- Parse `set environment variable <name> to <value>` (and `set environment var <name> to <value>`) **before** generic `set <target> to <expr>` using depth-0 `"to"` scanning (tracking `slice_skip` identically to `set`/`copy`).
- Parse `change directory <path>` -> `change_dir` statement.

In `projects/meme-transpiler-c/checker.meme`:
- Seed `BUILTIN_RECORDS` (`ProcessResult`: `exit_code: Int`, `stdout: String`, `stderr: String`) alongside user records during symbol collection.
- Reject `record ProcessResult:` (local or imported) with `"cannot redefine built-in record ProcessResult"`.
- Type-check all 7 Wave S1 nodes matching `verifier.py` 1:1.

- [ ] **Step 3: Implement Wave S1 C codegen in `cgen_prelude.meme` and `cgen.meme` & rebuild `transpiler_c_bin`**

In `cgen_prelude.meme`:
- Add `#include <poll.h>` and `#include <sys/wait.h>`.
- Add `_meme_current_dir`, `_meme_change_dir`, `_meme_try_change_dir`, `_meme_set_env_var`, `_meme_read_line_opt` (or emit `read_line_opt` after `meme_opt_String` in `cgen.meme`).

In `cgen.meme`:
- Detect any usage of `ProcessResult` or `run_command` across AST types/statements/modules and lazily prepend `ProcessResult` into the emitted `RecordDef` list (so `struct ProcessResult`, equality/fmt, `meme_opt_ProcessResult`, `meme_list_ProcessResult` all go through the standard record pipeline!).
- Register `"Optional<ProcessResult>"`, `"ProcessResult"`, `"Optional<Int>"`, `"Optional<String>"`, `"List<String>"` in type collection whenever Wave S1 nodes appear.
- Emit `_meme_run_command` and `_meme_run_interactive` **after** `meme_opt_ProcessResult` / `meme_opt_Int` definitions (Review Focus #1), implementing the full 3-pipe `fork`+`execvp`+`poll`+`FD_CLOEXEC`+`EINTR`+signal-normalization contract matching `c_gen.py` identically.
- Rebuild `transpiler_c_bin`:
```bash
cd /mnt/ssd/projects/meme/projects/meme-transpiler-c
/mnt/ssd/projects/meme/.venv/bin/meme compile main.meme --provider heuristic --target c -o /tmp/s1_bootstrap.c --lockfile /tmp/s1_bootstrap.lock
gcc -std=c11 -O2 /tmp/s1_bootstrap.c -o transpiler_c_bin -lm
rm -f /tmp/s1_bootstrap.c /tmp/s1_bootstrap.lock
```

- [ ] **Step 4: Run C oracle tests, `meme test`, and 2 GB-capped Stage 1 -> Stage 2 reflexive proof**

Run in `/mnt/ssd/projects/meme/projects/meme-transpiler-c`:
1. `./tests/run_oracle_tests.sh` -> Expected: 100% pass, 0 failures.
2. `/mnt/ssd/projects/meme/.venv/bin/meme test --target python` -> Expected: all pass, 0 failures.
3. 2 GB-capped reflexive self-compilation proof (`RLIMIT_AS = 2 * 1024**3`):
   - Stage 1: `./transpiler_c_bin transpile main.meme > /tmp/stage1.c` under `RLIMIT_AS = 2 GiB`, compile `gcc -std=c11 -O2 /tmp/stage1.c -o /tmp/stage1_bin -lm`.
   - Stage 2: `/tmp/stage1_bin transpile main.meme > /tmp/stage2.c` under `RLIMIT_AS = 2 GiB`.
   - Assert `diff -u /tmp/stage1.c /tmp/stage2.c` is empty (0 bytes) and `sha256sum` matches identically.
   - Clean `/tmp/stage1.c /tmp/stage2.c /tmp/stage1_bin`.

---

### Task 8: Self-Hosted Python Backend Sync (`projects/meme-transpiler`), Final Verification, & Roadmap Check-Off

**Files:**
- Modify: `projects/meme-transpiler/expr.meme` (synced byte-identically from `meme-transpiler-c`)
- Modify: `projects/meme-transpiler/stmt.meme` (synced byte-identically from `meme-transpiler-c`)
- Modify: `projects/meme-transpiler/checker.meme` (synced byte-identically from `meme-transpiler-c`)
- Modify: `projects/meme-transpiler/transpile.meme`
- Create: `projects/meme-transpiler/tests/meme/06_wave_s1_test.meme`
- Rebuild: `transpiler_bin`
- Modify: `docs/roadmap.md`

- [ ] **Step 1: Sync frontend files byte-identically and verify `diff -q`**

Copy `expr.meme`, `stmt.meme`, `checker.meme` from `projects/meme-transpiler-c/` to `projects/meme-transpiler/` and verify all 4 shared frontend files match byte-for-byte:
`diff -q projects/meme-transpiler-c/lexer.meme projects/meme-transpiler/lexer.meme && diff -q projects/meme-transpiler-c/expr.meme projects/meme-transpiler/expr.meme && diff -q projects/meme-transpiler-c/stmt.meme projects/meme-transpiler/stmt.meme && diff -q projects/meme-transpiler-c/checker.meme projects/meme-transpiler/checker.meme`
Expected: Exit code `0`, empty output.

- [ ] **Step 2: Update `projects/meme-transpiler/transpile.meme` & rebuild `transpiler_bin`**

Update `transpile.meme`:
- Lazily inject `ProcessResult` into emitted dataclasses (and JSON serializer/deserializer support when JSON-serialized) whenever `ProcessResult` or `run_command` is used.
- Emit `import subprocess as _meme_subprocess` lazily and add `_meme_run_command`, `_meme_run_interactive`, `_meme_current_dir`, `_meme_change_dir`, `_meme_try_change_dir`, `_meme_set_env_var`, `_meme_read_line_opt` matching `python_gen.py` 1:1.
- Add expression and statement codegen cases for all 7 Wave S1 constructs (using `_meme_unwrap_or_else(_meme_read_line_opt(""), lambda: <default>)` for lazy fallback).
- Rebuild `transpiler_bin` in `/mnt/ssd/projects/meme/projects/meme-transpiler` (using the C target build used to produce `transpiler_bin`: `/mnt/ssd/projects/meme/.venv/bin/meme compile main.meme --provider heuristic --target c -o /tmp/s1_py_bootstrap.c --lockfile /tmp/s1_py_bootstrap.lock && gcc -std=c11 -O2 /tmp/s1_py_bootstrap.c -o transpiler_bin -lm && rm -f /tmp/s1_py_bootstrap.c /tmp/s1_py_bootstrap.lock`).

- [ ] **Step 3: Add `06_wave_s1_test.meme`, run `meme test`, and run Python Wave S1 oracle parity**

- Write `projects/meme-transpiler/tests/meme/06_wave_s1_test.meme` testing all 7 Wave S1 constructs + `ProcessResult` standalone usage.
- Run `cd /mnt/ssd/projects/meme/projects/meme-transpiler && /mnt/ssd/projects/meme/.venv/bin/meme test --target python` -> Expected: 6/6 pass, 0 failures.
- Run Python Wave S1 oracle parity comparing `meme compile --provider heuristic --target python` vs self-hosted `transpile` on all `wave_s1_*.meme` positive fixtures and negative static-check cases -> Expected: 100% pass.

- [ ] **Step 4: Update `docs/roadmap.md` & run complete umbrella + gate verification**

- Check off Wave S1 in `docs/roadmap.md` with observed test/oracle/corpus counts.
- Run from `/mnt/ssd/projects/meme`:
  1. `/mnt/ssd/projects/meme/.venv/bin/pytest -q` (and `tests/test_llm_providers.py` outside sandbox for the 3 CUDA tests if needed) -> 100% pass.
  2. `/mnt/ssd/projects/meme/.venv/bin/python scripts/run_corpus.py --all-targets` -> 100% pass across all canonical examples × 6 targets.
- Check hygiene: verify `/tmp` scratch files cleaned, `diff -q` holds on all 4 shared `.meme` files, and `git status --short` across umbrella and both submodules shows zero unintended files and **zero commits**.
