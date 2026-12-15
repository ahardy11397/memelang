# memesh (Memeshell)

`memesh` (`v0.7.0-beta`) is a single-binary, zero-Python, zero-`cc`-at-runtime
hybrid interactive shell and Memelang script runner written in 100% Memelang.

It vendors the deterministic Memelang frontend (`ast`, `keywords`, `lexer`,
`expr`, `stmt`, `checker`) from `projects/meme-transpiler-c/`, executes
Memelang scripts and statements in-process, and delegates non-builtin POSIX
shell commands safely via `/usr/bin/env` and `/bin/sh`.

## CLI Usage

```bash
memesh                                  # Interactive hybrid REPL
memesh -c "<line>"                      # Execute a single hybrid line
memesh <script.meme> [args...]          # Run a canonical .meme script
memesh <script.msh> [args...]           # Run a hybrid .msh script
memesh --hybrid <file> [args...]        # Force hybrid line-by-line execution
memesh --version                        # Print "memesh 0.7.0-beta" and exit 0
memesh --help                           # Print CLI usage and exit 0
```

Supports `#!/usr/bin/env memesh` shebang scripts (preserving line numbers in
static and runtime diagnostics).

# Build & Test

Run all commands from the umbrella repository root (`/mnt/ssd/projects/meme`):

```bash
# Static check (heuristic parser and native compiler)
uv run --no-sync meme check projects/memesh/main.meme --provider heuristic
projects/meme-transpiler-c/dist/memelang-compiler check projects/memesh/main.meme

# Build stripped static native binary (dist/memesh)
MEMELANG_CFLAGS="-std=c11 -O2 -static" projects/meme-transpiler-c/dist/memelang build projects/memesh/main.meme -o projects/memesh/dist/memesh
strip projects/memesh/dist/memesh

# Run Memelang unit tests
for t in projects/memesh/tests/meme/*.meme; do
    uv run --no-sync meme test "$t" --provider heuristic --target c
done

# Run compiled-vs-interpreted parity & CLI/REPL security oracle
MEMESH_BIN=/mnt/ssd/projects/meme/projects/memesh/dist/memesh bash /mnt/ssd/projects/meme/projects/memesh/tests/run_memesh_oracle.sh
```

## REPL Prefixes & Builtins

- `: <stmt|expr>` -- Force Memelang statement or expression evaluation (prints non-`Void` expression results).
- `! <cmd>` -- Force POSIX `/bin/sh` execution.
- `!!` / `!<N>` -- Repeat the last or N-th command from interactive history.
- `<header>:` -- Multi-line Memelang block accumulation (blank line submits; EOF flushes in piped sessions).
- Builtins: `cd [dir|-]`, `pwd`, `export K[=V]`, `unset NAME`, `history [N]`, `vars`, `funcs`, `reset`, `help`, `exit [N]` / `quit`.
- Environment bridge: scalar top-level variables (`Int`, `Float`, `Bool`, `String`) are bridged to POSIX commands via `/usr/bin/env` and `/bin/sh -c --`, excluding dynamic-linker, shell-startup, interpreter, and `MEME_*`/`MEMESH_*` variables.

## Known v0.7 Limitations

- **Compiled C `read` / `copy` `O_NOFOLLOW`:** in the v0.6.0-beta C prelude, `_meme_try_read_file_raw` and `_meme_copy_file_raw` follow symlinks at the C `open()` layer; `memesh` rejects symlinks at its script/module/history/mutator boundaries prior to C dispatch.
- **Fatal C file I/O primitives:** compiled C runtime file-mutator helpers terminate on unexpected kernel errors (`EIO`, `ENOSPC`, race conditions); `memesh` performs non-fatal `-L`/`-e`/`-f`/`-r`/`-w`/`-x`/directory pre-checks so normal missing-path and permission errors set `last_status = 1` without exiting the REPL.
- **History file permissions & `\x80..\xff` unescaping:** compiled `_meme_write_file` writes `~/.memesh_history` using `0666 & ~umask` (typically `0644`, which downgrades an existing `0600` history file's mode on save), and `unescape_meme_str_token` encodes `\x80..\xff` string escapes as UTF-8 codepoints via `character of` rather than raw single bytes.
- **Idle REPL `SIGINT`:** Memelang v0.6 has no signal-handler API; `Ctrl-C` kills an idle prompt, while foreground child commands executed via `run interactive` receive terminal signals normally.
- **OS `unsetenv` scope:** `unset NAME` clears the variable from Memelang session state and warns when an OS environment variable of the same name remains set (no `unsetenv` primitive in v0.6).
- **REPL cross-turn module visibility:** within a single REPL block, `use <mod>` exposes only direct module exports (matching static `check_file_ast`), while transitive helper functions/records remain loaded in session tables for runtime calls and subsequent turns.
- **Vendored frontend recursion:** the vendored v0.6.0-beta parser/checker (`expr.meme`, `stmt.meme`, `checker.meme`) has no built-in AST depth limit on source files, whereas the runtime `Value` helpers and AST evaluator enforce a 256-level recursion bound.
