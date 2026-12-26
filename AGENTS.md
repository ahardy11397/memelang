# AGENTS.md -- meme-tui (Memelang terminal IDE & compiler TUI)

Rules for coding agents working in this repo. This is a 100% Memelang
program built on Wave S1 + Wave S2 primitives and compiled by the umbrella
toolchain at `/mnt/ssd/projects/meme`.

## What lives here

- `ast.meme`, `keywords.meme`, `lexer.meme`, `expr.meme`, `stmt.meme`,
  `verifier.meme`, `emit.meme` -- vendored compiler frontend, static verifier,
  and canonical emitter kept byte-identical to `projects/meme-tools/`. Never
  diverge these locally.
- `ansi.meme` -- ANSI escape builders, control-byte sanitization, width
  fitting, and token-based Memelang syntax highlighting.
- `buffer.meme` -- multi-file `EditBuffer` / `EditorState` model, editing
  operations, viewport clamping, and validated file open/save.
- `inspector.meme` -- live lex/parse/type-check/ambiguity-halt inspector
  and canonical-form preview + diff reporting.
- `runner.meme` -- integrated `memelang run`/`build` capture and embedded
  `memesh` command pane with persistent shell cwd and history.
- `ui.meme` -- layout engine, key dispatch, and pure string frame renderer.
- `main.meme` -- CLI (`--version`, `--help`, `--inspect <file>`) and raw-TTY
  event loop.
- `tests/meme/` -- unit tests (import root modules via `use ../../<module>`).
- `tests/run_meme_tui_oracle.sh` -- CLI and real-PTY end-to-end oracle.

## Verify -- run before claiming done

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

## Non-negotiables

1. **100% Memelang, zero GUI dependencies, zero Python at runtime.**
2. **ASCII-only Memelang source.** All identifiers, keywords, comments, and
   string literals in `.meme` files must be pure ASCII.
3. **Deterministic heuristic/native parser only.** Every construct must parse
   with `--provider heuristic` AND compile cleanly under
   `projects/meme-transpiler-c/dist/memelang-compiler`.
4. **Agents never commit.** Leave all changes uncommitted for coordinator
   review.
5. **USER-LOCKED decisions:** error channel is `Optional<T>`, NOT
   `Result<T, E>`; C++ contract is `g++ -std=c++20`.
6. **Prefix new symbols** (`ansi_*`, `buf_*`, `editor_*`, `insp_*`, `run_*`,
   `ui_*`, `tui_*`) to avoid colliding with the vendored frontend namespace.
