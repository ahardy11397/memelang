# Language Tour

This guided tour introduces **Canonical Structured English** — the clean,
deterministic syntax accepted by the native Memelang compiler (`memelang`).
Every example is self-contained, statically typed, and verified against the
shipped compiler.

---

## 1. Anatomy of a Program

- **Top-level execution:** Memelang programs run top-level statements from top
  to bottom. Do **not** define `function main()` — the static verifier rejects
  it. Write helpers as `function` definitions and call them from top-level code.
- **Blocks & indentation:** Block headers end with a colon (`:`), and
  indentation defines nesting.
- **Comments:** `# ...` lines and inline trailing `# ...` comments outside
  string literals are ignored.
- **One statement per line:** Each line reads as a single, unambiguous action.

```meme
# FizzBuzz using a helper function
function is_divisible(n: Int, d: Int) -> Bool:
    return n % d == 0

for i from 1 to 15:
    if is_divisible(i, 15):
        print "FizzBuzz"
    else if is_divisible(i, 3):
        print "Fizz"
    else if is_divisible(i, 5):
        print "Buzz"
    else:
        print i
```

---

## 2. Variables, Types, and Mutation

Declare variables with `define <name> as <expr>` (type inferred) or
`define <name>: <Type> as <expr>` (explicitly typed). Empty collections and
`nothing` always require an explicit type annotation.

```meme
define count as 10
define label: String as "items"
define price: Float as 9.99
define ready: Bool as true
define items: List<Int> as [1, 2, 3]
define empty_names: List<String> as empty List<String>

set count to count + 1
add 5 to count
subtract 2 from count
multiply count by 3
divide count by 2
print label, count, price, ready, length of items, length of empty_names
```

Note the distinction: on numeric targets `add <expr> to x` adds in place; on
`List<T>` targets it appends an element.

---

## 3. Expressions, Operators, and I/O

Memelang supports `+ - * / // %`, unary `-`, comparisons (`== != < <= > >=`),
and boolean logic (`and`, `or`, `not`).

```meme
define a: Int as 7
define b: Int as 2
print a + b, a - b, a * b
print a / b                 # truncating integer division -> 3
print a // b                # explicit integer division -> 3
print a % b                 # Euclidean modulo -> 1
print a > b and not (b < 0)
```

Use `print` for stdout (multiple comma-separated values joined by a single
space) and `print error` for stderr:

```meme
print "score:", 95
print error "diagnostic: sample stderr message"
```

---

## 4. Control Flow

### Conditionals (`if` / `else if` / `else`)

```meme
define score: Int as 84
if score >= 90:
    print "A"
else if score >= 80:
    print "B"
else:
    print "keep trying"
```

### Pattern matching (`match` / `when` / `otherwise`)

No fallthrough; target must be `Int`, `String`, or `Bool`.

```meme
define status_code: Int as 200
match status_code:
    when 200:
        print "Success"
    when 404:
        print "Not Found"
    otherwise:
        print "Other"
```

### Loops (`for`, `for each`, `while`, `break`, `continue`)

Counted `for i from a to b:` loops are **inclusive on both ends**. Always write
two-word `for each`.

```meme
define total: Int as 0
for i from 1 to 5:
    add i to total
print "sum 1..5:", total

define nums: List<Int> as [10, -1, 20, 999, 30]
for each index i item n in nums:
    if n < 0:
        continue
    if n > 100:
        break
    print i, n

define n: Int as 123
while n > 0:
    set n to n / 10
```

`for each` iterates directly over any collection expression — including record
fields (`t.deps`), function results (`get_items()`), and 2D list rows
(`grid[0]`).

---

## 5. Functions

Every parameter and return type carries an explicit annotation. Use `call` to
invoke a function as a statement (discarding any return value). Forward
references and mutual recursion work without declarations.

```meme
function is_even(n: Int) -> Bool:
    if n == 0:
        return true
    return is_odd(n - 1)

function is_odd(n: Int) -> Bool:
    if n == 0:
        return false
    return is_even(n - 1)

function log_line(msg: String) -> Void:
    print "[LOG]", msg

call log_line("checking parity")
print is_even(10), is_odd(7)
```

Functions may return early with `fail with "<message>"` (exits 1) or
`exit with code <n>` (exits `n & 0xFF`) — both count as diverging paths in the
static verifier.

---

## 6. Records

Records define strongly-typed data structures with named fields, dot access,
and mutation via `set r.field to value`.

```meme
record User:
    id: Int
    name: String
    is_active: Bool

function make_user(user_id: Int, username: String) -> User:
    return User(id=user_id, name=username, is_active=true)

define admin: User as make_user(1, "Alice")
print admin.id, admin.name, admin.is_active
set admin.is_active to false
print admin.is_active
```

Records may contain collections (`List<T>`, `Set<T>`, `Map<K, V>`) and be
recursive via `Optional<Record>` (for example `parent: Optional<Node>`) or
`List<Record>`.

---

## 7. Collections: Lists, Sets, and Maps

All collection indexing is **0-based** and bounds-checked. Iteration over sets
and maps is **always sorted deterministically**.

```meme
# Lists
define xs: List<Int> as [3, 1, 2]
append 4 to xs
set xs[0] to 9
sort xs ascending
filter xs where item >= 2
print "list:", length of xs, xs[0]

# Sets (both literals and empty Set<T>)
define tags: Set<String> as {"beta", "alpha", "alpha"}
add "gamma" to set tags
remove "beta" from set tags
print "set size:", length of tags, tags contains "alpha"
for each t in tags:
    print "tag:", t

# Maps
define roles: Map<String, String> as {"bob": "editor", "alice": "admin"}
set roles["carol"] to "viewer"
print roles["alice"], roles["dave"] default "guest"
for each user in roles:
    print user, roles[user]
```

---

## 8. Error Handling with `Optional<T>`

Memelang models absence and recoverable failure with `Optional<T>` — never
null pointers and never exceptions.

```meme
function safe_divide(a: Int, b: Int) -> Optional<Int>:
    if b == 0:
        return nothing
    return optional (a / b)

define ok: Optional<Int> as safe_divide(20, 4)
define bad: Optional<Int> as safe_divide(20, 0)

if ok is not nothing:
    print "ok:", value of ok

define fallback: Int as value of bad or else -1
print "fallback:", fallback
```

In `value of x or else <default>`, the fallback expression is evaluated
**lazily** — only when `x` is `nothing`.

---

## 9. Multi-File Modules

Split reusable records and functions into sibling files and import them with
`use <module>` (bare path, no quotes, no `.meme` extension). Relative parent
and nested directory paths (`use ../common/helpers`) are supported too.

<!-- meme:module=tour_math.meme -->
```meme
function square(n: Int) -> Int:
    return n * n
```

```meme
use tour_math

print square(6)
```

A module may contain only `record` definitions, `function` definitions, and
`use` statements.

---

## 10. Worked Example: Exam Scorer

Putting functions, float formatting, and stdin together (`exam-scorer.meme`):

<!-- meme:check-only -->
```meme
function average3(a: Float, b: Float, c: Float) -> Float:
    define total as a + b + c
    return total / 3.0

define first: Float as read Float with prompt "First score? "
define second: Float as read Float with prompt "Second score? "
define third: Float as read Float with prompt "Third score? "
print format average3(first, second, third) with 2 decimals
```

Verify the calculation directly without stdin:

```meme
function average3(a: Float, b: Float, c: Float) -> Float:
    define total as a + b + c
    return total / 3.0

print format average3(88.0, 92.0, 79.0) with 2 decimals
```

Note that Memelang never silently widens `Int` to `Float` at call boundaries —
pass `88.0` (or `float of x`) for a `Float` parameter.

---

## Where to Go Next

- [Language Reference](language-reference.md) — exact static rules, semantics, and Quick Rules Card
- [Standard Library](standard-library.md) — every native builtin (I/O, JSON, subprocesses, terminal, math)
- [Cookbook](cookbook.md) — practical copy-paste recipes
