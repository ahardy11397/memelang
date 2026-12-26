# meme-tui

Single-binary, zero-GUI terminal IDE and compiler TUI for Memelang, written in
100% Memelang on top of Wave S1 (`run command`, `run interactive`, cwd/env) and
Wave S2 (`enter raw mode`, `exit raw mode`, `is terminal`, `terminal size`,
`read key within <ms> milliseconds`, `print without newline`).

## Features

- **Multi-file editor** with tab bar, line numbers, error gutter (`!`),
  auto-indentation on `:`, horizontal/vertical scroll, pre-save directory/
  symlink/writability validation plus atomic `lstat`/`mkstemp`/`rename` writes
  via native `write file`, and double-press `Ctrl+Q`/`Ctrl+W` unsaved-change guards.
- **Syntax highlighting** powered directly by the vendored Memelang lexer
  (`lexer.meme`), with C0/C1/ESC control-byte sanitization to block terminal
  escape injection from untrusted files or command output.
- **Live compiler inspector** (`Diagnostics`, `Tokens`, `AST`, `Canonical`)
  running `tokenize -> parse_source -> opaque/ambiguity detection -> check_file_ast -> emit_program`
  on every edit, plus one-key canonical formatting (`Ctrl+F` / `F4`).
- **Integrated build/run output pane** invoking `memelang run` (`Ctrl+R` / `F5`)
  and `memelang build` (`Ctrl+B` / `F6`), discovering `MEMELANG_BIN` or the
  sibling `projects/meme-transpiler-c/dist/memelang`.
- **Embedded `memesh` pane** (`Ctrl+E` / `F3`) with persistent cwd, command
  history (Up/Down recall), `cd`/`pwd`/`clear` builtins, plus suspend/resume
  launch into full interactive `memesh` (`Ctrl+G` / `F7`).
- **Non-interactive CLI inspection** (`meme-tui --inspect <file.meme>`) for
  CI pipelines and scripting without requiring a TTY.

## Usage

```bash
./dist/meme-tui                           # Interactive TUI with scratch buffer
./dist/meme-tui path/to/a.meme b.meme     # Open multiple files in tabs
./dist/meme-tui --inspect path/to/a.meme  # Non-interactive static/canonical check
./dist/meme-tui --version                 # Print version
./dist/meme-tui --help                    # Print usage and keybindings
```

Environment overrides:
- `MEMELANG_BIN`: path to `memelang` driver binary for build/run pane
- `MEMESH_BIN`: path to `memesh` binary for embedded shell pane

## Keybindings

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

## Build & Verify

From `/mnt/ssd/projects/meme`:

```bash
projects/meme-transpiler-c/dist/memelang-compiler check projects/meme-tui/main.meme
MEMELANG_CFLAGS="-std=c11 -O2 -static" projects/meme-transpiler-c/dist/memelang build projects/meme-tui/main.meme -o projects/meme-tui/dist/meme-tui
strip projects/meme-tui/dist/meme-tui

# meme test executes in a temp cwd, so pass absolute tool paths:
for t in projects/meme-tui/tests/meme/*.meme; do
    MEMELANG_BIN="$PWD/projects/meme-transpiler-c/dist/memelang" \
    MEMESH_BIN="$PWD/projects/memesh/dist/memesh" \
    uv run --offline --no-sync meme test "$t" --provider heuristic --target python
    MEMELANG_BIN="$PWD/projects/meme-transpiler-c/dist/memelang" \
    MEMESH_BIN="$PWD/projects/memesh/dist/memesh" \
    uv run --offline --no-sync meme test "$t" --provider heuristic --target c
done

projects/meme-tui/tests/run_meme_tui_oracle.sh
```
