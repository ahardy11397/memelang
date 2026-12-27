# Writing Memelang — A Practical Guide

Memelang is a programming language written in plain English. You write a `.meme`
file, the compiler parses your English into a strictly-typed Intermediate
Representation (IR), statically verifies it for type errors and unresolvable
ambiguity, and emits a native executable (via C11) — or, with the Python
toolchain, source for **Python 3**, **Rust**, **C++20**, **Go**, **C (C11)**,
or **TypeScript (Node.js)**.

Designing software still takes someone who knows how to design software.
Memelang just removes the ceremony between your design and running code.

## Running programs natively

The shipped compiler is a static native binary. No Python, no interpreter, no
VM — the only requirement beyond the binary itself is any C compiler (`cc`) on
your PATH:

```bash
curl -LO https://github.com/ahardy11397/memelang/releases/download/v0.7.2-beta/memelang-v0.7.2-beta-linux-x86_64.tar.gz
tar xzf memelang-v0.7.2-beta-linux-x86_64.tar.gz

./memelang run my_program.meme            # compile & run (args + stdin forwarded)
./memelang build my_program.meme -o app   # standalone native executable
./app

./memelang transpile my_program.meme -o app.c   # emit C11 source only
./memelang check my_program.meme                # static type-check only
```

Commands in this guide are written against the native driver unless a section
is explicitly marked **Python toolchain**. The
[Appendix](#appendix-the-python-toolchain) covers the Python toolchain
(`uv run meme ...`) used to develop the compiler and to reach the features the
native build does not expose yet.

---

## 1. The Two Voices

Memelang accepts two dialects:

### Canonical Structured English — the native voice

Typed, colon-terminated blocks. This is what the native compiler accepts,
fully offline, with no model and no network:

```meme
# FizzBuzz in Structured English
function is_divisible(n: Int, d: Int) -> Bool:
    return n % d == 0

for i from 1 to 20:
    if is_divisible(i, 15):
        print "FizzBuzz"
    else:
        if is_divisible(i, 3):
            print "Fizz"
        else:
            if is_divisible(i, 5):
                print "Buzz"
            else:
                print i
```

```bash
./memelang run fizzbuzz.meme
```

### Conversational Memelang — the dictation voice

Looser English with a class/function layout:

<!-- meme:fragment -->
```meme
this runs in the shell

class bank-account

  define function deposit with balance, amount
    return balance + amount

  define function withdraw with balance, amount
    if amount <= balance
      return balance - amount
    else
      return balance - amount - 10

  # Top-level statements run directly (do not define main()):
  define initial_balance from user "Opening balance?"
  define dep_amount from user "Deposit amount?"
  define final_balance as withdraw from step1, with_amount
  print final_balance
```

> **This voice requires the Python toolchain** (see the Appendix) with an LLM
> provider — local GGUF, Ollama, an OpenAI-compatible server, or Gemini. The
> native compiler accepts **Canonical Structured English only**; a
> conversational-voice program is rejected with a parse error. The rest of
> this guide marks every conversational-only construct **Python toolchain
> only**.

---

## 2. Anatomy of a Canonical Program

- **Top-level execution:** Memelang programs are top-level statements. Defining a
  `function main()` is rejected by the static verifier (`Error: do not define main() —
  Memelang programs are top-level statements; use 'call <fn>(...)' or top-level code`).
  Write helpers as `function` definitions and call them from top-level code.
- **Structure:** a program is a sequence of `record` definitions, `function`
  definitions, and executable top-level statements. Indentation defines block
  nesting; block headers end with a colon.
- **Comments:** `# ...` lines and inline trailing `# ...` comments (outside string
  literals) are ignored.
- **One statement per line.** Each line should read as a single command — this is
  the single best habit for keeping programs unambiguous.

<details>
<summary>Anatomy of a <em>conversational</em> program (Python toolchain only)</summary>

<!-- meme:fragment -->
```meme
this runs in the shell          ← optional header: program reads stdin

class my-program                ← optional class wrapper, kebab-case name

  define function helper with a, b    ← untyped params (types inferred)
    return a + b

  # Top-level code runs directly after helpers (do not define main())
  ...
```

- `this runs in the shell` marks the program as interactive (reads from the user).
- `class <kebab-name>` groups helper functions. It compiles to plain functions in the
  target language — it is an organizational device, not objects.
- In this voice, legacy `define function main` blocks are unwrapped into top-level
  statements, and indentation (2 spaces) defines block nesting without colons.

</details>

---

## 3. Variables and Types

Declare with `define ... as` (untyped, type inferred) or `define <name>: <Type> as` (explicitly typed):

```meme
define count as 10
define name as "Ada"
define price as 9.99
define flag as true
define items as [1, 2, 3]
define list typed_empty as empty List<Int>      # explicit type on an empty list
define n: Int as 42                              # explicitly typed
```

Mutate an existing variable with `set <name> to <expr>` — always `set ... to`, never `set ... as`:

<!-- meme:fragment -->
```meme
set count to count + 1
```

Compound assignment statements on `Int` or `Float` variables:

<!-- meme:fragment -->
```meme
add 5 to count              # count += 5
subtract 2 from count       # count -= 2
multiply count by 3         # count *= 3
divide count by 2           # count /= 2
```

> **Native note:** all four compound assignments (`add`, `subtract`, `multiply`,
> `divide ... by`) are supported by the native compiler. When the target is a
> `List<T>`, `add <expr> to <list>` appends instead of adding numerically.

Every value resolves to one of these types:

| Type | Literal example |
|---|---|
| `Int` (64-bit) | `42` |
| `Float` | `9.99` |
| `Bool` | `true` / `false` |
| `String` | `"hello"` |
| `List<Int>` / `List<Float>` / `List<String>` / `List<Bool>` | `[1, 2, 3]` |
| `Set<T>` / `Map<K, V>` | see sections 11k / 11 |
| `Optional<T>` (scalar, record, collection) | `nothing` / `optional 42` |

**Type inference rules:**
- Untyped `define` infers from the literal or expression (`0` → `Int`, `9.99` →
  `Float`, `"..."` → `String`, `[1, 2, 3]` → `List<Int>`), and from the declared
  return type of a function call.
- Empty collections need explicit type parameters (`empty List<T>`,
  `empty Map<K, V>`, `empty set of <T>`).
- User input needs an explicit target type
  (`read <Int|Float|Bool|String> with prompt "..."`).
- Types are checked statically before anything runs — a type mismatch is a compile
  error, not a runtime surprise:

```text
$ ./memelang check bad.meme
bad.meme: line 1: type mismatch: variable n declared as Int but initialized with String
$ echo $?
1
```

---

## 4. Expressions and Operators

<!-- meme:fragment -->
```meme
define total as a + b - c * d          # arithmetic: + - * / %
define even as n % 2 == 0              # comparisons: == != < <= > >=
define both as a > 0 and b > 0         # logic: and or
define negated as not flag             # unary: - not
```

Printing:

<!-- meme:fragment -->
```meme
print "Hello, World!"
print total
print "Score: ", score                  # multiple values, space-separated
print error "fatal: bad config"         # this line goes to stderr
```

Reading input:

<!-- meme:check-only -->
```meme
define answer: Float as read Float with prompt "Pick a number? "
define name: String as read String with prompt "Your name? "
define age: Int as read Int with prompt "Your age? "
```

The prompt string is shown to the user by default when running with the
**Python toolchain** (or suppressed when `MEME_QUIET_PROMPTS=1` is set in the
environment). With the **native compiler**, input is read silently — the
prompt text is accepted but not displayed today. Either way the value comes
back typed as requested. `define x from user "..."` is the conversational
equivalent (**Python toolchain only**).

> **Native note:** on two `Int`s, both `/` and explicit `//` perform truncating
> integer division (`7 / 2 == 3`, `7 // 2 == 3`, `-7 // 2 == -3`) and `%` is
> Euclidean modulo, consistently across all six reference targets and the native
> compiler. `//` requires `Int` operands and rejects `Float` statically.

---

## 5. Control Flow

**`if` / `else if` / `else`** — indentation is the block:

<!-- meme:fragment -->
```meme
if score >= 90:
    print "A"
else if score >= 80:
    print "B"
else:
    print "keep trying"
```

**Counted loop** — **both ends are inclusive**:

```meme
for i from 1 to 20:          # i = 1, 2, ..., 20 (not 19!)
    print i
```

**For-each loop** — must be two words `for each`; single-word `foreach` is
**Python toolchain only**:

<!-- meme:fragment -->
```meme
for each n in numbers:
    print n

# Loop with 0-based index (canonical form: `for each index <i> item <x> in <col>:`
# or shorthand `for each <i>, <x> in <col>:`):
for each index i item n in numbers:
    print i, n
```

`for each` iterates directly over any collection expression without requiring an
intermediate variable binding:

- Record-field chains: `for each d in t.deps:`
- Function call results: `for each item in get_items():`
- Nested indexing expressions: `for each cell in grid[0]:`

**While loop:**

<!-- meme:fragment -->
```meme
while digit_buffer > 0:
    define extracted_digit as digit_buffer % 10
    set digit_buffer to digit_buffer / 10
```

**Loop control (`break` / `continue`):**

<!-- meme:fragment -->
```meme
for each n in numbers:
    if n < 0:
        continue
    if n > 100:
        break
    print n
```

- `break` immediately exits the innermost enclosing loop; `continue` skips to the
  next iteration.
- **Scope boundary rule:** `break` and `continue` are statically rejected outside
  a loop body. A `function` definition establishes its own scope boundary, so
  `break`/`continue` inside a function body must be enclosed by a loop *inside
  that function*.

**Match / Switch statements** (native):

<!-- meme:fragment -->
```meme
match status_code:
    when 200:
        print "Success"
    when 404:
        print "Not Found"
    otherwise:
        print "Other"
```

- Target expression must be a scalar (`Int`, `String`, or `Bool`); case labels
  must be literals of the same type; duplicates are rejected; no fallthrough;
  `otherwise:` is optional.

---

## 6. Lists

<!-- meme:fragment -->
```meme
define xs: List<Int> as [3, 1, 2]
define ys: List<Int> as empty List<Int>    # explicit type on an empty list
add 100 to xs                              # append
append 100 to xs                           # append (synonym)
set xs[0] to 9                             # 0-based element mutation
print xs[0]                                # 0-based index
print length of xs
remove last item from xs                   # pop the final element
```

**Sorting and filtering** (native):

<!-- meme:fragment -->
```meme
sort numbers ascending                     # in-place
sort numbers descending
filter numbers where item >= 50            # in-place only!
# copy-sort idiom:
define sorted_copy: List<Int> as numbers   # copy first
sort sorted_copy ascending                 # then sort the copy
```

Both `sort <list> ascending|descending` and `filter <list> where ...` are
supported natively. (The single-line `sort A into B` copy-sort phrasing is
**Python toolchain only**.)

**Indexing policy:**
- 0-based bracket indexing only: `numbers[0]`, `sorted[length of sorted - 1]`.
- **Bounds checking & negative literal indices:** out-of-range list reads and
  writes fail deterministically with `Error: list index out of range` and exit 1
  in both the native compiler and the Python toolchain. Negative literal indices
  (`numbers[-1]`, `slice s from -1 to 2`, `char at -1 of s`, `argument -1`,
  `set numbers[-1] to 0`, `remove item -1 from numbers`) are rejected statically
  at check time in both the Python toolchain and the native compiler. Negative
  keys on `Map<Int, V>` remain allowed.
- English positional indexing (`numbers item 1`, `item last`) is
  **Python toolchain only** (1-based when spoken).

**Length:**

<!-- meme:fragment -->
```meme
for k from 1 to length of numbers:
    ...
# For strings, include the word `string`:
define n as length of string identifier
```

---

## 7. Strings

<!-- meme:fragment -->
```meme
define s as "Hello World"
define c as char at 0 of s                 # 0-based single-char String (fails exit 1 if out of range)
define part as slice s from 0 to 5         # 0-based [from, to)
define n as length of string s             # `length of string <expr>` required in canonical voice
define ok as s contains "World"            # case-sensitive substring test
define pos as index of "World" in s        # 0-based first index, or -1 when absent
define cleaned as trim raw_line            # strip ASCII whitespace from both ends
define parts: List<String> as split s by " "       # split on non-empty separator
define joined as join parts with "|"       # join List<String> with separator
define label as text of 42                 # format Int -> String (plain decimal)
if filepath ends with ".json":             # case-insensitive suffix test
    ...
if s starts with "user_":                  # case-sensitive prefix test
    ...
define up as upper cleaned
define lo as lower cleaned
define patched as replace "foo" with "bar" in lo
define qty: Int as integer value of "42"   # parse String -> Int
```

### String Verb Semantics (identical across all six reference targets)

- **Byte / ASCII code-unit indexing:** `length of string`, `slice ... from ... to ...`,
  `char at <index> of <target>`, and `index of <sub-expr> in <target>` operate on
  0-based byte positions. (TypeScript operates on UTF-16 code units; for ASCII
  parity all six targets produce identical outputs.)
- **`contains`** is case-sensitive; **`starts with`** is case-sensitive and
  **`ends with`** is case-insensitive for backward compatibility with
  file-extension checks (all native).
- **`replace <old> with <new> in <target>`** (native): replaces all
  non-overlapping occurrences; an empty `<old>` returns `<target>` unchanged.
- **`upper` / `lower`** (native): return an uppercased / lowercased copy.
- **`trim`** (native): strips leading and trailing ASCII whitespace (`' '`,
  `'\t'`, `'\n'`, `'\r'`, `'\v'`, `'\f'`).
- **`split <target> by <separator>`**: splits around every occurrence of a
  non-empty separator → `List<String>`. An empty literal separator is rejected
  statically; a dynamic empty separator at runtime prints
  `Error: empty separator in split` and exits 1.
- **`join <items> with <separator>`**: joins a `List<String>` with `<separator>`
  between adjacent elements → `String`.
- **`index of <substring> in <target>`**: 0-based `Int` index of the first
  occurrence, or `-1` when absent.
- **`char at <index> of <target>`**: out-of-range prints
  `Error: string index <index> out of range` and exits 1.
- **`text of <int-expr>`** (native): formats an `Int` to its plain decimal
  `String`. (Synonyms `string of`, `text from`, `string from` — Python
  toolchain.)
- **`integer value of <string-expr>`** (native): parses a signed 64-bit decimal
  integer after trimming ASCII whitespace; invalid text prints
  `Error parsing integer: <original>` and exits 1 (synonym `integer of` in the
  Python toolchain).
- **`number of <string-expr>` / `character of <int-expr>`** (native): Unicode
  codepoint / ASCII byte value of the first character / the character for a
  codepoint. ASCII 32..126 round-trip parity is guaranteed across all backends.
- **`sha256 of <string-expr>`** (native): 64-character lowercase hex digest of
  the UTF-8 bytes; byte-identical across all six targets.
- **Character predicates:** `is letter`, `is digit`, `is upper`, and `is lower`
  are all supported natively. All use ASCII-only byte semantics; a non-1-length
  operand is `false`; non-ASCII letters (`é`, `ñ`) are `false` by design.

---

## 8. Functions

Canonical voice — every parameter carries an explicit `: <Type>` annotation:

```meme
function withdraw(balance: Float, amount: Float) -> Float:
    if amount <= balance:
        return balance - amount
    else:
        return balance - amount - 10.0

# Call from top-level code (do not define main()):
define result2: Float as withdraw(100.0, 30.0)
print result2
```

(A function defined `-> Float` is called with `withdraw(100.0, 30.0)` in canonical
voice; the `withdraw from 100, 30` phrasing is conversational — **Python
toolchain only**.)

- A function has **one static return type**. If one branch returns a number and
  another returns an error string, write the error branch as a failure:

<!-- meme:module=wg_load_file.meme -->
```meme
function loadFile(filepath: String) -> List<Float>:
    if filepath ends with ".json":
        define list fromFile as read json file filepath as List<Float>
        return fromFile
    else:
        fail with "Wrong File Type"
```

`fail with "<message>"` prints the message to stdout and **exits with status
code 1** — it counts as a diverging/returning branch, so the static verifier
stays happy. Both `fail with` and `read json file ... as List<Float>` are
supported natively (as is `print error "..."` + `exit with code 1`). Note that
the older `read JSON number list from <path>` phrasing is **Python toolchain
only**.

To exit immediately with an arbitrary integer status code (without printing):

<!-- meme:fragment -->
```meme
if errors > 0:
    exit with code 2
```

Exit codes use C `exit()` unsigned-byte truncation (`code & 0xFF`) across all
reference targets, so values outside `0..255` wrap deterministically (`-1` →
`255`, `256` → `0`, `258` → `2`). `exit with code` counts as a diverging return
path in the static verifier.

**Calling functions as statements (`call`):** to invoke a function for its side
effects, use the `call` statement — the return value, if any, is discarded:

```meme
function log_message(msg: String) -> Void:
    print "[LOG]", msg

call log_message("system initialized")
```

### Mutual Recursion and Forward References

Functions support **forward references** and **mutual recursion** — a function
can call another function defined later in the same file (or imported module)
without forward-declaration boilerplate:

<!-- meme:module=wg_mutual_rec.meme -->
```meme
function is_even(n: Int) -> Bool:
    if n == 0:
        return true
    return is_odd(n - 1)

function is_odd(n: Int) -> Bool:
    if n == 0:
        return false
    return is_even(n - 1)
```

Verification resolves top-level function signatures in a first pass before
checking bodies in a second pass, and the C backends emit forward declarations
automatically.

---

## 9. Writing Unambiguous English

The compiler refuses to guess. In the **Python toolchain**, if a sentence has
two readings it halts (exit code 2) with numbered candidates and locks nothing —
you resolve once with `--resolve ID=OPT` and the choice is locked into
`build.lock` forever (see the Appendix for that workflow; the native compiler
has no resolver, so it rejects such programs outright).

**Habits that keep programs unambiguous (both voices):**

1. **Name the target of mutations.** Write `sort array ascending`, not bare
   `sort from 1 to 10`.
2. **Declare before you sort into.** `define sorted as empty` *before*
   `sort unsorted into sorted ascending`.
3. **Bound your randomness.** `10 random integers between 1 and 100`, not
   `10.random numbers`.
4. **One statement per line.** Each line should read as a single command.
5. **Prefer the verbs** (`sort`, `clamp`, `filter`, `add ... to`, `set ... item ... to`)
   over improvised phrasing — the verifier knows the verbs.
6. **Reuse variable names consistently.** The compiler auto-heals small typos, but
   don't rely on it.
7. **Avoid naming functions after statement keywords** (`add`, `remove`,
   `print`, ...). The native compiler currently refuses such programs with an
   "opaque" construct error; a function named `square` is fine, one named `add`
   is not.

---

## 10. Determinism and Lockfiles (Python toolchain)

Compiling with `meme compile` writes `build.lock` in the current working
directory by default (or to a custom path via `--lockfile <path>`): a SHA-256 of
the source plus the fully-resolved IR plus the **Canonical Structured English**
decompilation of your program. Rebuilds read the lockfile — **zero LLM calls,
zero latency** — so the same source always produces the same output, even if it
was originally dictated to an LLM.

```bash
uv run meme explain my_program.meme      # canonical English + lock status
uv run meme check my_program.meme        # verify without compiling
cat build.lock                           # the locked IR and canonical form
```

If you edit the `.meme` file, the SHA changes and the compiler re-synthesizes on
the next compile, then re-locks. The native compiler has no lockfiles — it is
already fully deterministic end to end.

---

## 11. Records and Maps

Memelang supports typed user-defined records (structs) and key-value maps
(dictionaries) for modeling structured data, domain entities, and API contracts.

### Records (Structs)

Define a record type with typed fields:

<!-- meme:module=wg_user_record.meme -->
```meme
record User:
    id: Int
    name: String
    email: String
    is_active: Bool
```

Records can contain scalar fields (`Int`, `Float`, `Bool`, `String`), collection
fields (`List<T>`, `Map<K, V>`, `Set<T>`), and `Optional<T>` fields. Records may
also be directly recursive via `Optional<Record>` indirection (e.g.
`parent: Optional<Node>`), or indirectly through collections (`children:
List<Node>`). Across all six reference targets, recursive records use safe
pointer/heap indirection preventing infinite struct size.

> **Empty collections as general expressions:** `empty List<T>`, `empty Set<T>`
> (or `empty set of <T>`), and `empty Map<K, V>` are general expressions — they
> parse and evaluate anywhere an expression is expected, including record
> literal field initializers, function call arguments, list literals, return
> statements, and comparison expressions.

Construct a record with `RecordName(field1=val1, field2=val2)`:

<!-- meme:fragment -->
```meme
define admin as User(id=1, name="Alice", email="alice@corp.internal", is_active=true)
```

Access fields with dot notation; mutate them with `set <target>.<field> to`:

<!-- meme:fragment -->
```meme
print admin.name, admin.email
set admin.is_active to false
```

Record types work as function parameters and return types:

<!-- meme:fragment -->
```meme
record AuthResponse:
    success: Bool
    user: User

function authenticate(user_id: Int, username: String) -> AuthResponse:
    define u as User(id=user_id, name=username, email="user@corp.internal", is_active=true)
    return AuthResponse(success=true, user=u)
```

### Maps (Lookup Tables / Dictionaries)

Maps associate keys of a static type with values of a static type:

```meme
define user_roles as {"alice": "admin", "bob": "editor"}
define user_scores as empty Map<String, Int>

set user_roles["charlie"] to "viewer"
set user_scores["alice"] to 100

define role as user_roles["alice"]
define guest_role as user_roles["nobody"] default "guest"

if user_roles has key "alice":
    print "Found alice"

for each k in user_roles:                  # sorted deterministic key order
    print k, user_roles[k]
```

Maps (`Map<K, V>`), map literals, `empty Map<K, V>`, key lookup/defaults,
`has key`, insertion, and sorted-key iteration are all supported natively and
across all six reference targets with deterministic output formatting.

---

## 11b. File I/O

Core file I/O, in canonical voice:

```meme
define path: String as "notes.txt"

if not (file exists path):
    write file path with "Header\n"

define contents as read string from file path
print contents
```

- **`write file <path> with <string-expr>`** — overwrites `<path>` cleanly via
  an atomic temp file with `O_NOFOLLOW`, refusing symlink destinations
  (creating `<path>` if missing). Both operands must be `String`.
- **`read string from file <path>`** — reads the entire UTF-8 text of `<path>`.
  Missing file: prints `Error reading file: <path>` and exits 1 — unless you use
  the null-safe form (section 11j).
- **`file exists <path>`** — returns `Bool`. Never raises a runtime error.

> **Native note:** `write file`, `read string from file`, `file exists`,
> `delete file`, `append ... to file`, `copy file`, `move file`, `rename file`,
> `create directory`, `list files in`, and `read lines from file` are all
> supported natively. All writes (`write file`, `write ... as json`, `append`,
> `copy`, `move`, and `rename`) write atomically via temporary files with
> `O_NOFOLLOW` and refuse symlink targets. Programs run in your current
> directory with the native driver, so relative paths behave as expected.

### File Management (11b.1)

<!-- meme:check-only -->
```meme
copy file "raw/card.jpg" to "photos/card.jpg"
move file "old.csv" to "archive.csv"
rename file "draft.txt" to "final.txt"
delete file "temp.txt"
create directory "photos/2026"
define names: List<String> as list files in "photos"
```

- **`copy file <src> to <dst>`** — copies, overwriting an existing destination;
  requires existing parent directories (does not auto-create parents). Missing source: `Error copying file: <src>`, exit 1.
- **`move file <src> to <dst>`** — moves (overwrites destination; handles relocation across directories). Missing source: `Error moving file: <src>`, exit 1.
- **`rename file <path> to <new-name>`** — renames within the same directory; `<new-name>` must be a bare filename without `/` or `\` (`move file` handles relocation).
- **`delete file <path>`** — removes the file. Missing file: `Error deleting file: <path>`, exit 1.
- **`create directory <path>`** — recursive, idempotent (`mkdir -p` semantics).
- **`list files in <path>`** — `List<String>` of entry names, **sorted
  lexicographically**. Invalid path: `Error listing directory: <path>`, exit 1.

### Safe Conversion & Character Checks (11b.2)

<!-- meme:fragment -->
```meme
define qty: Int as integer value of text or else 0
if is digit first_char:
    print "numeric"
```

- **`integer value of <s> or else <d>`** — safe parse: the parsed `Int`, or
  `<d>` when `<s>` is not valid integer text. The default is **lazy** —
  evaluated only when parsing fails.
- **`is digit <c>`** — true when `<c>` is a single character `0`-`9`.

### List and Set Removal (11b.3)

- **`remove item <index> from <list-var>`** — removes the element at `<index>`
  in place (native).
- **`remove last item from <list-var>`** — removes the final element (native).
- **`remove <value> from set <set-var>`** — set removal (native; no-op if
  absent).

### Line-by-Line File Reading (11b.4)

<!-- meme:check-only -->
```meme
define lines: List<String> as read lines from file "cards.csv"
for each line in lines:
    print line
```

- **`read lines from file <path>`** — `List<String>` of the lines of `<path>`
  without newline characters; `"a\nb\n"` and `"a\nb"` both yield `["a", "b"]`;
  an empty file returns `[]`. Splits strictly on `\n` (on CRLF files, `\r` is
  preserved — use `trim`). Missing file: `Error reading file: <path>`, exit 1.

### Expression Statements (11b.5)

```meme
function greet(name: String) -> Void:
    print "Hello", name

call greet("world")
```

- **`call <function-name>(<args>)`** — invokes the function as a statement;
  the return value is discarded. The target function must exist with matching
  parameter count and types.

### Character Predicates (11b.6)

<!-- meme:fragment -->
```meme
if is letter c:
    print "Alphabetic character"
```

- **`is letter <c>` / `is upper <c>` / `is lower <c>` / `is digit <c>`** —
  ASCII classification (all four supported natively).
- All take a `String`; length other than 1 evaluates to `false`; ASCII-only byte
  semantics so non-ASCII letters evaluate to `false` by design.

### Command-Line Arguments (`argv`)

```meme
define argc: Int as argument count
if argc > 1:
    define subcommand: String as argument 1
    print "Running:", subcommand
else:
    print "No arguments provided"
```

- **`argument count`** — `Int` equal to `argc` **including the program name** at
  index `0`: no user arguments → `1`; `K` user arguments → `1 + K`.
- **`argument <n>`** — `String` at index `<n>`. User arguments are **1-based**
  (`argument 0` is the program path/name). Out of range: prints
  `Error: argument index <n> out of range` and exits 1. Negative literal indices
  are rejected statically.
- **Forwarding arguments:** with the native driver, everything after the source
  file is forwarded as argv: `./memelang run app.meme hello world`. With the
  Python toolchain, use `--`:
  ```bash
  uv run meme run app.meme --target python -- hello world
  ```

### Standard Error Output (11b.7)

<!-- meme:fragment -->
```meme
print error "fatal: configuration file not found"
print error "failed at index:", idx, "with code:", err_code
```

- **`print error <expr1>, <expr2>, ...`** — joins expressions with a space and
  prints to `stderr` with a trailing newline; formatting identical to `print`.
- While `fail with <msg>` also halts with an error message (to stdout for
  backward compatibility), `print error` is the preferred mechanism for stderr
  diagnostics.

---

## 11c. Optional Values (Optional<T>)

Memelang uses `Optional<T>` as its deterministic null-safety and error-channel
model. `Optional<T>` is a value of type `T` that may either be present or absent
(`nothing`).

```meme
# Declaration & initialization
define opt_val: Optional<Int> as nothing
define wrapped: Optional<Int> as optional 42

# Checking presence
if opt_val is nothing:
    print "Value is absent"

if wrapped is not nothing:
    print "Value is present"

# Safe unwrap with fallback (short-circuiting)
define fallback: Int as value of opt_val or else 100
print fallback   # prints 100

# Strict unwrap (fails exit 1 if absent)
define unwrapped: Int as value of wrapped
print unwrapped  # prints 42
```

### Static Rules & Parity Semantics
- **Strict typing (null safety):** `Optional<T>` is NOT assignable where `T` is
  expected and vice-versa. You cannot access the inner value without unwrapping
  (`value of x` or `value of x or else <default>`).
- **No nested optionals:** `Optional<Optional<T>>` is statically rejected.
- **No `Optional<Void>`:** declaring `Optional<Void>` or untyped
  `define x as nothing` is statically rejected.
- **Functions:** functions may return `Optional<T>`; `return nothing` is legal
  only in functions declaring `-> Optional<T>`.
- **Short-circuiting fallback:** in `value of x or else <expr>`, `<expr>` is
  evaluated **only** when `x` is absent — present values never execute the
  fallback (no unwanted side effects, no division by zero in the fallback).
- **Strict unwrap failure:** `value of x` on an absent optional prints
  `Unwrap failed: Optional value is nothing` and exits 1.

---

## 11d. Modules and Imports (use <module>)

Multi-file program decomposition via `use <module>`:

<!-- meme:fragment -->
```meme
# math_ops.meme
function square(n: Int) -> Int:
    return n * n

# geometry.meme
use math_ops

record Point:
    x: Int
    y: Int

function make_point(x: Int, y: Int) -> Point:
    return Point(x=x, y=y)

function distance_squared(p: Point) -> Int:
    return square(p.x) + square(p.y)

# main.meme
use geometry

define p: Point as make_point(3, 4)
define dist: Int as distance_squared(p)
print dist
```

```bash
./memelang run main.meme     # modules resolve automatically
```

### Static Rules & Parity Semantics
- **Surface syntax:** `use <module>` must be a top-level statement. The specifier
  is a bare identifier (no quotes, no `.meme` extension); the compiler resolves
  `<module>.meme`.
- **Resolution:** modules resolve relative to the directory containing the
  importing file. Both sibling imports (`use helpers`) and parent-relative
  specifiers (`use ../common_lib`) are supported natively and in the Python
  toolchain; symlink segments in module paths are rejected.
- **Importable items:** only top-level `function` declarations, `record`
  definitions, and nested `use` statements are permitted inside modules. Modules
  cannot contain top-level executable statements
  (`Module <name> may only contain functions, records, and use statements`).
- **Flat namespace & hard collisions:** imported symbols enter the importing
  file's flat namespace; collisions halt with a clear error (no silent shadowing).
- **No re-export:** imports are strictly non-transitive — if `B` imports `A`,
  a file `C` importing `B` does not gain `A`'s symbols. (`C` must `use A`
  itself to name `A`'s symbols directly; `A`'s functions called *inside* `B`
  still work.)
- **Cycle detection:** circular imports (`A -> B -> A`) are detected at
  compile time with the full cycle path.
- **Deterministic topological codegen:** imported definitions are topologically
  sorted (dependencies first) and concatenated before the root program's items.
- **Transitive lockfile hashing (Python toolchain):** lockfiles record SHA-256
  hashes of the root file and all transitively imported modules.

---

## 11e. Assert Statements (assert)

Runtime assertions for invariant checking:

```meme
define x: Int as 5
assert x == 5
assert x > 0
print "assertion passed"
```

### Static Rules & Parity Semantics
- **Syntax:** `assert <expr>` — `<expr>` must statically type-check to `Bool`.
- **Failure:** writes `ASSERT FAILED line <lineno>: <expr>` to `stderr` and
  terminates with status code 1 across all six reference targets.
- **Success:** no output, no runtime overhead.

---

## 11f. Test Blocks and Test Runner (test, meme test) — Python toolchain only

```meme
function double(n: Int) -> Int:
    return n * 2

test double_test:
    define ans: Int as double(4)
    assert ans == 8
```

- **Surface syntax:** `test <identifier>:` declares an isolated top-level test
  block. Test blocks are not executed during normal program runs.
- **Dedicated test runner:**

  ```bash
  uv run meme test [PATH] [--target python|rust|cpp|go|c|ts]
  ```

  Discovers `.meme` files in `PATH` (or `tests/` by default), compiles them, and
  runs each test block in an isolated process. Reports
  `PASS <file>::<name>` / `FAIL <file>::<name> (line <N>)` and
  `Ran N cases, M failed`; exit 0 when all pass, 1 otherwise.
- Natively, verify logic with `assert` statements at the bottom of your program
  (they are part of the run) — see the Tutorial's final step.

---

## 11g. Float Formatting (format ... with N decimals)

Deterministic floating-point precision formatting:

```meme
define pi: Float as 3.1415926
define formatted: String as format pi with 2 decimals
print formatted
```

### Static Rules & Parity Semantics
- **Syntax:** `format <expr> with <N> decimals` — a `Float` expression and an
  integer `<N>`; returns a `String`.
- **Int to Float conversion:** `float of <int-expr>` converts an `Int` to
  `Float` (exact for |x| < 2^53), enabling `format float of cents with 2 decimals`
  (supported natively).
- **Cross-target parity:** standardized half-away-from-zero rounding across all
  six reference targets.

---

## 11h. JSON Record Serialization and Deserialization

Strongly-typed JSON serialization for user records:

```meme
record ServerConfig:
    host: String
    port: Int

define cfg: ServerConfig as ServerConfig(host="localhost", port=8080)
write cfg as json to file "config.json"
define loaded: Optional<ServerConfig> as read json record ServerConfig from file "config.json" or else nothing
if loaded is not nothing:
    define c: ServerConfig as value of loaded
    print c.host, c.port
```

### Static Rules & Parity Semantics
- **Reading single record:** `read json record <RecordType> from file <path> or
  else nothing` → `Optional<RecordType>`. Missing path, invalid JSON, or schema
  mismatch safely returns `nothing`.
- **Reading record list:** `read json records <RecordType> from file <path> or
  else nothing` → `Optional<List<RecordType>>`.
- **Writing:** `write <record-expr> as json to file <path>` and
  `write <list-of-records> as json to file <path>` (both native).
- **Reading primitive lists:** `read json file <path> as List<Int|Float|String|Bool>`
  (with optional `or else nothing` / `or else <default>` — native).
- **Field mappings:** primitives, collection fields, nested records, optional
  records, and collections of records, with proper escaping and recursive
  composition across all six reference targets.
- **Recursive records in JSON:** records like
  `record Node: name: String, parent: Optional<Node>, children: List<Node>`
  round-trip through JSON.

---

## 11i. System Clock and Environment Variables

```meme
define now: Int as current epoch seconds
assert now > 1700000000

define env_port: Optional<String> as environment variable "APP_PORT"
define port: String as value of env_port or else "3000"
print port
```

- **`current epoch seconds`** — `Int` POSIX epoch timestamp (seconds since
  1970-01-01T00:00:00Z UTC; native).
- **`environment variable <name-expr>`** — `Optional<String>`; `optional <val>`
  if set, `nothing` if unset (native).
- **`set environment variable <name> to <value>`** — mutates the process
  environment in place so subsequent `environment variable` lookups and child
  processes observe the new value (section 11m).

---

## 11j. Optional File Readers

Null-safe file reading returning `Optional<T>` — no panic on missing files:

```meme
define content: Optional<String> as read string from file "missing.txt" or else nothing
if content is nothing:
    print "missing file handled"

define lines: Optional<List<String>> as read lines from file "missing.txt" or else nothing
if lines is nothing:
    print "missing lines handled"
```

### Static Rules & Parity Semantics
- **String reader:** `read string from file <path> or else nothing` →
  `Optional<String>` — `optional <content>` if readable, `nothing` otherwise,
  without terminating. Also supports a direct fallback:
  `read string from file <path> or else "default"` (**lazy** — the default is
  evaluated only when absent).
- **Lines reader:** `read lines from file <path> or else nothing` →
  `Optional<List<String>>` (native; also supports `or else <default>`).

---

## 11k. Sets (Set<T>)

First-class generic sets with deterministic sorted iteration order:

```meme
define fruits: Set<String> as empty set of String
add "banana" to set fruits
add "apple" to set fruits
add "apple" to set fruits
print length of fruits
if fruits contains "apple":
    print "has apple"
remove "apple" from set fruits
for each item in fruits:                # always sorted order
    print item
```

### Static Rules & Parity Semantics
- **Declaration:** `define <name> as empty set of <T>`,
  `define <name>: Set<T> as empty Set<T>`, or set literals such as `{5, 1, 5}`
  (supported across all six reference targets and the native compiler; `{}`
  remains rejected because its type cannot be inferred).
- **Operations:** `add <expr> to set <name>` (idempotent);
  `remove <expr> from set <name>` (no-op if absent, native);
  `<name> contains <expr>` (structural equality for records);
  `length of <name>`.
- **Deterministic sorted iteration:** sets always visit elements in sorted order
  (numeric for numbers, lexicographic byte order for strings, field-order for
  records) across all six reference targets and the native compiler.

---

## 11l. Two-Dimensional Lists (List<List<T>>)

<!-- meme:skip-native reason="nested 2D indexed assignment (set grid[1][0] to 9)" -->
```meme
define grid: List<List<Int>> as [[1, 2], [3, 4]]
print grid[0][1]
set grid[1][0] to 9
print grid[1][0]
for each row in grid:
    print length of row
```

### Static Rules & Parity Semantics
- **Literals & types:** nested list literals type-check as `List<List<T>>`;
  empty nested lists via `empty List<List<T>>`. Jagged rows are fully supported.
- **Indexing & mutation:** `g[i][j]` (0-based, native), `set g[i][j] to <val>` (Python toolchain only — natively assign to a row variable and `set g[i] to row`).
- **Bounds checking:** out-of-bounds indexing prints
  `Error: list index out of range` and exits 1 in both the native compiler and
  the Python toolchain. Negative literal indices are rejected statically at
  check time in both the Python toolchain and the native compiler.
- **Iteration:** `for each row in grid:`.

---

## 11m. Subprocess Execution and Process Control

Spawn external commands safely without shell injection, inspect and change the
working directory, update environment variables, and read EOF-aware lines from
stdin:

```meme
define res_opt: Optional<ProcessResult> as run command ["printf", "%s", "ok"]
if res_opt is not nothing:
    define res: ProcessResult as value of res_opt
    print res.exit_code, res.stdout, res.stderr

define rc_opt: Optional<Int> as run interactive ["true"]
print rc_opt or else -1

define cwd: String as current directory
if try change directory "/tmp":
    change directory cwd

set environment variable "MEME_APP_MODE" to "prod"
define line_opt: Optional<String> as read line or else nothing
```

### Built-in `ProcessResult` Record
- `ProcessResult` has fields `exit_code: Int`, `stdout: String`, `stderr: String`.
- Always available without declaration; redefining `record ProcessResult:` is
  rejected statically (`cannot redefine built-in record ProcessResult`).

### Static Rules & Parity Semantics
- **`run command <argv>`** (`List<String>` → `Optional<ProcessResult>`):
  executes `argv[0]` directly with no shell invocation (`execvp` / `spawn`,
  redirecting child stdin to `/dev/null`). Returns `nothing` if `argv` is empty,
  `argv[0]` is empty, any argument contains an interior NUL byte, or spawning
  fails (`ENOENT`, `EACCES`, etc.). Spawned processes with non-zero exit codes
  still return `optional ProcessResult(...)`; signal terminations normalize to
  `128 + signal`.
- **`run interactive <argv>`** (`List<String>` → `Optional<Int>`): executes
  `argv` directly while inheriting parent stdin, stdout, and stderr. Returns
  `nothing` on empty/unspawnable `argv`, or `optional <exit_code>` (`128 + signal`
  on signal termination).
- **`current directory`** (→ `String`): returns the process's real OS working
  directory (`getcwd`), or exits 1 with `Error getting current directory`.
- **`change directory <path>`** (statement): trims `<path>`, calls `chdir`, and
  exits 1 with `Error changing directory: <path>` on failure.
- **`try change directory <path>`** (→ `Bool`): trims `<path>`, calls `chdir`,
  and returns `true` on success or `false` on failure without exiting.
- **`set environment variable <name> to <value>`** (statement): rejects empty
  `<name>`, `'='`, or interior NUL bytes with exit 1 and
  `Error setting environment variable: <name>`. Updates the process environment
  in place for subsequent lookups and child processes. **C-target note:** the
  native toolchain represents `String` as a NUL-terminated C string, so a value
  containing an embedded NUL (e.g. `character of 0`) truncates at string
  construction instead of being rejected here; the Python toolchain targets
  reject it with exit 1 as documented. Avoid NUL bytes in environment values
  when the C target is in play.
- **`read line or else nothing`** (→ `Optional<String>`) and
  **`read line or else <default>`** (→ `String`): reads one line from stdin
  without over-buffering ahead of `run interactive`. A blank line (`"\n"` or
  `"\r\n"`) returns `optional ""` / `""`; immediate EOF returns `nothing` or
  lazily evaluates `<default>`.

---

## 11n. Terminal Control, Key Input & Timing

Build interactive terminal UIs, progress displays, and bounded polling loops
using raw TTY mode, terminal dimensions, canonical key decoding, non-newline
flushed output, and `EINTR`-safe millisecond sleep:

```meme
define tty: Bool as is terminal
define sz: TerminalSize as terminal size or else TerminalSize(rows=24, cols=80)
print "size:", sz.rows, sz.cols

enter raw mode
print without newline "progress:", 1, "/", 2
print ""
sleep 25 milliseconds
define key: String as read key within 50 milliseconds or else "none"
print "key:", key
exit raw mode
```

### Built-in `TerminalSize` Record
- `TerminalSize` has fields `rows: Int`, `cols: Int`.
- Always available without declaration (including `Optional<TerminalSize>`,
  `List<TerminalSize>`, `Map<String, TerminalSize>`, record fields, and
  function parameters/returns).
- Redefining `record TerminalSize:` is rejected statically with
  `cannot redefine built-in record TerminalSize`.
- Backends emit `TerminalSize` lazily only when `TerminalSize` or
  `terminal size` is referenced in the program.

### Static Rules & Parity Semantics
- **`enter raw mode`** (statement): safe, idempotent no-op when stdin (`fd 0`)
  is not a TTY. On first activation saves the original POSIX `termios` state,
  disables `BRKINT | ICRNL | INPCK | ISTRIP | IXON` and
  `ECHO | ICANON | IEXTEN | ISIG`, enables `CS8`, sets `VMIN = 1`, `VTIME = 0`,
  and leaves `c_oflag` untouched so `OPOST`/`ONLCR` remain active (preventing
  staircased error or `print` output). Registers an automatic exit-restore
  hook (`atexit` in C/C++/Python/Rust, exit-wrapped `os.Exit` + return restore
  in Go, `process.on("exit", ...)` in Node/TS) so `fail with`, `exit with code`,
  assertions, and runtime errors never leave the terminal stuck in raw mode.
  Automatic exit restoration runs on normal exit, `exit with code`, `fail with`,
  assertions, and runtime errors/panics (`atexit`/terminate/`defer`/
  `process.on("exit")`); uncatchable kills (`SIGKILL`) and external termination
  signals (`SIGTERM`/`SIGHUP`) do not run exit hooks.
  The Node.js/TypeScript backend delegates `enter raw mode` and `exit raw mode`
  to `process.stdin.setRawMode(true/false)` (libuv) with `process.on("exit", ...)`
  restoration rather than calling POSIX `tcsetattr(..., TCSAFLUSH, ...)` directly.
- **`exit raw mode`** (statement): safe, idempotent no-op when raw mode is not
  active; otherwise restores the saved `termios` via `TCSAFLUSH` and clears the
  active flag.
- **`is terminal`** (→ `Bool`): returns `true` iff **both** stdin and stdout are
  interactive TTYs (`isatty(0) && isatty(1)`).
- **`terminal size`** (→ `Optional<TerminalSize>`): queries `TIOCGWINSZ` on
  stdout first, falling back to stdin. Returns `optional TerminalSize(rows, cols)`
  iff `rows > 0` and `cols > 0`; otherwise returns `nothing`.
- **`read key`** / **`read key within <ms> milliseconds`** (`timeout_ms: Int`
  when present → `Optional<String>`): reads one key or escape sequence from
  unbuffered stdin (`fd 0`) using a monotonic deadline (`EINTR`-safe). Bare
  `read key` blocks until a byte arrives or EOF; negative `<ms>` clamps to `0`
  (instant non-blocking poll). Returns `nothing` on EOF or timeout before the
  first byte. Avoid interleaving buffered `read line` with unbuffered `read key`
  on pipes. After `ESC` (`0x1b`), polls up to `25 ms` per follow-up byte and
  caps CSI/SS3 reads at **16 bytes** after `ESC` so malformed input cannot hang
  or allocate unboundedly.
- **`print without newline <e1>, <e2>, ...`** (statement, requires at least one
  non-`Void` expression): formats each expression identically to `print`
  (single ASCII space separator), emits no trailing `\n`, and flushes stdout
  immediately. Combine with `character of 27` for plain ANSI color/control
  strings.
- **`sleep <ms> milliseconds`** (statement, `duration_ms: Int`): `<= 0` is an
  immediate no-op; positive durations sleep with `EINTR` retry across all
  targets.

### Canonical Key Names (`read key` / `read key within <ms> milliseconds`)

| Input Bytes | Returned String |
|---|---|
| `0x0d` (`\r`), `0x0a` (`\n`) | `"enter"` |
| `0x09` (`\t`) | `"tab"` |
| `0x7f`, `0x08` (`\b`) | `"backspace"` |
| `0x00` | `"ctrl+space"` |
| `0x01..0x1a` (excluding `0x08`, `0x09`, `0x0a`, `0x0d`) | `"ctrl+a"` .. `"ctrl+z"` |
| `0x1b` alone (no byte within 25 ms) | `"escape"` |
| `ESC [ A` / `ESC O A` | `"up"` |
| `ESC [ B` / `ESC O B` | `"down"` |
| `ESC [ C` / `ESC O C` | `"right"` |
| `ESC [ D` / `ESC O D` | `"left"` |
| `ESC [ H` / `ESC O H` / `ESC [ 1 ~` / `ESC [ 7 ~` | `"home"` |
| `ESC [ F` / `ESC O F` / `ESC [ 4 ~` / `ESC [ 8 ~` | `"end"` |
| `ESC [ 2 ~` | `"insert"` |
| `ESC [ 3 ~` | `"delete"` |
| `ESC [ 5 ~` | `"page_up"` |
| `ESC [ 6 ~` | `"page_down"` |
| `ESC [ Z` | `"shift+tab"` |
| `ESC O P` / `ESC [ 1 1 ~` | `"f1"` |
| `ESC O Q` / `ESC [ 1 2 ~` | `"f2"` |
| `ESC O R` / `ESC [ 1 3 ~` | `"f3"` |
| `ESC O S` / `ESC [ 1 4 ~` | `"f4"` |
| `ESC [ 1 5 ~` | `"f5"` |
| `ESC [ 1 7 ~` | `"f6"` |
| `ESC [ 1 8 ~` | `"f7"` |
| `ESC [ 1 9 ~` | `"f8"` |
| `ESC [ 2 0 ~` | `"f9"` |
| `ESC [ 2 1 ~` | `"f10"` |
| `ESC [ 2 3 ~` | `"f11"` |
| `ESC [ 2 4 ~` | `"f12"` |
| `ESC` + printable ASCII `0x20..0x7e` (including lone `ESC [` -> `"alt+["`, lone `ESC O` -> `"alt+O"`) | `"alt+<ch>"` |
| Printable ASCII `0x20..0x7e` | 1-char string (`"a"`, `" "`, `"~"`, etc.) |
| Valid UTF-8 sequence (overlongs, surrogates, `> U+10FFFF` rejected) | decoded UTF-8 character string |
| Any other / invalid / truncated / >16-byte CSI sequence | `"unknown"` |

### Disambiguation Notes
- `enter` and `sleep` are **not** reserved keywords — variables or functions
  named `enter` or `sleep` remain valid identifiers.
- `print without newline` is distinct from `print`, avoiding collisions with
  variables named `raw`.
- `exit raw mode` is matched before `exit with code <expr>`.
- `is terminal` is matched before `is digit` / `is upper` / `is lower` /
  `is letter`; `terminal size` does not shadow variables named `terminal` or
  `size`.
- `read key within <ms> milliseconds` scans for `milliseconds` at paren/bracket
  depth 0 so arithmetic expressions and trailing `or else` parse cleanly.

---

## 11o. Math Builtins (Wave S3A)

Core and transcendental math builtins (18 total, all **native** across all six
reference targets and both self-hosted transpilers):

```meme
define pi_val: Float as math pi
define truncated: Int as int of 3.9
define clamped: Int as clamp(25, 0, 10)
define rounded: Int as round(2.5)        # half away from zero -> 3
define root: Float as sqrt(2.0)
define hyp: Float as hypot(3.0, 4.0)
```

- **Conversion & constant:** `int of <Float>` → `Int` (truncates toward zero;
  also accepts `int from <Float>`, canonicalizing to `int of`), `math pi` →
  `Float` (`3.14159265358979323846`).
- **Polymorphic (`Int` or `Float`, exact type match across all args):**
  `abs(x)`, `min(a, b)`, `max(a, b)`, `clamp(x, lo, hi)`.
- **Rounding (`Float` → `Int`):** `floor(x)`, `ceil(x)`, `round(x)` (half away
  from zero: `round(2.5) == 3`, `round(-2.5) == -3`).
- **Transcendentals (`Float` → `Float`):** `sqrt(x)`, `exp(x)`, `log(x)`,
  `tanh(x)`, `sin(x)`, `cos(x)`, `pow(base, exp)`, `atan2(y, x)`, `hypot(a, b)`.
- **Non-collision:** variables/parameters named `pi`, `floor`, `exp`, `log`,
  `abs`, `min`, `max`, `round`, `math`, etc. remain valid; defining a user
  `function` with any of the 16 math builtin names is rejected statically.
- **Runtime domain/range guards (exit 1):** non-finite/out-of-`Int`-range
  values in `int of`/`floor`/`ceil`/`round`, `abs(INT64_MIN)`, `lo > hi` or NaN
  bounds in `clamp`, `sqrt(x < 0)`, `log(x <= 0)`, invalid/non-finite `pow`,
  non-finite/NaN `exp`, and non-finite `hypot`.

---

## 12. CLI Cheat Sheet

**Native driver** (the shipped compiler — Canonical Structured English):

```bash
./memelang run app.meme                  # compile & run (args after the file become argv)
./memelang run app.meme hello world      # argv forwarded to the program
./memelang build app.meme -o app         # standalone native executable (cc -O2 -lm)
./memelang transpile app.meme -o app.c   # single amalgamated C11 source file (includes imported modules)
./memelang check app.meme [more.meme]    # static type-check only
MEMELANG_CC=clang ./memelang build app.meme -o app             # choose the C compiler
MEMELANG_CFLAGS="-O0 -g -lm" ./memelang build app.meme -o app  # custom compile flags
```

> `MEMELANG_CFLAGS` **replaces** the default `-O2 -lm` entirely — if your program
> uses floats (`format`, `/` on Floats) include `-lm` yourself or the link fails
> with undefined references to `floor`.

**Python toolchain** (full surface — see the Appendix):

```bash
uv run meme compile app.meme --target rust      # compile (writes build.lock, defaults to auto provider)
uv run meme run app.meme --target python        # compile + execute
uv run meme run app.meme --target python -- arg1 arg2  # argv after --
uv run meme run app.meme --target cpp --resolve 2=3    # resolve ambiguity candidate
uv run meme check app.meme                      # static check only
uv run meme explain app.meme                    # canonical form + lock status
uv run meme build app.meme -o app               # native binary via C11 (heuristic provider by default)
uv run meme test tests/meme --target python     # run test suites
uv run meme run app.meme --provider ollama:qwen2.5-coder:3b   # dictation provider
```

---

## 13. Teaching the Language: the `examples/` Axis (Python toolchain)

The compiler's BM25 retriever learns phrasing from `.meme` files in `examples/`
that have a paired, verified `.meme.lock` sidecar. When you invent a phrasing
the compiler doesn't know, the fix is usually to **add a locked example**:

1. Write a small, canonical `.meme` file demonstrating the idiom in `examples/`.
2. Generate its verified sidecar lockfile:
   ```bash
   uv run meme check examples/cs101/my_idiom.meme --lockfile examples/cs101/my_idiom.meme.lock
   ```
3. New programs using similar phrasing now retrieve your locked example as a
   few-shot demonstration during synthesis (unlocked `.meme` files are ignored
   by the retriever).

The `.meme` scripts under `tests/corpus/` include deliberate typo and ambiguity
stress-test cases — don't copy phrasing from `typo` or `ambiguous` corpus
scripts.

---

## 14. A Complete Worked Program

Putting it together — input, a helper function, and deterministic float
formatting (verified end-to-end with the native driver: input `88 92 79` →
`86.33`):

```meme
function average3(a: Float, b: Float, c: Float) -> Float:
    define total as a + b + c
    return total / 3

define first: Float as read Float with prompt "First score? "
define second: Float as read Float with prompt "Second score? "
define third: Float as read Float with prompt "Third score? "
print format average3(first, second, third) with 2 decimals
```

```bash
./memelang run exam-scorer.meme          # interactive, or:
printf '88\n92\n79\n' | ./memelang run exam-scorer.meme
./memelang build exam-scorer.meme -o exam-scorer && ./exam-scorer
```

**Type-matching tip:** the verifier does not silently widen `Int` to `Float` at
call boundaries. If you read integers (`read Int with prompt`) or count with
`% 10` arithmetic, either keep the arithmetic in the main body or match the
parameter types exactly.

---

## Appendix: the Python toolchain

The native compiler is the product; the Python toolchain is the workshop in
which the language is developed. It hosts the full grammar surface, all six
codegen backends, the test runner, lockfiles, ambiguity resolution, and the LLM
dictation frontends. You need it only for features marked **Python toolchain
only** above, or to work on the compiler itself.

```bash
git clone https://github.com/ahardy11397/memelang.git
cd memelang
uv sync                                  # core install — zero-model; deps: pydantic, httpx
uv run meme run my_program.meme --target go
uv run meme compile my_program.meme --target go -o app.go
go build -o app app.go && ./app

uv run meme compile my_program.meme --target c -o app.c
gcc -std=c11 -O2 app.c -o app -lm && ./app

uv run meme compile my_program.meme --target ts -o app.ts
tsc app.ts --outDir dist --target es2022 --module node16 && node dist/app.js

# Dictation (optional):
uv sync --extra local-gguf
uv run meme pull                         # one-time ~2GB local compiler model
uv run meme run app.meme --provider ollama:qwen2.5-coder:3b
```

The Python CLI accepts both voices, and its deterministic `heuristic` provider
parses the canonical voice fully offline.

---

## Quick Rules Card

Each construct is labeled **native** (works with the shipped compiler in
canonical voice) or **Python toolchain only** (requires `uv run meme ...` with
the `heuristic` provider or an LLM provider).

| I want to... | Write | Support |
|---|---|---|
| Import module | `use <module>` / `use ../<module>` *(bare path, no quotes/extension; modules contain only functions/records/use; symlinks rejected)* | **native** |
| Interactive header | `this runs in the shell` | Python toolchain only |
| Declare a variable | `define x as <expr>` / `define x: <Type> as <expr>` | **native** |
| Reassign a variable | `set x to <expr>` *(always `set ... to`, never `set ... as`)* | **native** |
| Compound assignment | `add <expr> to x` / `subtract <expr> from x` / `multiply x by <expr>` / `divide x by <expr>` | **native** |
| Declare an empty list | `define xs: List<Int> as empty List<Int>` | **native** |
| Empty collection expressions | `empty List<T>` / `empty Set<T>` / `empty set of <T>` / `empty Map<K, V>` | **native** |
| Read input | `define x: <Type> as read <Int\|Float\|Bool\|String> with prompt "Prompt? "` | **native** |
| Print to stdout | `print x` / `print "a, ", b` | **native** |
| Print to stderr | `print error "..."` | **native** |
| Branch | `if <cond>:` / `else if <cond>:` / `else:` (indentation) | **native** |
| Match / Switch | `match <expr>:` / `when <literal>:` / `otherwise:` | **native** |
| Count 1..N inclusive | `for i from 1 to N:` | **native** |
| Iterate a collection expression | `for each x in <col-expr>:` *(collection can be `t.deps`, `get_items()`, `grid[0]`; sorted keys on `Map<K, V>`)* | **native** |
| Iterate with 0-based index | `for each index i item x in <col>:` / `for each i, x in <col>:` | **native** |
| Repeat while | `while <cond>:` | **native** |
| Exit loop early / skip iteration | `break` / `continue` | **native** |
| Sort in place | `sort list ascending` / `sort list descending` *(copy-sort `sort A into B`: Python toolchain only)* | **native** |
| Filter (in-place) | `filter list where item >= 0` | **native** |
| Append to list | `add x to list` / `append x to list` | **native** |
| Remove element | `remove last item from list` / `remove item <i> from list` / `remove <v> from set s` | **native** |
| Index an element | `list[0]` (0-based) **native**; `list item 1` (1-based) Python toolchain only | mixed |
| Mutate an element | `set list[i] to v` | **native** |
| List length | `length of list` | **native** |
| String length | `length of string s` | **native** |
| Char at position / slice | `char at idx of s` / `slice s from idx to idx + 1` (0-based) | **native** |
| String substring test | `s contains sub` | **native** |
| String prefix/suffix | `s starts with pre` / `s ends with suf` | **native** |
| String case & trim | `upper s` / `lower s` / `trim s` | **native** |
| String replace | `replace old with new in s` | **native** |
| String split & join | `split s by sep` / `join items with sep` | **native** |
| String index of | `index of sub in s` *(0-based, `-1` if absent)* | **native** |
| Parse/format Int | `integer value of s` *(+ `or else`)* / `text of n` | **native** |
| Codepoint conversions & char class | `number of <s>` / `character of <n>` / `is letter` / `is digit` / `is upper` / `is lower` | **native** |
| Define a function | `function f(a: Int, b: Int) -> Int:` *(explicit types; forward references & mutual recursion supported)* | **native** |
| Call a function | `define r: Int as f(a, b)` / `call f(...)` as a statement | **native** |
| Define a record | `record User:` + typed fields (incl. recursive `Optional<Record>`) | **native** |
| Instantiate a record | `define u as User(id=1, name="Alice")` | **native** |
| Access / mutate record field | `u.name` / `set u.name to "Bob"` | **native** |
| Define a map | `define m as {"a": 1}` / `empty Map<K, V>` | **native** |
| Map lookup / default / key test / mutate | `m["a"]` / `m["c"] default 0` / `m has key "a"` / `set m["a"] to 10` | **native** |
| Declare an optional | `define x: Optional<Int> as nothing` / `as optional 42` | **native** |
| Test optional presence | `x is nothing` / `x is not nothing` | **native** |
| Safe unwrap with default | `value of x or else <default>` *(default evaluated only if absent)* | **native** |
| Strict unwrap | `value of x` *(exits 1 if absent)* | **native** |
| Assert statement | `assert <cond>` *(exits 1 if false, stderr diagnostic)* | **native** |
| Test block | `test <name>:` *(run via `meme test`)* | Python toolchain only |
| Int to Float | `float of <int-expr>` | **native** |
| Float to Int | `int of <float-expr>` *(truncates toward zero)* | **native** *(Wave S3A)* |
| Pi constant | `math pi` | **native** *(Wave S3A)* |
| Polymorphic math | `abs(x)` / `min(a, b)` / `max(a, b)` / `clamp(x, lo, hi)` | **native** *(Wave S3A)* |
| Rounding | `floor(x)` / `ceil(x)` / `round(x)` *(half away from zero -> `Int`)* | **native** *(Wave S3A)* |
| Transcendentals | `sqrt` / `exp` / `log` / `tanh` / `sin` / `cos` / `pow` / `atan2` / `hypot` | **native** *(Wave S3A)* |
| SHA-256 digest | `sha256 of <string-expr>` | **native** |
| Format float | `format <expr> with <N> decimals` *(half-away-from-zero)* | **native** |
| Check file exists | `file exists path` / `not (file exists path)` | **native** |
| Write file (overwrite) | `write file path with content` | **native** |
| Append to file | `append content to file path` | **native** |
| Read text file | `read string from file path` / `... or else nothing` / `... or else "default"` | **native** |
| Read lines | `read lines from file path` / `... or else nothing` | **native** |
| Read typed JSON list | `read json file path as List<Int\|Float\|String\|Bool>` | **native** |
| Read JSON record(s) | `read json record <T> from file path or else nothing` / `read json records <T> ...` | **native** |
| Write JSON | `write <record-expr> as json to file path` / `write <list-of-records> as json to file path` | **native** |
| File management | `copy file a to b` / `move file a to b` / `rename file a to b` / `create directory p` / `list files in p` | **native** |
| Delete file | `delete file p` | **native** |
| Current epoch seconds | `current epoch seconds` | **native** |
| Read environment variable | `environment variable <name>` | **native** |
| Set environment variable | `set environment variable <name> to <value>` | **native** |
| Run subprocess (captured) | `run command <argv>` *(returns `Optional<ProcessResult>`)* | **native** |
| Run subprocess (interactive) | `run interactive <argv>` *(returns `Optional<Int>`)* | **native** |
| Current working directory | `current directory` *(returns `String`)* | **native** |
| Change directory | `change directory <path>` *(exits 1)* / `try change directory <path>` *(returns `Bool`)* | **native** |
| Read stdin line (EOF-aware) | `read line or else nothing` / `read line or else <default>` | **native** |
| Raw TTY mode | `enter raw mode` / `exit raw mode` | **native** *(Wave S2)* |
| TTY detection | `is terminal` *(returns `Bool`)* | **native** *(Wave S2)* |
| Terminal dimensions | `terminal size` *(returns `Optional<TerminalSize>`)* | **native** *(Wave S2)* |
| Key input (decoded) | `read key` / `read key within <ms> milliseconds` *(returns `Optional<String>`)* | **native** *(Wave S2)* |
| Non-newline flushed print | `print without newline <e1>, <e2>, ...` | **native** *(Wave S2)* |
| Millisecond sleep | `sleep <ms> milliseconds` | **native** *(Wave S2)* |
| Define empty set | `define s as empty set of <T>` / `define s: Set<T> as empty Set<T>` | **native** |
| Add to set / membership / length | `add <item> to set s` / `s contains <item>` / `length of s` | **native** |
| Remove from set | `remove <item> from set s` | **native** |
| Set literal | `define s: Set<Int> as {5, 1}` | Python toolchain only |
| 2D list | `define grid as [[1, 2], [3, 4]]` / `grid[i][j]` (**native**); `set grid[i][j] to v` (*Python toolchain only*) | **native** / partial |
| Argument count / argv | `argument count` *(includes program name at index 0)* / `argument n` *(1-based)* | **native** |
| Fail (exits code 1) | `fail with "error message"` | **native** |
| Exit with status code | `exit with code <int-expr>` *(`code & 0xFF` wrap to `0..255`)* | **native** |
| Comment | `# this is ignored` / `define x as 1 # inline comment` | **native** |

Happy memeing.
