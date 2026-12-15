# Track 2 / v0.7: Memeshell (`memesh`) Design Spec

Date: 2026-12-13
Status: Implemented (v0.7.0-beta)

---

## 1. Intent, Context, and User-Locked Decisions

### 1.1 Intent

**Memeshell (`memesh`)** is Track 2 (`v0.7`) on Horizon 2 of the Memelang roadmap ([docs/roadmap.md](../../roadmap.md)): a single-binary, zero-Python, zero-`cc`-at-runtime **hybrid plain-English interactive shell and Memelang script runner**, written in Memelang itself and built statically with `memelang-compiler`.

Success for `v0.7`:
1. Users can open `memesh` interactively and mix everyday shell commands (`ls -la | grep .meme`, `cd`, `export`, redirects, `&&`/`||`, command history) seamlessly with persistent typed Memelang statements, functions, records, loops, and JSON/file workflows.
2. Users can execute canonical `.meme` scripts natively in the caller's working directory via `memesh <script.meme> [args...]` or `#!/usr/bin/env memesh` shebangs with full static verification (`checker.meme`) before execution and byte-identical semantics to compiled `memelang-compiler` binaries.
3. Users can run single hybrid commands via `memesh -c "<line>"` and hybrid line-by-line scripts via `memesh <script.msh> [args...]` or `memesh --hybrid <file> [args...]`.

### 1.2 Architecture Decision & Constraints

- **Chosen approach — Native Memelang AST Interpreter + Safe `/bin/sh` POSIX Bridge:**
  `memesh` vendors the hardened native frontend (`ast`, `keywords`, `lexer`, `expr`, `stmt`, `checker`) and executes Memelang statements/expressions in-process via a tree-walk evaluator, while delegating non-builtin POSIX shell lines cleanly to `/bin/sh -c` via Wave S1 `run interactive` + `/usr/bin/env`.
- **Zero new language primitives for `v0.7`:** Runs strictly on `v0.6.0-beta` primitives (`run command`, `run interactive`, `current directory`, `try change directory`, `set environment variable`, `read line or else`, file/JSON/collection builtins).
- **Cooked TTY for `v0.7`:** Interactive input reads line-by-line using Wave S1 `read line or else nothing`, persisting history to `~/.memesh_history`. Raw TTY key handling, arrow-key line editing, and tab completion wait for **Wave S2 / `v0.8`** (`meme-tui`).
- **Deferred OS `unsetenv`:** `unset NAME` clears Memelang session variables deterministically; true process-level `unsetenv` for inherited OS environment variables is deferred because Wave S1 provides `set environment variable` only.
- **Repository & Milestone Rules (`AGENTS.md`):**
  - `projects/memesh` is its own standalone git repository linked as an umbrella submodule.
  - All Memelang source uses ASCII-only identifiers, keywords, and syntax supported by `--provider heuristic` and `memelang-compiler`.
  - Release of `v0.7.0-beta` is gated on passing Code Review → Streamline Review → Security Review before tagging.

---

## 2. Repo Layout, Module Boundaries & CLI Interface

### 2.1 Submodule Layout (`projects/memesh/`)

Code is split into small single-purpose modules grouped across three layers:

1. **Vendored compiler frontend** (synced byte-for-byte from `projects/meme-transpiler-c`):
   - `ast.meme` — `Node` AST model, constructors (`make_leaf`, `make_node`, `make_wrapper`, `make_block`, `make_opaque`), `count_opaque_nodes`.
   - `keywords.meme` — reserved keyword and multi-word starter tables.
   - `lexer.meme` — O(N) line-by-line tokenizer (`tokenize`).
   - `expr.meme` — precedence-climbing expression parser.
   - `stmt.meme` — indentation/statement parser (`parse_source`, `parse_file`, `parse_statements`).
   - `checker.meme` — static verifier (`check_stmt`, `check_file_ast`, `VarSymbol`, `RecordDef`, `FnDef`, `TypeError`).
2. **In-process Memelang runtime** (independent of interactive shell routing):
   - `value.meme` — `Value` dynamic runtime representation, `format_value` (compiled-Memelang parity), `values_equal`, `compare_values`, deep cloning for value semantics.
   - `json_rt.meme` — runtime JSON parser/serializer operating on `Value` + `RecordDef` schemas (powers `read`/`write json file/record/records`).
   - `eval_expr.meme` — expression evaluator for arithmetic, logic, strings, collections, optionals, records, indexing, slicing, builtins, and function calls.
   - `eval_stmt.meme` — `Session` state, lexical `ScopeFrame` stack, statement evaluator, control-flow signals, `use` module loader, and incremental/whole-file verification hooks.
3. **Hybrid shell layer** (depends on runtime + frontend):
   - `router.meme` — deterministic line classifier (`builtin` / `memelang` / `expr_eval` / `posix` / `history_ref` / `empty`) and multi-line `:` block accumulator.
   - `posix.meme` — in-process builtins (`cd`, `pwd`, `export`, `unset`, `history`, `vars`, `funcs`, `reset`, `help`, `exit`), history persistence, and safe `/usr/bin/env` + `/bin/sh` child invocation.
   - `main.meme` — CLI argument parser (`-c`, `--hybrid`, `--version`, `--help`), REPL loop, `.meme` script runner, `.msh` hybrid runner.
4. **Tests & distribution artifacts**:
   - `tests/meme/` — native Memelang unit test suite.
   - `tests/run_memesh_oracle.sh` — compiled-vs-interpreted parity oracle + interactive/shebang/`-c`/`.msh`/security integration suite.
   - `dist/memesh` — stripped static native binary (`gcc -std=c11 -O2 -static`).

### 2.2 CLI Contract & Invocation Modes

| Invocation | Mode | Behavior |
|---|---|---|
| `memesh` | Interactive REPL | Prints startup banner if desired or enters prompt `<basename(cwd)>$ ` (and `... ` for open `:` blocks). Exits cleanly on `exit [code]`, `quit`, or EOF (`read line or else nothing`). |
| `memesh -c "<line>"` | Single-line hybrid | Executes `<line>` once through the hybrid router without interactive history persistence and exits with the resulting status code (`0` on success, child exit code on POSIX failure, `1` on Memelang/usage error). |
| `memesh <file.meme> [args...]` | Canonical `.meme` script | Strips leading `#!` line if present, parses, statically verifies with `check_file_ast(root, path)`, executes top-level statements in the caller's cwd with `argument count` / `argument 1..N` bound to `[file, args...]`, exits with explicit `exit with code N` or `0`/`1`. |
| `memesh <file.msh> [args...]` | Hybrid `.msh` script | Strips leading `#!` line if present and feeds lines sequentially through the hybrid router + multi-line accumulator with `argument 1..N` bound; stops immediately with exit code `1` on any Memelang syntax/static/runtime error. |
| `memesh --hybrid <file> [args...]` | Forced hybrid script | Same line-by-line hybrid execution regardless of filename extension. |
| `memesh --version` / `--help` | Diagnostics | Prints version (`memesh 0.7.0-beta`) or CLI usage and exits `0`. |

Missing script file, `-c` without argument, or unknown flag prints a clear message to stderr (`fail`/error message) and exits with code `1`.

---

## 3. Hybrid Router, Builtins & Safe POSIX Bridge

### 3.1 Deterministic Line Classification (`router.meme`)

For each non-empty line (outside active multi-line block accumulation), after trimming leading/trailing whitespace:

1. **Blank / Comment:** Empty string or `#...` → no-op (`"empty"`), no history entry.
2. **History Expansion (`!!` / `!<N>`):**
   - `!!` expands to the most recent history entry.
   - `!<digits>` (where no space follows `!` and the suffix is all ASCII digits) expands to 1-based history entry `<N>`.
   - Prints the expanded line before routing it; unknown or empty history target prints an error and sets `last_status = 1`.
3. **Explicit Mode Overrides:**
   - `! <cmd>` (literally `"!"` followed by `" "`, or bare `"!"` trimming to empty) strips `! ` and routes strictly to **POSIX** mode.
   - `: <text>` strips `: ` and routes strictly to **Memelang** mode: tries parsing `<text>` as a statement first (or multi-line header ending with `:`); if not a statement starter, parses `<text>` as a standalone Memelang expression (`expr_eval`), evaluates it, and prints `format_value(result)` (skipping `Void`).
4. **In-Process Shell Builtins** (matched only on exact first whitespace-delimited token):
   - `cd [path|-]` — strips matching outer quotes (`'...'` or `"..."`), resolves target (`$HOME` when omitted, `$OLDPWD` when `-`, `""` rejected). Uses `try change directory`; on success updates `OLDPWD` (previous cwd) and `PWD` via `set environment variable`; on failure prints an error to stderr and sets `last_status = 1` without exiting `memesh`.
   - `pwd` — prints `current directory` (takes no arguments; `pwd` followed by unquoted shell operators `|`, `>`, `<`, `;`, `&` routes to POSIX `/bin/sh`, while non-operator extra arguments are rejected with `last_status = 1`).
   - `export NAME` or `export NAME=VALUE` — validates `NAME` as POSIX identifier `[A-Za-z_][A-Za-z0-9_]*`. If `=VALUE` is given (stripping surrounding matching `'...'` or `"..."`), calls `set environment variable` and syncs matching `Session.frames[0]` variables; if bare `export NAME` and `NAME` exists as a scalar in the Memelang session (`String`, `Int`, `Float`, `Bool`), exports `format_value(val)` to OS env via `set environment variable`; otherwise reports an error and sets `last_status = 1`.
   - `unset NAME` — deletes `NAME` from the Memelang session root scope if present; if `NAME` is present in OS `environment variable`, prints an honest notice that OS-level `unsetenv` is not yet supported in `v0.7` (session var cleared cleanly).
   - `history [N]` — prints numbered (`1`-based) command history (all entries or last `N` entries).
   - `vars` — lists active session variables (`name: type = formatted_value`; rejects trailing arguments with `last_status = 1`).
   - `funcs` — lists session-defined functions (`name(params) -> ret_type`; rejects trailing arguments with `last_status = 1`).
   - `reset` — clears session variables, functions, records, and imported module cache cleanly (rejects trailing arguments with `last_status = 1`).
   - `help` — prints quick usage for hybrid routing, prefixes (`:`, `!`), builtins, and Memelang keywords (rejects trailing arguments with `last_status = 1`).
   - `exit [code]` / `quit` — parses optional integer `code` (default `0`, invalid integer prints error and sets `last_status = 1` in REPL) and terminates `memesh` with that exit code.
5. **Memelang Statement Starters & Session Calls** (no silent fallback to POSIX):
   - **Single-word statement starters:** `define`, `set`, `print`, `if`, `while`, `for`, `match`, `function`, `record`, `use`, `append`, `add`, `subtract`, `multiply`, `divide`, `remove`, `sort`, `filter`, `call`, `write`, `fail`, `return`, `assert`, `exit`. Four starters carry deterministic disambiguation rules so Unix tools remain directly usable:
     - `sort`: `sort <identifier>` or `sort <identifier> ascending|descending` routes to Memelang; any other `sort` line routes to POSIX (`/bin/sh`), unless forced via `: sort ...`.
     - `filter`: `filter <identifier> where <expr>` (with unquoted `where` keyword and lexically valid expression) routes to Memelang; other `filter` commands route to POSIX unless forced via `: filter ...`.
     - `call`: `call <identifier>(...)` with balanced parentheses ending at the last token routes to Memelang; other `call` commands route to POSIX unless forced via `: call ...`.
     - `exit`: bare `exit` or `exit <int>` is handled by the shell builtin; `exit with code <expr>` routes to Memelang.
   - **Multi-word statement starters** (prevents shadowing POSIX commands like `read`, `mkdir`, `cp`, `mv`, `rm`):
     `copy file `, `move file `, `rename file `, `delete file `, `create directory `, `change directory `, `read String|Int|Float|Bool|line|string|lines|json ` (plus `set environment variable` via `set`).
   - **Session-defined function call statement:** `<fn_name>(...)` (with optional whitespace before `(`) when `<fn_name>` is registered in `Session.functions`, lexes cleanly, and closes balanced parentheses at the last token.
   - **No silent fallback:** Once classified as Memelang, syntax/static/runtime errors print `[Memesh Error] ...` and set `last_status = 1`; the line is never retried as `/bin/sh`.
6. **POSIX Shell Passthrough:**
   All remaining lines route to `posix.meme`.

### 3.2 Multi-Line Block Accumulation

When an interactive (or `.msh`) line classified as Memelang ends with `:` (excluding comments/trailing whitespace):
- Enters accumulating mode with secondary prompt `... ` (buffer capped at `262,144` chars; exceeding the cap prints an error, resets accumulation state, and sets `last_status = 1` in REPL or exits `1` in `.msh`).
- Continues reading lines until:
  - In REPL: a blank line (`""` after trim) or EOF submits the accumulated block.
  - In `.msh` script: dedent back to column 0 (non-indented line that is NOT `else:`, `else if ...:`, `when ...:`, or `otherwise:` triggers execution of the preceding block and then processes the new line normally), or EOF submits any open block.
- On submit, the joined multi-line text passes through `parse_source`, incremental type/construct checks, and `eval_stmt` atomically.

### 3.3 Safe POSIX Bridge & History Persistence (`posix.meme`)

- **Variable bridging:** Before invoking `/bin/sh`, `memesh` collects scalar variables from `Session.frames[0]` (`String`, `Int`, `Float`, `Bool`) whose names:
  - match `[A-Za-z_][A-Za-z0-9_]*`,
  - are NOT on the security denylist: `LD_*`, `DYLD_*`, `MEMESH_*`, `MEME_*`, `IFS`, `ENV`, `BASH_ENV`, `CDPATH`, `PATH`, `HOME`, `SHELL`, `USER`, `SHELLOPTS`, `BASHOPTS`, `PS4`, `PROMPT_COMMAND`, `GLOBIGNORE`, `FPATH`, `ZDOTDIR`, `HISTFILE`, `GCONV_PATH`, `LOCPATH`, `NLSPATH`, `GETCONF_DIR`, `GLIBC_TUNABLES`, `HOSTALIASES`, `TMPDIR`, `OPENSSL_CONF`, `SSLKEYLOGFILE`, `PYTHONPATH`, `PYTHONSTARTUP`, `PERL5LIB`, `PERL5OPT`, `RUBYLIB`, `RUBYOPT`, `NODE_OPTIONS`, `JAVA_TOOL_OPTIONS`, `_JAVA_OPTIONS`, `GIT_EXEC_PATH`, `GIT_SSH_COMMAND`, and
  - obey per-variable and aggregate size caps (individual formatted value `<= 16,384` chars, total bridged `NAME=VAL` length `<= 262,144` chars; oversized scalars are skipped cleanly without failing POSIX execution).
  (Note: variables already exported via `export` or `set environment variable` live in `memesh`'s OS environment directly, and `set environment variable` syncs `Session.frames[0]` just like `export NAME=VALUE`.)
- **Subprocess argv construction (zero string-splicing into `/bin/sh`, `--` end-of-options marker):**
  - If bridged session scalars exist, `env_bin` is resolved (`/usr/bin/env` if `file exists`, else `/bin/env`), and `run interactive` is called with:
    `[env_bin, "KEY1=VAL1", "KEY2=VAL2", ..., "/bin/sh", "-c", "--", raw_cmd, "memesh"]`
    (If neither `/usr/bin/env` nor `/bin/env` exists, falls back directly to `["/bin/sh", "-c", "--", raw_cmd, "memesh"]` without extra session-scalar bridging).
  - If no bridged session scalars exist, `run interactive` is called directly with `["/bin/sh", "-c", "--", raw_cmd, "memesh"]` (using `--` to prevent option injection when `raw_cmd` starts with `-`/`+` and `"memesh"` as `$0` for clean `/bin/sh` diagnostics).
- **Return code tracking:** `run interactive` returns `Optional<Int>`. If present, `last_status` is set to that integer exit code; if `nothing` (spawn failure), prints `memesh: failed to spawn /bin/sh` and sets `last_status = 127`.
- **History persistence:**
  - Location: `environment variable "MEMESH_HISTORY_FILE"` if set and non-empty, otherwise `(environment variable "HOME") + "/.memesh_history"`. Relative paths are anchored against the startup `current directory` before any `cd`.
  - On startup: reads lines via `read lines from file ... or else empty List<String>` (safely skips if missing, symlinked, or non-regular), strips a trailing `\r` (CRLF) per line, and filters out lines containing embedded `\r`, `\n`, or C0/C1 control characters (`code < 32` except `\t`, `127`, `128..159`).
  - On interactive turn commit: appends line if non-empty, single-line, and not equal to the previous entry; caps in-memory list to the most recent `1,000` entries and writes atomically (`write file`) on clean exit after verifying `-d`, `-w`, and `-x` on the parent directory (failing closed if `/usr/bin/test` or `/bin/test` is unavailable) and refusing symlink/non-regular targets.

---

## 4. In-Process Memelang Interpreter (`value.meme`, `json_rt.meme`, `eval_expr.meme`, `eval_stmt.meme`)

### 4.1 Dynamic `Value` Model (`value.meme`)

Tagged runtime record supporting all Memelang types:

```memelang
record Value:
    kind: String
    type_name: String
    int_val: Int
    float_val: Float
    str_val: String
    bool_val: Bool
    opt_inner: Optional<Value>
    list_val: List<Value>
    map_keys: List<Value>
    map_vals: List<Value>
    rec_name: String
    rec_fields: List<String>
    rec_vals: List<Value>
```

- `kind` values: `"Int"`, `"Float"`, `"String"`, `"Bool"`, `"Void"`, `"Nothing"`, `"Optional"`, `"List"`, `"Set"`, `"Map"`, `"Record"`.
- **Sets (`kind == "Set"`):** stored in sorted unique order inside `list_val` using `compare_values`, guaranteeing deterministic iteration and `{a, b}` formatting parity with compiled C (`_meme_fmt_set_*`).
- **Maps (`kind == "Map"`):** stored in sorted key order across parallel `map_keys` / `map_vals` lists (`String` or `Int` keys), matching compiled binary `{k: v}` formatting and deterministic iteration order.
- **Records (`kind == "Record"`):** `rec_name` plus declaration-ordered `rec_fields` / `rec_vals`, formatting as `RecName(f1=v1, f2=v2)`.
- **Value semantics (`deep_copy_value`):** Assigning identifiers, passing container/record arguments, reading container fields, or popping/mutating lists performs deep copy (preserving Memelang's value semantics identically across interpreter and compiled targets).
- **Formatting parity (`format_value`):**
  - `Bool`: `"true"` / `"false"`.
  - `Float`: prints integer-valued floats without trailing `.0` when `floor(v) == v` (or integer-equivalent range matching compiled `_meme_fmt_Float` / `_meme_format_float`), matching compiled C/Python targets.
  - `Optional`: `"None"` when `opt_inner is nothing` (or `"Nothing"`), else `format_value(value of opt_inner)`.

### 4.2 Session State & Scoping (`eval_stmt.meme`)

- `ScopeEntry`: `name: String`, `var_type: String`, `val: Value`.
- `ScopeFrame`: `entries: List<ScopeEntry>`.
- `FuncEntry`: `def_info: FnDef`, `body: List<Node>`.
- `Session`:
  - `frames: List<ScopeFrame>` (`frames[0]` is persistent global/REPL scope; control blocks and function calls push frames onto a call-local stack or pass bounded scope frames).
  - `functions: List<FuncEntry>` (AST body + `FnDef`).
  - `records: List<RecordDef>` (seeded lazily or upfront with built-in `ProcessResult(exit_code: Int, stdout: String, stderr: String)`).
  - `imported_files: List<String>` (canonicalized imported module paths + parsed module functions/records).
  - `cli_args: List<String>` (`[prog_name, arg1, ...]`).
  - `last_status: Int` (synced to session var or exposed in `Session`, resettable).
  - `call_depth: Int` (max `256`).
- `EvalStmtResult`: `signal: String` (`""`, `"return"`, `"break"`, `"continue"`, `"exit"`, `"error"`), `ret_val: Value`, `exit_code: Int`, `err_msg: String`, `err_line: Int`.
- **Lexical lookup & mutation (`set`):** `define` binds in the innermost active frame; `set x to ...` searches inward-to-outward and updates `x` in the owning frame. Function calls execute with `[frames[0], param_frame]` (module/top-level globals + parameters) or isolated `[param_frame]` matching compiled C scoping (top-level vars in `main()` are NOT C globals accessible inside functions, while `ProcessResult` / `records` / `functions` ARE module-wide!).
  - Specifically, in compiled Memelang, functions only see their own parameters and local definitions plus all top-level `record` and `function` definitions — functions do NOT capture REPL `frames[0]` locals unless passed as parameters. Matching compiled scoping prevents interactive-vs-compiled divergence when a user promotes REPL code into a `.meme` script.

### 4.3 Language Coverage (`eval_expr.meme`, `eval_stmt.meme`, `json_rt.meme`)

Supports the full `v0.6.0-beta` native subset:
- **Expressions:** numeric/string/bool literals (with proper escape decoding), unary (`-`, `not`, `upper`, `lower`, `trim`, `sha256 of`, `length of [string]`, `integer value of`, `float of`, `text of`, `number of`, `character of`, `is digit`/`is letter`/`is upper`/`is lower`, `optional`, `value of`), binary arithmetic (`+`, `-`, `*`, `/`, `%`, short-circuiting `and`/`or`), comparisons (`==`, `!=`, `<`, `<=`, `>`, `>=`, `is nothing`, `is not nothing`, `starts with`, `ends with`, `contains`, `has key`), `or else` lazy short-circuiting, indexing (including `map[key or else default]`) & string/list slicing, `char at`, `index of ... in ...`, `replace ... with ... in ...`, `split ... by ...`, `join ... with ...`, `format ... with ... decimals`, `file exists`, `list files in`, `environment variable`, `current directory`, `try change directory`, `current epoch seconds`, `argument count` / `argument <n>`, `run command`, `run interactive`, `read line [or else]`, `read String/Int/Float/Bool [with prompt ...]`, `read string/lines from file [or else]`, `read json file/record/records [or else]`.
- **Statements:** `define`, `set` (var, `rec.field`, `list[i]`, `map[k]`), `if`/`else if`/`else`, `match`/`when`/`otherwise`, `while`, `for from..to`, `for each` (List, Set, Map keys with optional index), `append`/`add`/`remove`/`subtract`/`multiply`/`divide`, `sort`, `filter`, `call`, `print`/`print_err` (`print error` / `print to error`), `write`/`append`/`copy`/`move`/`rename`/`delete file`, `create directory`, `change directory`, `set environment variable` (updates OS env and syncs `Session.frames[0]`), `write [record|records] as json`, `use <module>`, `record`, `function`, `return`, `break`, `continue`, `exit with code`, `fail with`, `assert`, and `test` blocks (in `.meme` scripts, top-level runs normally skipping `test` blocks unless a dedicated flag is added later).
- **`json_rt.meme`:** Recursive JSON tokenizer & AST/Value decoder/encoder (depth cap `128`) validating every decoded value strictly against `RecordDef` field types (`Int` excluding bool, `Float` excluding bool, `String`, `Bool`, `Optional<...>`, `List<...>`, `Set<...>`, `Map<String|Int, ...>` with strict integer key validation, nested records), using fixed-point `format ... with 6 decimals` within `|v| <= 9e9` and `format_float_val` above `9e9`, and reusing the C runtime's `file exists` / `read string from file ... or else` safety.

### 4.4 Static Checking & Turn Rollback Policy

- **`.meme` Script Mode:** Parses full file, runs `check_file_ast(root, path)` from `checker.meme`. Any syntax/opaque error or `TypeError` halts before executing any statement and exits `1`.
- **Interactive REPL & `.msh` Mode:**
  - Parses the submitted statement/block via `parse_source`. Refuses any `opaque` node before execution.
  - Builds temporary `VarSymbol`, `RecordDef`, and `FnDef` snapshots from the active `Session`, runs `check_stmt` (`checker.meme`) on each top-level AST statement in the block, and rejects type errors before executing.
  - Snapshots `Session` (`frames`, `functions`, `records`) before mutating; if execution yields `signal == "error"`, restores the snapshot (note: external OS filesystem or child-process side effects that already ran are not transactional), sets `last_status = 1` (and syncs `last_status: Int` in `frames[0]`), prints the error, and keeps the interactive shell alive (or exits `1` in `.msh` / `-c` mode). On clean turn completion (`signal == ""`), `last_status` is updated to `0` in both `Session` and `frames[0]`.

---

## 5. Script Runner & Security Invariants

### 5.1 Shebang & Line-Number Preservation

When loading `<script.meme>` or `<script.msh>`:
- If the source starts with `#!`, replace characters up to the first `\n` (excluding `\n`) with `#` (a single blank comment line) rather than deleting line 1. Line numbers for line 2+ remain exact across parse errors, checker diagnostics, and runtime error messages.
- Relative `use <mod>` imports resolve relative to the script's parent directory (just like `meme` and `memelang-compiler`).
- In interactive mode, `use <mod>` resolves relative to `current directory`.

### 5.2 Consolidated Security Invariants

1. **Zero shell-injection via variable bridging:** Memelang session values are never interpolated into the `/bin/sh -c` command string by `memesh`; they travel purely as `/usr/bin/env KEY=VALUE` argv elements for the child process.
2. **Bridge identifier, env denylist & size caps:** Session variables with names failing `[A-Za-z_][A-Za-z0-9_]*` or matching `LD_*`, `DYLD_*`, `MEMESH_*`, `MEME_*`, or the shell/interpreter/runtime denylist (`IFS`, `ENV`, `BASH_ENV`, `CDPATH`, `PATH`, `HOME`, `SHELL`, `USER`, `SHELLOPTS`, `BASHOPTS`, `PS4`, `PROMPT_COMMAND`, `GLOBIGNORE`, `FPATH`, `ZDOTDIR`, `HISTFILE`, `GCONV_PATH`, `LOCPATH`, `NLSPATH`, `GETCONF_DIR`, `GLIBC_TUNABLES`, `HOSTALIASES`, `TMPDIR`, `OPENSSL_CONF`, `SSLKEYLOGFILE`, `PYTHONPATH`, `PYTHONSTARTUP`, `PERL5LIB`, `PERL5OPT`, `RUBYLIB`, `RUBYOPT`, `NODE_OPTIONS`, `JAVA_TOOL_OPTIONS`, `_JAVA_OPTIONS`, `GIT_EXEC_PATH`, `GIT_SSH_COMMAND`) are excluded from automatic child bridging, as are values `> 16,384` chars or entries pushing total bridged env size over `262,144` chars; explicit `export NAME=VALUE` still enforces valid `[A-Za-z_][A-Za-z0-9_]*` keys and rejects `=` / `\0`.
3. **Symlink & traversal protection:**
   - `use` module loading enforces `is_symlink_path` / path-segment safety and max import depth `64` (inherited from `checker.meme`).
   - History file load/save uses `O_NOFOLLOW` atomic temp-rename + `S_ISREG` checks inherited from `v0.6.0-beta` `memelang-compiler` plus fail-closed `-d`/`-w`/`-x` parent directory checks.
   - All `write`/`append`/`copy`/`move`/`rename`/`delete`/`create directory`/`read json` runtime operations normalize/check permissions (`-d`/`-r`/`-w`/`-x`) and symlink ancestors prior to delegating to the hardened `v0.6.0-beta` C runtime (`O_NONBLOCK` + `fstat` + `S_ISREG`, `lstat` source checks, `umask`-honoring `fchmod`).
4. **Signal & TTY hygiene:** Interactive POSIX children run under `run interactive`, inheriting `v0.6.0-beta`'s `SIGINT`/`SIGQUIT` deferral in the parent `memesh` process so `Ctrl-C` interrupts the foreground child without killing the shell.
5. **Recursion & depth caps:** Function calls and AST evaluation/traversal capped at `256`; module imports capped at `64`; JSON nesting capped at `128`; history capped at `1,000` lines; multi-line block buffer capped at `262,144` chars.

---

## 6. Testing, Packaging & Milestone Release Gate

### 6.1 Unit Tests (`projects/memesh/tests/meme/`)

- `01_value_json_test.meme` — `Value` equality, ordering, deep-copy isolation, `format_value` parity across primitives/collections/records/optionals, recursive `json_rt.meme` decode/encode including `Map<Int, Float>` and `Optional<List<String>>`.
- `02_router_test.meme` — deterministic keyword vs multi-word starter vs builtin vs `! <cmd>` vs `: <expr>` vs POSIX classification, `sort` disambiguation, history expansion (`!!`, `!N`), multi-line `:` accumulation.
- `03_eval_and_bridge_test.meme` — expression/statement evaluator, recursion depth limit, REPL rollback on error, and POSIX bridge env-key filtering/denylist (`LD_PRELOAD` blocked, shell metacharacters in values preserved safely without injection).

### 6.2 Oracle & Integration Suite (`projects/memesh/tests/run_memesh_oracle.sh`)

- **Compiled-vs-`memesh` parity oracle:** Executes representative `examples/` programs (arithmetic, strings, lists/sets/maps, records, recursion, file I/O, JSON records, `use` modules, Wave S1) through both `dist/memesh <prog.meme>` and `memelang-compiler`-compiled native binaries, asserting byte-for-byte identical stdout and exit codes.
- **Interactive piped REPL tests:**
  - `cd`, `pwd`, `export`, `$OLDPWD`, `history`, `!!`, `vars`, `funcs`, `reset`, `exit 7`.
  - POSIX pipes (`printf 'b\na\n' | sort`), redirects (`>` / `>>`), `&&`/`||`, and Memelang variable bridging with dangerous characters (`define p: String as "$(rm -rf /); echo safe"` → `/bin/sh` prints literal string safely without command execution).
  - Multi-line `function` and `for each` block entry using `... ` continuation.
  - Runtime error recovery (`fail with "boom"`, `value of nothing`) keeps interactive session alive with `last_status == 1` and intact prior variables.
- **CLI mode tests:** `-c`, executable `#!/usr/bin/env memesh` `.meme` shebang passing CLI arguments, `.msh` / `--hybrid` script execution, and negative static-error / opaque-syntax refusal in `.meme` mode.

### 6.3 Packaging & Milestone Gate

- Built binary lives at `projects/memesh/dist/memesh` (`memelang-compiler transpile main.meme` + `gcc -std=c11 -O2 -static`, stripped) and is bundled alongside `memelang` and `memelang-compiler` in release archives.
- Before tagging `v0.7.0-beta`, run and pass all three independent reviews from [AGENTS.md](../../AGENTS.md) (Code Review → Streamline Review → Security Review), fix all agreed findings, re-verify the full unit + oracle suites, bump submodule pointers, and update umbrella release docs.
