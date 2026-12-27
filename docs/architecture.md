# Architecture

Memelang is organized as a **self-hosted monorepo**: the compiler,
shell, terminal IDE, and source pipeline are all written in Memelang, share a
single frontend, and bootstrap to a byte-identical fixed point with zero Python
required at build or runtime.

---

## 1. Monorepo Layout

```text
compiler/
  frontend/        Single shared Memelang frontend (7 modules)
    ast.meme       AST node model, equality, diff, tree printing
    keywords.meme  Keyword tables and classifiers
    lexer.meme     Tokenizer (O(N) single-pass)
    expr.meme      Precedence-climbing expression parser
    stmt.meme      Statement and block parser
    checker.meme   Static type-checker, module loader, bounds checks
    emit.meme      Canonical AST-to-text emitter
  backend/         C11 code generator
    cgen.meme      IR/AST -> C11 translator with lazy builtin emission
    cgen_prelude.meme  C11 runtime prelude (CoW containers, JSON, I/O, TTY, math)
  driver/
    memelang       Portable POSIX/macOS CLI driver (run/build/transpile/check)
  main.meme        Compiler entry point (check, transpile)
bootstrap/
  selfhost/main.c  Committed Stage-0 C11 bootstrap seed
tools/
  meme-tools/      Native source pipeline (parse, emit, check, hash, lock)
  memesh/          Memeshell hybrid interactive shell & script runner
  meme-tui/        Terminal IDE & live compiler inspector TUI
stdlib/            Reserved home for pure-Memelang standard library modules
corpus/            Unified locked example corpus (hello, fizzbuzz, advanced/, cs101-cs106/)
tests/             Native verification suites & oracles (run_all_native.sh)
scripts/           build.sh, sanitizers, doc verifier, site exporter, release gates
docs/              Public & engineering documentation
legacy/
  python-workshop/ Quarantined Python reference compiler (slated for v1.0.0 retirement)
```

---

## 2. Compiler Pipeline

```text
  .meme source
       │
       ▼
  lexer.meme ──► expr.meme / stmt.meme ──► checker.meme ──► cgen.meme + cgen_prelude.meme
                                                                     │
                                                                     ▼
                                                             cc -std=c11 -O2 -lm
                                                                     │
                                                                     ▼
                                                             Native executable
```

1. **Lexing (`lexer.meme`):** Single-pass `O(N)` tokenizer handling indentation,
   comments, string escapes, operators (including `//`), and punctuation.
2. **Parsing (`expr.meme`, `stmt.meme`):** Recursive-descent statement parser
   with precedence-climbing expressions and 128-level recursion bounds.
3. **Static Verification (`checker.meme`):** First-pass function/record
   signature registration (enabling forward references and mutual recursion),
   second-pass type checking, module graph resolution (cycle detection, flat
   namespace collision checks, symlink refusal), and negative literal index
   rejection.
4. **C11 Codegen (`cgen.meme`, `cgen_prelude.meme`):** Emits standalone C11
   source in a single amalgamated file containing the runtime prelude, lazily
   emitted helpers (e.g. `TerminalSize`, `ProcessResult`, math/JSON), and
   forward declarations.

---

## 3. Single Shared Frontend Invariant

There is **one** frontend in the entire repository: `compiler/frontend/`.
`compiler/main.meme`, `tools/meme-tools/`, `tools/memesh/`, and
`tools/meme-tui/` all import those exact 7 modules directly via multi-segment
relative `use` paths (no vendored duplicate copies). This invariant is enforced
automatically on every CI run and release tag by `scripts/check_release_gates.sh`.

---

## 4. Reflexive Fixed-Point Bootstrap (Stage 0 → 1 → 2)

`scripts/build.sh` proves self-hosting determinism on every build:

```text
bootstrap/selfhost/main.c ──(cc)──► stage0
stage0 transpile compiler/main.meme ──► stage1.c ──(cc)──► stage1
stage1 transpile compiler/main.meme ──► stage2.c
assert sha256(bootstrap/selfhost/main.c) == sha256(stage1.c) == sha256(stage2.c)
```

Only when all three C files match byte-for-byte does the build proceed to
compile `memesh`, `meme-tui`, and `meme-tools` using `stage1`.

---

## 5. Generated C11 Runtime Model

- **Containers:** Reference-counted, copy-on-write (CoW) `List<T>`, `Set<T>`,
  and `Map<K, V>`. Lists behave as value types; sets and maps maintain
  deterministic sorted iteration order.
- **Arithmetic & Errors:** Checked `int64_t` helpers, runtime bounds checking on
  lists/strings/argv, domain/range guards on math builtins, and explicit
  `Optional<T>` tagged structs.
- **Zero External Dependencies:** Generated executables link only against the
  system C library and `libm`. Linux release binaries are linked `-static` for
  portability across glibc versions.

---

## 6. Documentation & Website Sync Pipeline

```text
docs/*.md + corpus/ + VERSION
        │
        ▼
scripts/export_site_bundle.py
  • Validates H1 titles, heading anchors, and relative doc links
  • Exports versioned docs (docs/v<VER>/) + latest (docs/latest/)
  • Emits release.json (4-platform URLs + SHA-256), examples.json, manifest.json
        │
        ▼
.github/workflows/sync-site.yml
  • Uploads memelang-site-bundle artifact
  • Sends repository_dispatch (memelang-site-sync) to ahardy11397/memelang-site
        │
        ▼
Cloudflare Workers (https://memelang.hardytech.us)
```

See [Releasing](RELEASING.md) for the full dispatch payload schema and secret
setup.
