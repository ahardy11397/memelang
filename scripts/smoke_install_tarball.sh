#!/usr/bin/env bash
# Smoke-test a packaged Memelang release tarball against SHA256SUMS.
# Designed to run both on the host and inside a clean container (no repo checkout needed).
# Usage:
#   ./scripts/smoke_install_tarball.sh <tarball_path> <sha256sums_path> <expected_version>
set -euo pipefail

if [ "$#" -ne 3 ]; then
    echo "usage: $0 <tarball_path> <sha256sums_path> <expected_version>" >&2
    exit 2
fi

TARBALL="$1"
SUMS="$2"
VER="${3#v}"
TB_DIR="$(cd "$(dirname "$TARBALL")" && pwd -P)"
TB_NAME="$(basename "$TARBALL")"
SUMS_ABS="$(cd "$(dirname "$SUMS")" && pwd -P)/$(basename "$SUMS")"

WORK_DIR="$(cd "$(mktemp -d "${TMPDIR:-/tmp}/memelang_smoke.XXXXXX")" && pwd -P)"
trap 'rm -rf "$WORK_DIR"' EXIT

echo "==> Verifying SHA256SUMS for $TB_NAME"
(
    cd "$TB_DIR"
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum -c "$SUMS_ABS" --ignore-missing | grep -Fxq "${TB_NAME}: OK"
    else
        shasum -a 256 -c "$SUMS_ABS" --ignore-missing | grep -Fxq "${TB_NAME}: OK"
    fi
)

INSTALL_DIR="$WORK_DIR/install"
SCRATCH_DIR="$WORK_DIR/scratch"
mkdir -p "$INSTALL_DIR" "$SCRATCH_DIR"

echo "==> Extracting tarball into clean prefix"
if tar -tvzf "$TARBALL" 2>/dev/null | grep -Eq '^[lh]'; then
    echo "FAIL: refusing tarball containing symlink or hardlink entries" >&2
    exit 1
fi
tar -xzf "$TARBALL" -C "$INSTALL_DIR"

for entry in memelang memelang-compiler memesh meme-tui; do
    if [ ! -x "$INSTALL_DIR/$entry" ]; then
        echo "FAIL: missing or non-executable archive root entry: $entry" >&2
        exit 1
    fi
done
if [ ! -f "$INSTALL_DIR/README.txt" ]; then
    echo "FAIL: missing archive root entry: README.txt" >&2
    exit 1
fi

if ! grep -Fq "v${VER}" "$INSTALL_DIR/README.txt"; then
    echo "FAIL: README.txt does not mention v${VER}" >&2
    exit 1
fi

echo "==> Testing memelang (check / run / build)"
cat > "$SCRATCH_DIR/smoke.meme" << 'EOF'
print "smoke_hello"
print floor(sqrt(81.0))
EOF
(
    cd "$SCRATCH_DIR"
    "$INSTALL_DIR/memelang" check smoke.meme
    run_out="$("$INSTALL_DIR/memelang" run smoke.meme)"
    test "$run_out" = "$(printf 'smoke_hello\n9')"
    "$INSTALL_DIR/memelang" build smoke.meme -o smoke_bin
    bin_out="$(./smoke_bin)"
    test "$bin_out" = "$(printf 'smoke_hello\n9')"
)

echo "==> Testing memesh"
ms_ver="$("$INSTALL_DIR/memesh" --version)"
test "$ms_ver" = "memesh ${VER}"
ms_out="$("$INSTALL_DIR/memesh" -c ': 6 * 7')"
test "$ms_out" = "42"

echo "==> Testing meme-tui"
tui_ver="$("$INSTALL_DIR/meme-tui" --version)"
test "$tui_ver" = "meme-tui ${VER}"
tui_insp="$("$INSTALL_DIR/meme-tui" --inspect "$SCRATCH_DIR/smoke.meme")"
grep -Fq "STATUS: OK" <<< "$tui_insp"

echo "PASS: release tarball smoke test succeeded for v${VER} ($TB_NAME)"
