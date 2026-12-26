# Bootstrap Seed (`bootstrap/`)

This directory holds the single committed Stage-0 C11 seed (`bootstrap/selfhost/main.c`) used to build the self-hosted Memelang compiler with zero Python dependencies.

## Reflexive Fixed-Point Contract

`bootstrap/selfhost/main.c` is emitted by compiling `compiler/main.meme` with the compiler itself. It inlines all frontend and backend modules (`compiler/frontend/*.meme`, `compiler/backend/*.meme`, `compiler/main.meme`).

The bootstrap proof is:

1. **Stage 0:** Compile `bootstrap/selfhost/main.c` with any C11 compiler (`cc -std=c11 -O2 bootstrap/selfhost/main.c -o stage0 -lm`).
2. **Stage 1:** Transpile `compiler/main.meme` with `stage0` → `stage1.c`, compile to `stage1`.
3. **Stage 2:** Transpile `compiler/main.meme` with `stage1` → `stage2.c`.
4. **Verify:** `sha256(bootstrap/selfhost/main.c) == sha256(stage1.c) == sha256(stage2.c)`.

Any change under `compiler/` must regenerate `bootstrap/selfhost/main.c` and satisfy the 3-stage fixed point above.
