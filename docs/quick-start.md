# Quick Start

Get up and running with the native **Memelang** toolchain (`v0.8.1`) in under
two minutes — zero Python, zero VM, zero interpreter. The only system
prerequisite is a C compiler (`cc`, such as `gcc` or `clang`) on your `PATH`.

---

## Install

### One-line installer (recommended)

```bash
curl -fsSL https://memelang.hardytech.us/install.sh | sh
```

The installer detects your platform (`linux-x86_64`, `linux-aarch64`,
`macos-arm64`, or `macos-x86_64`), downloads the release archive, and verifies
its SHA-256 checksum against `SHA256SUMS`.

### Direct tarball download

```bash
curl -LO https://github.com/ahardy11397/memelang/releases/download/v0.8.1/memelang-v0.8.1-linux-x86_64.tar.gz
tar xzf memelang-v0.8.1-linux-x86_64.tar.gz
./memelang 2>&1 | head -4   # show the usage banner
```

Each release archive extracts four binaries directly at the archive root:
`memelang` (driver), `memelang-compiler` (self-hosted compiler), `memesh`
(hybrid shell), and `meme-tui` (terminal IDE), plus `README.txt`.

---

## Your First Programs

### Hello World

```meme
print "Hello, World!"
```

Save as `hello.meme` and run it:

```bash
./memelang run hello.meme
./memelang build hello.meme -o hello && ./hello
```

### FizzBuzz

```meme
for i from 1 to 15:
    if i % 15 == 0:
        print "FizzBuzz"
    else if i % 3 == 0:
        print "Fizz"
    else if i % 5 == 0:
        print "Buzz"
    else:
        print i
```

The four driver commands cover the entire development loop:

```bash
./memelang run prog.meme [args...]        # compile & run in your cwd
./memelang build prog.meme -o prog        # standalone native binary
./memelang check prog.meme [more.meme]    # static type-check only
./memelang transpile prog.meme -o prog.c  # emit C11 source only
```

---

## Tutorial: Build Your First Multi-File App

This walkthrough builds a small, complete native Memelang app that reads 2-D
points from standard input, computes the squared Euclidean distance for each
point, and writes the results to a file. Along the way it exercises:

- Defining records and functions in a reusable module (`use`)
- Typed lists, loops, and string formatting
- Reading stdin (`read Int with prompt`) and writing files (`write file`)
- Checking, transpiling, building a native binary, and self-checking with `assert`

Create a working directory next to your extracted binaries — all tutorial files
live in that directory.

### Step 1: Create a module

Create `simple_math.meme` with a record and a helper function:

<!-- meme:module=simple_math.meme -->
```meme
# simple_math.meme – a reusable module
record Point:
    x: Int
    y: Int

function distance_squared(p: Point) -> Int:
    return p.x * p.x + p.y * p.y
```

A module may contain only `record` definitions, `function` definitions, and
`use` statements — no top-level executable statements.

### Step 2: Write the main program

Create `tutorial.meme` in the same directory:

<!-- meme:check-only -->
```meme
# tutorial.meme – the application entry point
use simple_math

define count: Int as read Int with prompt "How many points? "
define points: List<Point> as empty List<Point>
for i from 1 to count:
    define x: Int as read Int with prompt "Point x? "
    define y: Int as read Int with prompt "Point y? "
    append Point(x=x, y=y) to points

define out as ""
for each p in points:
    define d: Int as distance_squared(p)
    set out to out + text of d + "\n"
write file "distances.txt" with out
print "Wrote distances.txt"
```

What each part does:

- `use simple_math` imports the record and function from the sibling module.
- `read Int with prompt "..."` reads one line from stdin and parses it as an
  `Int`. Note: the native compiler reads stdin **silently** — the prompt text
  is accepted without displaying it. Non-integer input fails deterministically
  with `Error parsing integer: <input>` and exit code 1.
- `define points: List<Point> as empty List<Point>` declares a typed empty list
  (empty collections always require explicit type parameters).
- `text of d` converts each `Int` distance to decimal text.
- `write file "distances.txt" with out` writes atomically in your current
  working directory.

### Step 3: Run it

Pipe five numbers (point count, then two `x`/`y` pairs):

```bash
printf '2\n3\n4\n5\n12\n' | ./memelang run tutorial.meme
cat distances.txt
```

Output:

```text
Wrote distances.txt
```

And `distances.txt` contains:

```text
25
169
```

(3² + 4² = 25, 5² + 12² = 169.)

### Step 4: Check and inspect the generated C

Run the static type-checker on its own:

```bash
./memelang check tutorial.meme
```

```text
tutorial.meme: OK (8 statements checked)
```

`check` accepts multiple files and exits 1 with line-attributed diagnostics on
any type error:

```text
badcheck.meme: line 2: type mismatch: variable d declared as String but initialized with Int
```

Inspect the emitted C11 source:

```bash
./memelang transpile tutorial.meme -o tutorial.c
grep -c "distance_squared" tutorial.c
```

`transpile` emits one C11 file containing the program and its resolved `use`
modules.

### Step 5: Build a standalone native binary

```bash
./memelang build tutorial.meme -o app
printf '2\n3\n4\n5\n12\n' | ./app
cat distances.txt
```

- The binary needs only libc (and `libm` when floats are used).
- Exit codes from `exit with code N` propagate directly to the shell.
- Override the C compiler or flags with `MEMELANG_CC=clang`,
  `MEMELANG_CFLAGS="-std=c11 -O0 -g"`, and `MEMELANG_LDFLAGS="-lm"`. Note that
  `MEMELANG_CFLAGS` **replaces** the default `-std=c11 -O2`, and
  `MEMELANG_LDFLAGS` **replaces** the default `-lm`.

### Step 6: Self-verify with `assert`

Use `assert` statements to verify invariants directly inside your program:

```meme
use simple_math

assert distance_squared(Point(x=3, y=4)) == 25
assert distance_squared(Point(x=0, y=0)) == 0
print "all checks passed"
```

A failed `assert` writes `ASSERT FAILED line <lineno>: <expr>` to stderr and
exits with code 1.

---

## Next Steps

- Take the [Language Tour](language-tour.md) for the full expressive surface.
- Explore the [Toolchain Guide](toolchain.md) for `memesh` and `meme-tui`.
- Grab ready-made patterns from the [Cookbook](cookbook.md).
- Read the [Language Reference](language-reference.md) and [Standard Library](standard-library.md) for exact rules.
