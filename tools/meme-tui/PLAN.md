# PLAN.md -- meme-tui

Architecture plan for `meme-tui` (`v0.8.0-beta`), the terminal IDE and compiler
TUI written in 100% Memelang.

## Module Layout

1. Vendored compiler pipeline (byte-identical to `projects/meme-tools/`):
   `ast.meme`, `keywords.meme`, `lexer.meme`, `expr.meme`, `stmt.meme`,
   `verifier.meme`, `emit.meme`.
2. `ansi.meme`: ANSI escape helpers, C0/C1/ESC sanitization, width fitting,
   and lexer-driven syntax highlighting.
3. `buffer.meme`: multi-file `EditBuffer` / `EditorState` model, editing,
   auto-indent, viewport clamping, and validated open/save.
4. `inspector.meme`: live lex/parse/type-check/ambiguity-halt (opaque node)
   analysis, canonical emission + first-diff check, CLI report formatting.
5. `runner.meme`: `memelang run`/`build` execution capture and embedded
   `memesh -c` runner with persistent cwd and history.
6. `ui.meme`: split/narrow/tiny layout engine, key dispatch, dirty guards,
   modal prompts, help overlay, and pure string frame renderer.
7. `main.meme`: CLI flags (`--version`, `--help`, `--inspect`), TTY check,
   and raw-mode alternate-screen event loop with fast-EOF detection and
   guaranteed terminal restoration.

## Verification

- Unit tests in `tests/meme/` covering buffer ops, inspector diagnostics,
  frame rendering/key dispatch, and runner/embedded `memesh`.
- Static compiler check and stripped static native build (`dist/meme-tui`).
- End-to-end CLI and real-PTY oracle (`tests/run_meme_tui_oracle.sh`) checking
  editing, save, live inspection, run output, embedded `memesh`, dirty quit
  guard, tiny terminal resilience, EOF exit, and full `termios` restoration.
