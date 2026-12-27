#!/usr/bin/env bash
# Build the self-hosted Memelang toolchain into build/bin/ and verify the
# Stage 0 -> Stage 1 -> Stage 2 reflexive fixed point.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="${OUT_DIR:-$ROOT_DIR/build/bin}"
CC="${MEMELANG_CC:-${CC:-cc}}"
CFLAGS_RAW="${MEMELANG_CFLAGS:--std=c11 -O2}"
LDFLAGS_RAW="${MEMELANG_LDFLAGS:--lm}"

set -f
read -r -a CFLAGS <<< "$CFLAGS_RAW"
read -r -a LDFLAGS <<< "$LDFLAGS_RAW"
set +f

hash_file() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    else
        shasum -a 256 "$1" | awk '{print $1}'
    fi
}

mkdir -p "$OUT_DIR"
WORK_DIR="$(cd "$(mktemp -d "${TMPDIR:-/tmp}/memelang_build.XXXXXX")" && pwd -P)"
trap 'rm -rf "$WORK_DIR"' EXIT

cd "$ROOT_DIR"

SEED="$ROOT_DIR/bootstrap/selfhost/main.c"
[ -f "$SEED" ] || { echo "error: missing bootstrap seed $SEED" >&2; exit 1; }

echo "==> [1/5] Stage 0: compiling bootstrap/selfhost/main.c"
"$CC" "${CFLAGS[@]}" "$SEED" -o "$WORK_DIR/stage0" "${LDFLAGS[@]}"

echo "==> [2/5] Stage 1: transpiling compiler/main.meme -> memelang-compiler"
"$WORK_DIR/stage0" transpile compiler/main.meme -o "$WORK_DIR/stage1.c"
"$CC" "${CFLAGS[@]}" "$WORK_DIR/stage1.c" -o "$OUT_DIR/memelang-compiler" "${LDFLAGS[@]}"

echo "==> [3/5] Stage 2: verifying reflexive fixed point"
"$OUT_DIR/memelang-compiler" transpile compiler/main.meme -o "$WORK_DIR/stage2.c"

seed_sha="$(hash_file "$SEED")"
s1_sha="$(hash_file "$WORK_DIR/stage1.c")"
s2_sha="$(hash_file "$WORK_DIR/stage2.c")"
echo "    seed   sha256: $seed_sha"
echo "    stage1 sha256: $s1_sha"
echo "    stage2 sha256: $s2_sha"

if ! cmp -s "$SEED" "$WORK_DIR/stage1.c" || ! cmp -s "$WORK_DIR/stage1.c" "$WORK_DIR/stage2.c"; then
    echo "error: 3-stage reflexive fixed point mismatch!" >&2
    exit 1
fi
echo "    fixed point verified (seed == stage1 == stage2)"

echo "==> [4/5] Staging driver: build/bin/memelang"
cp "$ROOT_DIR/compiler/driver/memelang" "$OUT_DIR/memelang"
chmod +x "$OUT_DIR/memelang"

echo "==> [5/5] Building tools: meme-tools, memesh, meme-tui"
"$OUT_DIR/memelang" build "$ROOT_DIR/tools/meme-tools/main.meme" -o "$OUT_DIR/meme-tools"
"$OUT_DIR/memelang" build "$ROOT_DIR/tools/memesh/main.meme" -o "$OUT_DIR/memesh"
"$OUT_DIR/memelang" build "$ROOT_DIR/tools/meme-tui/main.meme" -o "$OUT_DIR/meme-tui"

echo "Build complete: $OUT_DIR"
