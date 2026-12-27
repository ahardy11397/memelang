# Tutorial: Build Your First Real Memelang App

This tutorial walks you through building a small, complete Memelang application
with the **native compiler** — no Python anywhere. The app reads 2-D points
from standard input, computes the squared Euclidean distance for each point,
and writes the results to a file. Along the way it demonstrates:

- Installing the compiler (one tarball, one C compiler)
- Defining records and functions
- Using modules (`use`)
- Working with variables, lists, and strings
- Reading stdin (`read Int with prompt`) and file I/O (`write file`)
- Checking (`memelang check`), transpiling (`memelang transpile`), and building a native binary (`memelang build`)

## Prerequisites

Grab the release tarball and make sure you have any C compiler as `cc` on PATH:

```bash
curl -LO https://github.com/ahardy11397/memelang/releases/download/v0.7.0-beta/memelang-v0.7.0-beta-linux-x86_64.tar.gz
tar xzf memelang-v0.7.0-beta-linux-x86_64.tar.gz
./memelang 2>&1 | head -4   # show the usage banner
```

That's the whole install. Create a working directory next to the extracted
`memelang` and `memelang-compiler` files — all tutorial files live in one
directory.

> Every command in this tutorial was verified against the shipped v0.7.0-beta
> binary. Features marked *Python toolchain only* in the
> [Writing Guide](WRITING_GUIDE.md) are not used here.

## Step 1: Create a module

Create `simple_math.meme` — a reusable module with a record and a helper
function:

<!-- meme:module=simple_math.meme -->
```meme
# simple_math.meme – a reusable module
record Point:
    x: Int
    y: Int

function distance_squared(p: Point) -> Int:
    return p.x * p.x + p.y * p.y
```

Save it in the same directory as the main program. A module may contain only
`record` definitions, `function` definitions, and `use` statements — no
top-level executable statements.

## Step 2: Write the main program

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

- `use simple_math` pulls the record and function from the sibling module into
  this program's namespace.
- `read Int with prompt "..."` reads one line from stdin and parses it as an
  `Int`. Note: the native build reads stdin **silently** — the prompt text is
  accepted but not displayed (a current limitation of the C transpiler); the
  prompt displays when running the same program with the Python toolchain.
  Typing a non-integer fails deterministically with
  `Error parsing integer: <input>` and exit code 1.
- `define points: List<Point> as empty List<Point>` declares a typed empty list
  (empty collections need explicit type parameters), and `append ... to points`
  fills it.
- `text of d` formats the `Int` distance as a decimal string, so we can build
  the output file contents with `+` and `"\n"`.
- `write file "distances.txt" with out` writes the accumulated text. Because
  the native driver runs your program in the directory you invoke it from, the
  relative path lands exactly where you expect.

## Step 3: Run it

Pipe the input (5 numbers: how many points, then x y pairs):

```bash
printf '2\n3\n4\n5\n12\n' | ./memelang run tutorial.meme
```

You should see:

```text
Wrote distances.txt
```

(With the native driver, stdin is read silently — prompts are not displayed.
If you run the program interactively in a terminal you still type the five
numbers, one per line.)

The generated `distances.txt` contains:

```text
25
169
```

These are the squared distances (3²+4² = 25, 5²+12² = 169).

## Step 4: Check and inspect the generated C

Before building, run the static type-checker on its own:

```bash
./memelang check tutorial.meme
```

```text
tutorial.meme: OK (8 statements checked)
```

`check` accepts multiple files and exits 1 with a line-attributed message on
any type error, for example:

```text
badcheck.meme: line 2: type mismatch: variable d declared as String but initialized with Int
```

To see exactly what the compiler emits — useful for reviewing performance or
learning how Memelang maps to C — transpile without compiling:

```bash
./memelang transpile tutorial.meme -o tutorial.c
grep -c "distance_squared" tutorial.c    # the function is right there in C
```

`transpile` also emits one `.c` file per imported module (`simple_math.c`)
next to the output, resolving `use` chains recursively.

## Step 5: Build a native binary

Compile the whole application — main program plus linked module — into a
standalone executable:

```bash
./memelang build tutorial.meme -o app
printf '2\n3\n4\n5\n12\n' | ./app
cat distances.txt
```

```text
built app
Wrote distances.txt
```

- The binary needs nothing but libc — you can copy it to another machine with
  the same architecture and run it.
- Exit codes from `exit with code N` propagate directly to the shell.
- The C compiler and flags come from `cc -O2 -lm`; override with
  `MEMELANG_CC=clang` and, e.g., `MEMELANG_CFLAGS="-O0 -g -lm"` (custom flags
  replace the defaults entirely — keep `-lm` if your program uses floats).

## Step 6: Verify your logic with `assert`

The cross-target test runner (`meme test`) lives in the Python toolchain (see
the Writing Guide appendix), but assertions are part of the language and run
with your program. Add an invariant check to the bottom of `tutorial.meme`:

<!-- meme:fragment -->
```meme
assert distance_squared(Point(x=3, y=4)) == 25
assert distance_squared(Point(x=0, y=0)) == 0
print "all checks passed"
```

Now a run both computes and self-verifies:

```bash
printf '2\n3\n4\n5\n12\n' | ./memelang run tutorial.meme
```

```text
Wrote distances.txt
all checks passed
```

A failed `assert` writes `ASSERT FAILED line <lineno>: <expr>` to stderr and
exits with code 1 — so `./memelang run tutorial.meme && echo ok` is a
legitimate one-line regression check.

## What you learned

- **One-tarball install:** the compiler is a static native binary; you only
  need `cc`.
- **Modules** (`use simple_math`) keep code organized; modules contain only
  functions, records, and `use` statements.
- **Records** (`record Point`) model structured data, with typed fields and
  dot access.
- **Typed collections** need explicit type parameters when empty
  (`empty List<Point>`), and `append` / `add` fill them.
- **Stdin and prompts:** `read Int with prompt "..."` reads typed input.
- **File I/O** (`write file`, `read string from file`) works on relative paths
  in your current directory.
- **The four commands:** `run` (compile & execute), `check` (static
  verification), `transpile` (inspect the C), `build` (standalone binary).
- **Assertions** (`assert`) give you executable verification inside the
  program itself.

Congratulations! You have built a real, natively-compiled Memelang
application. Next steps: the [Writing Guide](WRITING_GUIDE.md) for the full
language surface, and the [Cookbook](COOKBOOK.md) for copy-paste recipes.
