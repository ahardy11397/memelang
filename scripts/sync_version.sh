#!/usr/bin/env bash
# Sync or verify version stamps across the Memelang monorepo.
# Usage:
#   ./scripts/sync_version.sh <ver>
#   ./scripts/sync_version.sh --check [--tag v<ver>]
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export ROOT_DIR

exec python3 - "$@" << 'PY'
import os
import re
import sys
from pathlib import Path

ROOT = Path(os.environ["ROOT_DIR"])
VER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z._-]+)?$")


def to_pep440(ver: str) -> str:
    m = re.fullmatch(r"([0-9]+\.[0-9]+\.[0-9]+)(?:-(alpha|beta|rc)\.?([0-9]*))?", ver)
    if not m:
        raise ValueError(f"unsupported version format for PEP 440 conversion: {ver!r}")
    base, pre, num = m.group(1), m.group(2), m.group(3)
    if not pre:
        return base
    tag = {"alpha": "a", "beta": "b", "rc": "rc"}[pre]
    p440 = f"{base}{tag}{num or '0'}"
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:(?:a|b|rc)[0-9]+)?", p440):
        raise ValueError(f"invalid PEP 440 version derived from {ver!r}: {p440!r}")
    return p440


def specs(ver: str) -> list[tuple[str, str, str]]:
    p440 = to_pep440(ver)
    return [
        (
            "tools/memesh/main.meme",
            r'(print "memesh )[^" ]+( - Hybrid Memelang \+ POSIX shell")',
            rf"\g<1>{ver}\g<2>",
        ),
        (
            "tools/memesh/main.meme",
            r'(print "memesh )[^" ]+(")',
            rf"\g<1>{ver}\g<2>",
        ),
        (
            "tools/meme-tui/main.meme",
            r'(print "meme-tui )[^" ]+(")',
            rf"\g<1>{ver}\g<2>",
        ),
        (
            "tools/meme-tui/ui.meme",
            r'(=== meme-tui )[^ ]+( - Keyboard Shortcuts ===)',
            rf"\g<1>{ver}\g<2>",
        ),
        (
            "legacy/python-workshop/pyproject.toml",
            r'(^version = ")[^"]+(")',
            rf"\g<1>{p440}\g<2>",
        ),
        (
            "legacy/python-workshop/uv.lock",
            r'(\[\[package\]\]\nname = "memelang"\nversion = ")[^"]+("\nsource = \{ editable = "\." \})',
            rf"\g<1>{p440}\g<2>",
        ),
        (
            "legacy/python-workshop/src/memelang/__init__.py",
            r'(^__version__ = ")[^"]+(")',
            rf"\g<1>{p440}\g<2>",
        ),
        (
            "README.md",
            r'(Current release: \*\*v)[^*]+(\*\*\.)',
            rf"\g<1>{ver}\g<2>",
        ),
        (
            "README.md",
            r'(releases/download/v)[^/]+(/memelang-v)[0-9A-Za-z._-]+(-linux-x86_64\.tar\.gz)',
            rf"\g<1>{ver}\g<2>{ver}\g<3>",
        ),
        (
            "README.md",
            r'(tar xzf memelang-v)[0-9A-Za-z._-]+(-linux-x86_64\.tar\.gz)',
            rf"\g<1>{ver}\g<2>",
        ),
        (
            "README.md",
            r'(The \*\*v)[0-9A-Za-z._-]+(\*\* release ships tarballs)',
            rf"\g<1>{ver}\g<2>",
        ),
        (
            "README.md",
            r'(verified against the shipped v)[0-9A-Za-z._-]+( binary\.)',
            rf"\g<1>{ver}\g<2>",
        ),
        (
            "docs/README.md",
            r'(official documentation for \*\*Memelang\*\* \(`v)[0-9A-Za-z._-]+(`\))',
            rf"\g<1>{ver}\g<2>",
        ),
        (
            "docs/WRITING_GUIDE.md",
            r'(Welcome to \*\*Memelang\*\* \(`v)[0-9A-Za-z._-]+(`\))',
            rf"\g<1>{ver}\g<2>",
        ),
        (
            "docs/quick-start.md",
            r'(toolchain \(`v)[0-9A-Za-z._-]+(`\))',
            rf"\g<1>{ver}\g<2>",
        ),
        (
            "docs/quick-start.md",
            r'(releases/download/v)[^/]+(/memelang-v)[0-9A-Za-z._-]+(-linux-x86_64\.tar\.gz)',
            rf"\g<1>{ver}\g<2>{ver}\g<3>",
        ),
        (
            "docs/quick-start.md",
            r'(tar xzf memelang-v)[0-9A-Za-z._-]+(-linux-x86_64\.tar\.gz)',
            rf"\g<1>{ver}\g<2>",
        ),
    ]


def check_mode(expected_tag: str | None) -> int:
    ver_file = ROOT / "VERSION"
    if not ver_file.is_file():
        print("FAIL: VERSION file missing", file=sys.stderr)
        return 1
    ver = ver_file.read_text(encoding="utf-8").strip()
    if not VER_RE.fullmatch(ver):
        print(f"FAIL: invalid VERSION value: {ver!r}", file=sys.stderr)
        return 1

    errors: list[str] = []
    if expected_tag is not None:
        if not expected_tag.startswith("v"):
            errors.append(f"tag {expected_tag!r} must start with 'v'")
        elif expected_tag[1:] != ver:
            errors.append(f"VERSION ({ver}) does not match tag ({expected_tag})")

    p440 = to_pep440(ver)
    checks = [
        ("tools/memesh/main.meme", f'print "memesh {ver} - Hybrid Memelang + POSIX shell"'),
        ("tools/memesh/main.meme", f'print "memesh {ver}"'),
        ("tools/meme-tui/main.meme", f'print "meme-tui {ver}"'),
        ("tools/meme-tui/ui.meme", f"=== meme-tui {ver} - Keyboard Shortcuts ==="),
        ("legacy/python-workshop/pyproject.toml", f'version = "{p440}"'),
        (
            "legacy/python-workshop/uv.lock",
            f'[[package]]\nname = "memelang"\nversion = "{p440}"\nsource = {{ editable = "." }}',
        ),
        ("legacy/python-workshop/src/memelang/__init__.py", f'__version__ = "{p440}"'),
        ("README.md", f"Current release: **v{ver}**."),
        ("README.md", f"releases/download/v{ver}/memelang-v{ver}-linux-x86_64.tar.gz"),
        ("README.md", f"tar xzf memelang-v{ver}-linux-x86_64.tar.gz"),
        ("README.md", f"The **v{ver}** release ships tarballs"),
        ("README.md", f"verified against the shipped v{ver} binary."),
        ("docs/README.md", f"official documentation for **Memelang** (`v{ver}`)"),
        ("docs/WRITING_GUIDE.md", f"Welcome to **Memelang** (`v{ver}`)"),
        ("docs/quick-start.md", f"toolchain (`v{ver}`)"),
        ("docs/quick-start.md", f"releases/download/v{ver}/memelang-v{ver}-linux-x86_64.tar.gz"),
        ("docs/quick-start.md", f"tar xzf memelang-v{ver}-linux-x86_64.tar.gz"),
    ]
    for rel, needle in checks:
        path = ROOT / rel
        if not path.is_file():
            errors.append(f"missing file: {rel}")
            continue
        text = path.read_text(encoding="utf-8")
        if needle not in text:
            errors.append(f"{rel}: expected {needle!r}")

    if errors:
        for e in errors:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1

    msg = f"OK: all version stamps synced to {ver} (PEP 440: {p440})"
    if expected_tag is not None:
        msg += f" matching tag {expected_tag}"
    print(msg)
    return 0


def sync_mode(ver: str) -> int:
    if not VER_RE.fullmatch(ver):
        print(f"error: invalid version string: {ver!r}", file=sys.stderr)
        return 2

    (ROOT / "VERSION").write_text(ver + "\n", encoding="utf-8")

    # Apply replacements per file
    grouped: dict[str, list[tuple[str, str]]] = {}
    for rel, pattern, repl in specs(ver):
        grouped.setdefault(rel, []).append((pattern, repl))

    for rel, ops in grouped.items():
        path = ROOT / rel
        text = path.read_text(encoding="utf-8")
        for pattern, repl in ops:
            new_text, count = re.subn(pattern, repl, text, flags=re.MULTILINE)
            if count == 0:
                print(f"error: pattern not found in {rel}: {pattern}", file=sys.stderr)
                return 1
            text = new_text
        path.write_text(text, encoding="utf-8")

    return check_mode(f"v{ver}")


def main() -> int:
    args = sys.argv[1:]
    if not args:
        print("usage: sync_version.sh <ver> | --check [--tag v<ver>]", file=sys.stderr)
        return 2
    if args[0] == "--check":
        tag = None
        i = 1
        while i < len(args):
            if args[i] == "--tag" and i + 1 < len(args):
                tag = args[i + 1]
                i += 2
            else:
                print(f"error: unknown option: {args[i]}", file=sys.stderr)
                return 2
        return check_mode(tag)
    if len(args) != 1 or args[0].startswith("-"):
        print("usage: sync_version.sh <ver> | --check [--tag v<ver>]", file=sys.stderr)
        return 2
    return sync_mode(args[0])


sys.exit(main())
PY
