#!/usr/bin/env bash
# Machine-checked CI and release gates for the Memelang monorepo.
# Usage:
#   ./scripts/check_release_gates.sh --ci [--skip-build]
#   ./scripts/check_release_gates.sh --release-tag v<VER> [--skip-build] [--check-live-site]
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

MODE=""
RELEASE_TAG=""
SKIP_BUILD=0
CHECK_LIVE_SITE=0

while [ "$#" -gt 0 ]; do
    case "$1" in
        --ci) MODE="ci"; shift ;;
        --release-tag)
            [ "$#" -ge 2 ] || { echo "usage: $0 --release-tag v<VER>" >&2; exit 2; }
            MODE="release"
            RELEASE_TAG="$2"
            shift 2
            ;;
        --skip-build) SKIP_BUILD=1; shift ;;
        --check-live-site) CHECK_LIVE_SITE=1; shift ;;
        *) echo "error: unknown option: $1" >&2; exit 2 ;;
    esac
done

[ -n "$MODE" ] || { echo "usage: $0 --ci | --release-tag v<VER> [--skip-build] [--check-live-site]" >&2; exit 2; }

failed=0
pass_gate() { echo "[PASS] $1"; }
fail_gate() { echo "[FAIL] $1" >&2; failed=$((failed + 1)); }

echo "=== Memelang Release Gate Check (mode=$MODE${RELEASE_TAG:+, tag=$RELEASE_TAG}) ==="

# Gate 1: Monorepo layout invariants (no submodules, single shared frontend)
frontend_matches="$(find . -not -path './.git/*' \( -name 'lexer.meme' -o -name 'expr.meme' -o -name 'stmt.meme' \) | LC_ALL=C sort)"
expected_frontend="$(printf './compiler/frontend/expr.meme\n./compiler/frontend/lexer.meme\n./compiler/frontend/stmt.meme')"
if [ ! -e .gitmodules ] && [ ! -e projects ] && [ "$frontend_matches" = "$expected_frontend" ]; then
    pass_gate "monorepo layout & single shared frontend"
else
    fail_gate "monorepo layout invariant violated (.gitmodules/projects present or duplicate frontend: $frontend_matches)"
fi

# Gate 2: Clean repo root (no stray runtime/test artifacts)
stray=()
shopt -s nullglob
for f in "$ROOT_DIR"/*.json "$ROOT_DIR"/*.log "$ROOT_DIR"/*.txt "$ROOT_DIR"/build.lock; do
    [ -e "$f" ] && stray+=("$(basename "$f")")
done
shopt -u nullglob
if [ "${#stray[@]}" -eq 0 ]; then
    pass_gate "clean repo root (no stray runtime artifacts)"
else
    fail_gate "stray root artifacts found: ${stray[*]}"
fi

# Gate 3: Version-stamp synchronization
if [ "$MODE" = "release" ]; then
    if "$ROOT_DIR/scripts/sync_version.sh" --check --tag "$RELEASE_TAG"; then
        pass_gate "version stamps synced with tag $RELEASE_TAG"
    else
        fail_gate "version stamp mismatch for tag $RELEASE_TAG"
    fi
else
    if "$ROOT_DIR/scripts/sync_version.sh" --check; then
        pass_gate "version stamps synced with VERSION"
    else
        fail_gate "version stamp mismatch"
    fi
fi

# Gate 4: Stage 0 -> Stage 1 -> Stage 2 reflexive fixed-point proof & toolchain build
if [ "$SKIP_BUILD" -eq 0 ]; then
    if "$ROOT_DIR/scripts/build.sh"; then
        pass_gate "Stage 0 -> Stage 1 -> Stage 2 fixed point & toolchain build"
    else
        fail_gate "scripts/build.sh failed"
    fi
else
    if [ -x "$ROOT_DIR/build/bin/memelang-compiler" ] && [ -x "$ROOT_DIR/build/bin/memelang" ]; then
        WORK_FP="$(cd "$(mktemp -d "${TMPDIR:-/tmp}/memelang_fp.XXXXXX")" && pwd -P)"
        if "$ROOT_DIR/build/bin/memelang-compiler" transpile compiler/main.meme -o "$WORK_FP/stage2.c"; then
            if cmp -s "$ROOT_DIR/bootstrap/selfhost/main.c" "$WORK_FP/stage2.c"; then
                pass_gate "reflexive fixed point verified (seed == stage2)"
            else
                fail_gate "reflexive fixed point mismatch (seed != stage2)"
            fi
        else
            fail_gate "reflexive fixed point transpile failed"
        fi
        rm -rf "$WORK_FP"
    else
        fail_gate "--skip-build specified but build/bin/memelang(-compiler) missing"
    fi
fi

# Gate 5: ASan/UBSan sanitizer suite on emitted C11
if "$ROOT_DIR/scripts/run_sanitizers.sh"; then
    pass_gate "ASan/UBSan sanitizer suite"
else
    fail_gate "ASan/UBSan sanitizer suite failed"
fi

# Gate 6: Automated compile/run verification of docs/*.md code snippets
if python3 "$ROOT_DIR/scripts/verify_doc_snippets.py"; then
    pass_gate "docs/*.md meme snippet verification"
else
    fail_gate "docs/*.md meme snippet verification failed"
fi

# Gate 7: Site bundle export & documentation link integrity
if python3 "$ROOT_DIR/scripts/export_site_bundle.py" --check; then
    pass_gate "memelang-site bundle export & doc links"
else
    fail_gate "memelang-site bundle export & doc links failed"
fi

# Gate 8 (optional post-release): Live site health and install.sh version sync
if [ "$CHECK_LIVE_SITE" -eq 1 ]; then
    VER="$(tr -d ' \r\n' < "$ROOT_DIR/VERSION")"
    ver_re="(v|DEFAULT_VERSION=\")${VER//./\\.}([^0-9A-Za-z._-]|$)"
    install_sh=""
    if curl -fsSL --connect-timeout 10 --max-time 30 https://memelang.hardytech.us/healthz >/dev/null 2>&1 && \
       install_sh="$(curl -fsSL --connect-timeout 10 --max-time 30 https://memelang.hardytech.us/install.sh 2>/dev/null)" && \
       grep -Eq "$ver_re" <<< "$install_sh"; then
        pass_gate "live site healthz & install.sh synced to v${VER}"
    else
        fail_gate "live site check failed or install.sh not yet synced to v${VER}"
    fi
fi

echo ""
if [ "$failed" -ne 0 ]; then
    echo "RELEASE GATES FAILED: $failed gate(s) failed." >&2
    exit 1
fi
echo "ALL RELEASE GATES PASSED."
