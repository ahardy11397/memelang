# meme-transpiler-c

A C11 target transpiler written entirely in **Memelang** (100% pure Memelang). It parses and type-checks a `.meme` source program using the vendored parser and checker modules, and transpiles the typed AST to self-contained C11 source code that compiles with standard C compilers (`gcc -O2 file.c -lm`).

This project implements **Self-Hosting Step 11** of the Memelang compiler ladder.

---

## 1. CLI Usage

The transpiler provides a CLI interface implemented in [main.meme](main.meme):

### Transpile to C11
```bash
./transpiler_c_bin transpile <file.meme> -o <out.c>
```
* Compiles `<file.meme>`, validates static types using `checker.meme`, and emits self-contained C11 code to `<out.c>`.
* If `<out.c>` is `-`, the generated C code is written to standard output.
* If any type errors or unsupported constructs are detected, compilation is aborted cleanly with exit code 1.
* Automatically resolves and recursively transpiles sibling imported modules (`use <sibling_module>`).

### Static Verification / Type Checking
```bash
./transpiler_c_bin check <file.meme> [more.meme ...]
```
* Runs static verification on the specified `.meme` files using the checker without code generation.

---

## 2. Architecture

The compiler consists of the following layout:

* `compiler/frontend/` — single shared Memelang frontend (`ast.meme`, `keywords.meme`, `lexer.meme`, `expr.meme`, `stmt.meme`, `checker.meme`, `emit.meme`), imported by both `compiler/` and `tools/{meme-tools,memesh,meme-tui}/`.
* `compiler/backend/cgen_prelude.meme` — runtime prelude containing POSIX and C11 headers, dynamic string buffer helpers, string/math/file/CLI/SHA-256 helpers, generic containers (`List`, `Set`, `Map`, `Optional`), and JSON engines.
* `compiler/backend/cgen.meme` — C11 code generator.
* `compiler/driver/memelang` — portable POSIX/macOS compiler driver.
* `compiler/main.meme` — CLI entry point routing `transpile` and `check` commands.

Build with `./scripts/build.sh` (outputs to `build/bin/` and verifies the Stage 0 → Stage 1 → Stage 2 reflexive fixed point against `bootstrap/selfhost/main.c`).

---

## 3. Transpilation Subset

The transpiler covers the core Memelang grammar and AST nodes:

### Statements
* **Record Definitions**: Generates typedefs, C `struct` types, copy functions, equality operators, formatting functions (`_meme_fmt_<Record>`), and optional JSON deserializers and serializers.
* **Function Definitions**: `function name(params) -> ReturnType:` transpiled to `static <c_type> name(<c_params>)`.
* **Variables & Assignments**: `define [list|set|map] name as expr` and `set target to expr`.
* **Control Flow**:
  * `if / else if / else`
  * `while <cond>:`
  * `for each <var> in <collection>:`
  * `for <var> from <start> to <end>:`
  * `return <expr>`
  * `exit with code <code>`
* **I/O Statements**:
  * `print`: Exact runtime formatting mirroring `c_gen.py` (proper spacing, integers, half-away-from-zero float rendering, boolean `true`/`false`, record formatting, container representations).
  * `write [record|records] as json to file <path>`
  * File operations: `write file`, `append file`, `copy file`, `move file`, `rename file`, `delete file`, `create directory`.
* **Collection Mutations**: `add <val> to <collection>`, `append <val> to <list>`, `remove <val> from <collection>`, `remove at <idx> from <list>`.
* **Module Imports**: Sibling `use <module>` statements recursively transpile imported modules to corresponding `.c` files.

### Expressions
* **Literals**: Integer (`Int`), Floating-point (`Float`), String (`String`), Boolean (`true` / `false`), `nothing` (null/empty optional).
* **Arithmetic & Logic**: `+`, `-`, `*`, `/` (float division), `//` (integer division via truncated semantics), `%` (Euclidean modulo), `and`, `or`, and `not`.
* **Comparisons**: `==`, `!=`, `<`, `<=`, `>`, `>=` with deep equality for records and containers.
* **String Operations**: String concatenation (`+`), `length of string`, `char at <idx> of <s>`, `slice <s> from <start> to <end>`, `index of <subseq> in <s>`, `split <s> with <delim>`, `number of <s>` (codepoint), `character of <code>`, `is digit`, `is letter`, `is uppercase`, `is lowercase`.
* **Optional Types**: `value of <opt>` (checked unwrap), `value of <opt> or else <default>`, `<opt> is nothing`, `<opt> is not nothing`.
* **Collections**: List literals `[...]`, Set literals `{...}`, Map literals `{"k": v}`, list/map indexing `m[k]`, `contains`.
* **Cryptography & Math**: `sha256 of <expr>`, `abs`, `min`, `max`, `round`, `floor`, `ceil`.
* **CLI Arguments**: `argument count`, `argument at <idx>`.
* **File & JSON Reading**:
  * `read string from file <path>` / `read lines from file <path>`
  * `read json list from file <path>`
  * `read json record <Record> from file <path>`
  * `read json records <Record> from file <path>`

---

## 4. Refusal Rules

The transpiler enforces strict fail-fast validation:

1. **Static Type Checker Failures**:
   * Any program that does not pass `checker.meme` type verification is refused before code generation:
     ```
     [Static Verification Error] line L: <message>
     ```
   * Process exits with code 1; no invalid C code is ever emitted.
2. **Out-of-Scope Language Constructs**:
   * Any construct outside the supported subset exits with code 1 and outputs:
     ```
     transpile: construct '<kind>' is outside the transpiler subset (line L)
     ```
3. **Invalid or Absolute Module Imports**:
   * Sibling and parent-relative imports (`use helper`, `use ../other`) are supported and recursively transpiled.
   * Absolute module imports (e.g. `use /outside_module`) are outside the transpiler subset and refused cleanly:
     ```
     transpile: construct 'absolute use' is outside the transpiler subset (line L)
     ```

---

## 5. Oracle Acceptance Test Parity

### The Oracle Invariant
For every program the parser accepts with zero opaque nodes:

$$A = \text{compile with } \texttt{meme compile --target c} \text{ and run with } \texttt{gcc -O2 a.c -lm}$$
$$B = \text{compile with } \texttt{transpiler_c_bin transpile} \text{ and run with } \texttt{gcc -O2 b.c -lm}$$

$A$ and $B$ produce **byte-identical stdout** and **identical exit codes** for identical argv and stdin:
$$\text{stdout}(A) == \text{stdout}(B) \quad \land \quad \text{exit}(A) == \text{exit}(B)$$

### Verified Benchmark Suite

All 7 canonical programs were verified against the real compiler reference backend:

| Program | Features Tested | Result |
| :--- | :--- | :---: |
| `hello.meme` | String literals, stdout formatting, main entry | **MATCH (0 diff)** |
| `fizzbuzz.meme` | Loops, arithmetic modulo `%`, nested branching, functions | **MATCH (0 diff)** |
| `512_cli_argument_router.meme` | Multi-branch CLI argument routing, `argument count`, `argument at`, functions, records (tested with 0 args, 1 arg, 2 args) | **MATCH (0 diff)** |
| `538_recursive_optional.meme` | Recursive record structures (`Node` with `Optional<Node>`), recursive functions | **MATCH (0 diff)** |
| `539_json_record_collections.meme` | Records with `List`, `Set`, `Map` fields; JSON round-trip reading/writing; `delete file` | **MATCH (0 diff)** |
| `540_json_nested_records.meme` | Nested record hierarchies (`Order` containing `Item` lists and maps); JSON serialization/deserialization | **MATCH (0 diff)** |
| `541_sha256.meme` | Standard SHA-256 hash vectors (`empty`, `abc`, `msg`) | **MATCH (0 diff)** |

---

## 6. Building and Running Tests

### Building the Self-Hosted Toolchain
```bash
./scripts/build.sh
```
Builds `build/bin/memelang-compiler`, stages `build/bin/memelang`, builds `build/bin/{meme-tools,memesh,meme-tui}`, and verifies the Stage 0 → Stage 1 → Stage 2 reflexive fixed point against `bootstrap/selfhost/main.c`.

### Running Test Suites
```bash
MEMELANG_ROOT="$PWD" legacy/python-workshop/.venv/bin/meme test tests/compiler/meme/ --provider heuristic --target python
```
Runs the unit and structural test suites ([01_unit_test.meme](../tests/compiler/meme/01_unit_test.meme), [02_oracle_structural_test.meme](../tests/compiler/meme/02_oracle_structural_test.meme), and Wave S2/S3A tests).

### Running the Oracle Acceptance Test Suite
```bash
./tests/compiler/run_oracle_tests.sh
```
Executes the reference C compiler and the Memelang-authored C transpiler across the oracle suite, compiles the resulting C files with `gcc -O2 -lm`, executes them, and asserts byte-identical stdout and exit codes.
