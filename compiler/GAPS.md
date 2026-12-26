# GAPS: meme-transpiler-c

## Parser & Transpiler Status

Across all canonical benchmark programs required by `PLAN.md`:
1. `examples/hello.meme`
2. `examples/fizzbuzz.meme`
3. `examples/advanced/512_cli_argument_router.meme`
4. `examples/advanced/538_recursive_optional.meme`
5. `examples/advanced/539_json_record_collections.meme`
6. `examples/advanced/540_json_nested_records.meme`
7. `projects/meme-parser/examples/541_sha256.meme`

**Gaps Count: 0.**
Every construct used in these programs parses with zero opaque nodes using `--provider heuristic`, passes static verification by `checker.meme`, and transpiles to clean, valid C11 code matching the behavior of the reference compiler.

---

## Clean Refusal Contract

Per `PLAN.md` and `BATCH_B_TASK.md`, the transpiler never emits silently-broken C code. Any construct outside the supported subset exits with code 1 and outputs:
```
transpile: construct '<kind>' is outside the transpiler subset (line L)
```

### Supported Subset (Batch B & Self-Hosting Extended)

- **Parent-Relative Imports**: `use ../module` is supported end-to-end (parse, check, C codegen, and transitive module resolution). Tested and verified against oracle in `tests/fixtures/parent_relative/nested/probe.meme`.
- **Float Formatting**: `format <expr> with <N> decimals` is fully supported with half-away-from-zero rounding matching `c_gen.py`. Tested and verified on `examples/advanced/527_json_records.meme`.
- **Reflexive Self-Hosting Subset**: All constructs across the 9 transpiler source modules (`ast`, `keywords`, `lexer`, `expr`, `stmt`, `checker`, `cgen_prelude`, `cgen`, `main`) are 100% within the supported transpiler subset, compiling to `selfhost/*.c` and linking into `selfhost_bin`.

### Refused Constructs

1. **Absolute Path Imports**:
   - `use /outside_module`
   - Refusal message: `transpile: construct 'absolute use' is outside the transpiler subset (line L)`
   - Reason: Absolute filesystem paths are not portable.

2. **Opaque Parser Nodes**:
   - Unrecognized or non-standard syntax resulting in opaque nodes (`opaque`) is caught during code generation and rejected cleanly with the construct name and line number.

3. **Static Verification Failures**:
   - Any program failing static type checks (e.g., assigning a `String` to an `Int`) is refused at the checker phase before codegen begins.
