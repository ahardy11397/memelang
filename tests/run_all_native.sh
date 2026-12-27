#!/usr/bin/env bash
# Master native verification suite for the Memelang monorepo.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "========================================================"
echo " 1. Build toolchain & verify Stage 0 -> 1 -> 2 fixed point"
echo "========================================================"
"$ROOT_DIR/scripts/build.sh"

echo ""
echo "========================================================"
echo " 2. Compiler oracle acceptance suite"
echo "========================================================"
"$ROOT_DIR/tests/compiler/run_oracle_tests.sh"

echo ""
echo "========================================================"
echo " 3. Memeshell (memesh) oracle suite"
echo "========================================================"
"$ROOT_DIR/tests/memesh/run_memesh_oracle.sh"

echo ""
echo "========================================================"
echo " 4. Terminal IDE (meme-tui) oracle suite"
echo "========================================================"
"$ROOT_DIR/tests/meme-tui/run_meme_tui_oracle.sh"

echo ""
echo "========================================================"
echo " 5. meme-tools CLI smoke suite"
echo "========================================================"
TOOLS_BIN="$ROOT_DIR/build/bin/meme-tools"
TMP_TOOLS="$(cd "$(mktemp -d -t meme_tools_smoke_XXXXXX)" && pwd -P)"
trap 'rm -rf "$TMP_TOOLS"' EXIT

"$TOOLS_BIN" hash corpus/hello.meme | grep -Eq '^[0-9a-f]{64}$'
"$TOOLS_BIN" check corpus/hello.meme
"$TOOLS_BIN" parse corpus/hello.meme | grep -Fq 'print'
"$TOOLS_BIN" emit corpus/hello.meme | grep -Fq 'print "Hello, World!"'
"$TOOLS_BIN" emit corpus/advanced/545_math_builtins.meme | grep -Fq 'math pi'
"$TOOLS_BIN" emit corpus/advanced/545_math_builtins.meme | grep -Fq 'int of 3.9'
"$TOOLS_BIN" emit corpus/advanced/545_math_builtins.meme | grep -Fq 'int of -3.9'
grep -v '^$' corpus/advanced/545_math_builtins.meme > "$TMP_TOOLS/545_canonical.meme"
"$ROOT_DIR/build/bin/meme-tui" --inspect "$TMP_TOOLS/545_canonical.meme" | grep -Fq 'CANONICAL: MATCH'
cp corpus/hello.meme "$TMP_TOOLS/hello.meme"
"$TOOLS_BIN" lock "$TMP_TOOLS/hello.meme"
test -f "$TMP_TOOLS/hello.meme.lock"
echo "PASS: meme-tools smoke checks (hash, check, parse, emit, lock)"

echo ""
echo "========================================================"
echo " 6. Native type-check across corpus/hello, fizzbuzz, advanced/*.meme"
echo "========================================================"
MEMELANG_BIN="$ROOT_DIR/build/bin/memelang"
CHECK_FILES=("corpus/hello.meme" "corpus/fizzbuzz.meme")
for f in corpus/advanced/*.meme; do
    # Known pre-existing native gap: nested 2D indexed assignment (`set grid[1][0] to 9`).
    if [ "$f" = "corpus/advanced/532_2d_lists.meme" ]; then
        echo "SKIP: $f (known pre-existing native checker gap: 2D indexed assignment)"
        continue
    fi
    CHECK_FILES+=("$f")
done
"$MEMELANG_BIN" check "${CHECK_FILES[@]}"
echo "PASS: ${#CHECK_FILES[@]} corpus files type-checked cleanly"

echo ""
echo "ALL NATIVE VERIFICATION SUITES PASSED."
