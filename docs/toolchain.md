# Toolchain Guide

The native Memelang toolchain ships four binaries built from 100%
Memelang source on top of the single shared frontend (`compiler/frontend/`).
Release tarballs bundle `memelang`, `memelang-compiler`, `memesh`, and
`meme-tui`; `meme-tools` is built from source via `./scripts/build.sh`.

---

## 1. `memelang` Driver & `memelang-compiler`

`memelang` is a portable POSIX/macOS driver that wraps the self-hosted
`memelang-compiler` binary and your system C compiler (`cc`).

```bash
memelang run <prog.meme> [args...]        # compile & run in your cwd
memelang build <prog.meme> [-o out]       # compile to a standalone native binary
memelang transpile <prog.meme> -o out.c   # emit single amalgamated C11 file
memelang check <prog.meme> [more.meme]    # static type-check only
```

### Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `MEMELANG_CC` | `${CC:-cc}` | C compiler executable (`gcc` or `clang`) |
| `MEMELANG_CFLAGS` | `-std=c11 -O2` | Replaces default compiler flags entirely |
| `MEMELANG_LDFLAGS` | `-lm` | Replaces default linker flags entirely |
| `MEMELANG_COMPILER` | sibling `memelang-compiler` | Path to the self-hosted compiler binary |

### Behavior

- Programs executed via `memelang run` run in **your current working
  directory**, so relative file paths behave identically to a built binary.
- Arguments after `<prog.meme>` are forwarded directly as `argv` (`argument 1`,
  `argument 2`, …).
- Exit codes from `exit with code N` (`N & 0xFF`) propagate to the shell.
- `transpile` resolves `use` module chains recursively into one C11 file.

---

## 2. `memesh` (Memeshell)

`memesh` is a single-binary, zero-Python, zero-`cc`-at-runtime hybrid
interactive shell and Memelang script runner written in 100% Memelang.

```bash
memesh                                  # Interactive hybrid REPL
memesh -c "<line>"                      # Execute a single hybrid line
memesh <script.meme> [args...]          # Run a canonical .meme script
memesh <script.msh> [args...]           # Run a hybrid .msh script
memesh --hybrid <file> [args...]        # Force hybrid line-by-line execution
memesh --version                        # Print version and exit 0
memesh --help                           # Print CLI usage and exit 0
```

Supports `#!/usr/bin/env memesh` shebang scripts while preserving line numbers
in diagnostics.

### REPL Prefixes & Builtins

- `: <stmt|expr>` — Force Memelang statement or expression evaluation (prints
  non-`Void` expression results).
- `! <cmd>` — Force POSIX `/bin/sh` execution.
- `!!` / `!<N>` — Repeat the last or N-th command from interactive history.
- `<header>:` — Multi-line Memelang block accumulation (blank line submits;
  EOF flushes in piped sessions).
- Builtins: `cd [dir|-]`, `pwd`, `export K[=V]`, `unset NAME`, `history [N]`,
  `vars`, `funcs`, `reset`, `help`, `exit [N]` / `quit`.
- **Environment bridge:** scalar top-level variables (`Int`, `Float`, `Bool`,
  `String`) are bridged to POSIX commands via `/usr/bin/env` and
  `/bin/sh -c --`, excluding dynamic-linker, shell-startup, interpreter, and
  `MEME_*`/`MEMESH_*` variables.

### Current Limitations

- `memesh` rejects symlinks at script, module, history, and mutator boundaries
  before dispatch, and uses non-fatal path pre-checks so missing-path and
  permission errors set `last_status = 1` instead of exiting the REPL.
- `Ctrl-C` kills an idle prompt (foreground child commands launched via
  `run interactive` receive terminal signals normally).
- `unset NAME` clears the variable from Memelang session state and warns if an
  OS environment variable with the same name remains set.
- Within a single REPL block, `use <mod>` exposes direct module exports;
  transitive helper definitions remain loaded for runtime calls and later turns.
- Shared frontend enforces 128-level AST recursion bounds; `memesh` value and
  evaluator helpers enforce 256-level recursion bounds.

---

## 3. `meme-tui` (Terminal IDE & Compiler Inspector)

`meme-tui` is a single-binary, zero-GUI terminal IDE built on Memelang's Wave
S1 (subprocess/env/cwd) and Wave S2 (raw TTY, key decoding, timing) primitives.

```bash
meme-tui                           # Interactive TUI with scratch buffer
meme-tui path/to/a.meme b.meme     # Open multiple files in tabs
meme-tui --inspect path/to/a.meme  # Non-interactive static/canonical check (CI)
meme-tui --version                 # Print version
meme-tui --help                    # Print usage and keybindings
```

Environment overrides:
- `MEMELANG_BIN` — path to `memelang` driver for build/run pane
- `MEMESH_BIN` — path to `memesh` binary for embedded shell pane

### Features

- **Multi-file editor:** tab bar, line numbers, error gutter (`!`), auto-indent
  on `:`, horizontal/vertical scroll, pre-save symlink/writability checks with
  atomic writes, and double-press `Ctrl+Q`/`Ctrl+W` unsaved-change guards.
- **Syntax highlighting:** powered directly by `compiler/frontend/lexer.meme`,
  with C0/C1/ESC control-byte sanitization to prevent terminal escape injection.
- **Live 6-pane inspector:** `Diag` (diagnostics), `Tok` (tokens), `AST`,
  `Can` (canonical form), `Out` (build/run output), and `Sh` (embedded
  `memesh`), plus one-key canonical formatting (`Ctrl+F` / `F4`).
- **Integrated build/run:** invokes `memelang run` (`Ctrl+R` / `F5`) and
  `memelang build` (`Ctrl+B` / `F6`).
- **Embedded `memesh` pane:** persistent cwd, Up/Down history recall,
  `cd`/`pwd`/`clear`, and full interactive launch (`Ctrl+G` / `F7`).

### Keybindings

| Key | Action |
|---|---|
| `Ctrl+S` | Save active buffer (prompts path for scratch buffers) |
| `Ctrl+O` | Open file in a new tab (or focus existing tab) |
| `Ctrl+N` | New scratch buffer tab |
| `Ctrl+W` | Close active tab (double-press if modified) |
| `Ctrl+T` / `F9` | Next tab |
| `F8` / `Alt+P` | Previous tab |
| `Ctrl+P` / `F2` | Next inspector pane (`Diag` / `Tok` / `AST` / `Can` / `Out` / `Sh`) |
| `Shift+Tab` | Previous inspector pane |
| `Ctrl+U` / `Ctrl+D` | Scroll inspector pane up / down |
| `Ctrl+F` / `F4` | Format active buffer to canonical Memelang |
| `Ctrl+R` / `F5` | Run active buffer via `memelang run` |
| `Ctrl+B` / `F6` | Build active buffer via `memelang build` |
| `Ctrl+E` / `F3` | Run a command in the embedded `memesh` pane |
| `Ctrl+G` / `F7` | Launch full interactive `memesh` (suspends TUI) |
| `Esc` | Cancel prompt, disarm warning, or return from narrow pane |
| `F1` / `Alt+H` | Toggle help overlay (Up/Down to scroll) |
| `Ctrl+L` | Force refresh live inspection |
| `Ctrl+Q` | Quit (double-press if any buffer is modified) |

---

## 4. `meme-tools` (Source Pipeline CLI)

Built from source via `./scripts/build.sh` (`build/bin/meme-tools`),
`meme-tools` provides the unified native source-processing pipeline:

```bash
meme-tools parse <file.meme> [-o out.json]    # Parse AST to text or JSON
meme-tools emit <file.meme> [-o out.meme]     # Emit canonical Memelang
meme-tools check <file.meme> [file2.meme ...] # Check lockfile freshness
meme-tools hash <file.meme>                   # Print normalized SHA-256 hash
meme-tools lock <file.meme> [-o out.lock]     # Verify, lower IR, write lockfile
```

### `check` Verdict Table

| Verdict | Meaning | Exit Code |
|---|---|---|
| `LOCKED-FRESH` | Normalized SHA-256 matches `entry.source_sha256` exactly | `0` (if all fresh) |
| `LEXICAL-FRESH` | Exact hash differs; comment-filtered tokens match `canonical_meme` | `1` |
| `DRIFTED` | Substantive code edits occurred; recompilation required | `1` |
| `NO LOCK` | Lockfile `<file>.lock` does not exist | `1` |
| `NO ENTRY` | Lockfile exists, but has no matching entry | `1` |
| `ERROR` | Source unreadable or lockfile JSON malformed | `1` |

### `lock` Safety Contract

- Refuses symlinked source paths and symlinked (including dangling) lockfile
  destinations up front with exit `1`.
- Refuses to overwrite an existing lockfile (exit `1`).
- Runs the shared static verifier (`compiler/frontend/checker.meme`) with
  cached module ASTs (avoiding double-read TOCTOU) before lowering IR.
- Enforces module name validation, 64-level import depth cap, root/cwd
  containment, and symlink refusal.
- Writes `doc + "\n"` atomically via `write file` and prints
  `<out.lock>: LOCKED`.
