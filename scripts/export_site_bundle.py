#!/usr/bin/env python3
"""Export versioned docs, curated examples, and release metadata for memelang-site.

Usage:
  python3 scripts/export_site_bundle.py --output <dir> [--sha256sums <path>] [--tag v<VER>]
  python3 scripts/export_site_bundle.py --check [--sha256sums <path>] [--tag v<VER>]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
REPO = "ahardy11397/memelang"
SITE_URL = "https://memelang.hardytech.us"
PLATFORMS = ("linux-x86_64", "linux-aarch64", "macos-arm64", "macos-x86_64")
VER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z._-]+)?$")
SLUG_RE = re.compile(r"^[a-z0-9-]+$")
SHA_LINE_RE = re.compile(r"^([0-9a-f]{64})  (\S+)$")
HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")

DOCS_CATALOG: list[dict[str, str]] = [
    {"slug": "writing-guide", "section": "Get Started", "path": "docs/WRITING_GUIDE.md"},
    {"slug": "quick-start", "section": "Get Started", "path": "docs/quick-start.md"},
    {"slug": "language-tour", "section": "Get Started", "path": "docs/language-tour.md"},
    {"slug": "cookbook", "section": "Get Started", "path": "docs/cookbook.md"},
    {"slug": "language-reference", "section": "Reference", "path": "docs/language-reference.md"},
    {"slug": "standard-library", "section": "Reference", "path": "docs/standard-library.md"},
    {"slug": "toolchain", "section": "Reference", "path": "docs/toolchain.md"},
    {"slug": "architecture", "section": "Engineering", "path": "docs/architecture.md"},
    {"slug": "security", "section": "Engineering", "path": "docs/security.md"},
    {"slug": "contributing", "section": "Engineering", "path": "docs/contributing.md"},
    {"slug": "releasing", "section": "Engineering", "path": "docs/RELEASING.md"},
    {"slug": "showcase", "section": "Engineering", "path": "docs/SHOWCASE.md"},
    {"slug": "roadmap", "section": "Engineering", "path": "docs/roadmap.md"},
]

CURATED_EXAMPLES: list[dict[str, str]] = [
    {
        "id": "hello",
        "title": "Hello, World",
        "category": "Basics",
        "summary": "A single-line Memelang program compiled natively via C11.",
        "source_path": "corpus/hello.meme",
    },
    {
        "id": "fizzbuzz",
        "title": "FizzBuzz",
        "category": "Control Flow",
        "summary": "Counted inclusive loops, modulo checks, and chained conditionals.",
        "source_path": "corpus/fizzbuzz.meme",
    },
    {
        "id": "match",
        "title": "Pattern Matching",
        "category": "Control Flow",
        "summary": "Exhaustive scalar match/when/otherwise branching without fallthrough.",
        "source_path": "corpus/advanced/518_switch_match.meme",
    },
    {
        "id": "assert",
        "title": "Assertions",
        "category": "Safety",
        "summary": "Built-in runtime invariant checks with line-attributed diagnostics.",
        "source_path": "corpus/advanced/525_assert_statement.meme",
    },
    {
        "id": "mutual-recursion",
        "title": "Mutual Recursion",
        "category": "Functions",
        "summary": "Forward references and mutually recursive typed functions.",
        "source_path": "corpus/advanced/536_mutual_recursion.meme",
    },
    {
        "id": "sha256",
        "title": "SHA-256 Digest",
        "category": "Standard Library",
        "summary": "Deterministic lowercase hex SHA-256 hashing over UTF-8 bytes.",
        "source_path": "corpus/advanced/541_sha256.meme",
    },
    {
        "id": "sets-and-int-div",
        "title": "Set Literals & Integer Division",
        "category": "Collections",
        "summary": "Deterministic sorted Set<T> literals and explicit // integer division.",
        "source_path": "corpus/advanced/544_set_literals_and_int_div.meme",
    },
    {
        "id": "math-builtins",
        "title": "Math Builtins",
        "category": "Standard Library",
        "summary": "Core and transcendental math helpers with half-away-from-zero rounding.",
        "source_path": "corpus/advanced/545_math_builtins.meme",
    },
]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def slugify(text: str) -> str:
    cleaned = re.sub(r"`([^`]+)`", r"\1", text)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = cleaned.strip().lower()
    cleaned = re.sub(r"[^\w\s-]", "", cleaned, flags=re.ASCII)
    cleaned = re.sub(r"[\s_]+", "-", cleaned).strip("-")
    return cleaned


def parse_markdown_structure(
    doc_path: Path, text: str
) -> tuple[str, list[dict[str, Any]], list[str]]:
    title = ""
    headings: list[dict[str, Any]] = []
    errors: list[str] = []
    seen_slugs: dict[str, int] = {}
    in_fence = False
    fence_char = ""
    fence_len = 0

    for lineno, line in enumerate(text.splitlines(), start=1):
        fence_m = FENCE_RE.match(line)
        if fence_m:
            marker = fence_m.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len:
                in_fence = False
            continue
        if in_fence:
            continue

        hm = HEADING_RE.match(line)
        if hm:
            level = len(hm.group(1))
            htext = hm.group(2).strip()
            if level == 1 and not title:
                title = htext
            elif level in (2, 3):
                base_id = slugify(htext) or f"section-{lineno}"
                count = seen_slugs.get(base_id, 0)
                seen_slugs[base_id] = count + 1
                anchor = base_id if count == 0 else f"{base_id}-{count}"
                headings.append({"level": level, "text": htext, "id": anchor})

        # Strip inline code spans before scanning links
        line_no_code = re.sub(r"`[^`]*`", "", line)
        for lm in LINK_RE.finditer(line_no_code):
            raw_target = lm.group(1).strip().split()[0]
            if (
                raw_target.startswith(("http://", "https://", "mailto:", "#"))
                or not raw_target
            ):
                continue
            target_path = raw_target.split("#", 1)[0].split("?", 1)[0]
            if not target_path:
                continue
            resolved = (doc_path.parent / target_path).resolve()
            rel = doc_path.relative_to(ROOT_DIR)
            if not resolved.is_relative_to(ROOT_DIR):
                errors.append(f"{rel}:{lineno}: relative link escapes repo root: {raw_target!r}")
            elif not resolved.exists():
                errors.append(f"{rel}:{lineno}: broken relative link {raw_target!r}")

    if not title:
        rel = doc_path.relative_to(ROOT_DIR)
        errors.append(f"{rel}: missing H1 title")
    return title, headings, errors


def parse_sha256sums(path: Path, ver: str) -> dict[str, str]:
    sums: dict[str, str] = {}
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        m = SHA_LINE_RE.fullmatch(line)
        if not m:
            raise ValueError(f"{path}:{lineno}: malformed SHA256SUMS line: {raw!r}")
        sums[m.group(2)] = m.group(1)
    for platform in PLATFORMS:
        fname = f"memelang-v{ver}-{platform}.tar.gz"
        if fname not in sums:
            raise ValueError(f"{path}: missing checksum for {fname}")
    return sums


def build_bundle(
    out_dir: Path, sha256sums_path: Path | None, tag_override: str | None
) -> dict[str, Any]:
    ver_file = ROOT_DIR / "VERSION"
    if not ver_file.is_file():
        raise ValueError("VERSION file missing")
    ver = ver_file.read_text(encoding="utf-8").strip()
    if not VER_RE.fullmatch(ver):
        raise ValueError(f"invalid VERSION value: {ver!r}")

    tag = f"v{ver}"
    if tag_override is not None and tag_override != tag:
        raise ValueError(f"tag {tag_override!r} does not match VERSION ({ver})")

    checksums: dict[str, str] = {}
    if sha256sums_path is not None:
        checksums = parse_sha256sums(sha256sums_path, ver)

    if out_dir.exists():
        shutil.rmtree(out_dir)
    ver_docs_dir = out_dir / "docs" / tag
    latest_docs_dir = out_dir / "docs" / "latest"
    ver_docs_dir.mkdir(parents=True)
    latest_docs_dir.mkdir(parents=True)

    docs_entries: list[dict[str, Any]] = []
    errors: list[str] = []

    for entry in DOCS_CATALOG:
        if not SLUG_RE.fullmatch(entry["slug"]):
            errors.append(f"invalid catalog slug: {entry['slug']!r}")
            continue
        doc_path = ROOT_DIR / entry["path"]
        if not doc_path.is_file():
            errors.append(f"missing catalog doc: {entry['path']}")
            continue
        raw_bytes = doc_path.read_bytes()
        text = raw_bytes.decode("utf-8")
        title, headings, doc_errors = parse_markdown_structure(doc_path, text)
        errors.extend(doc_errors)

        digest = sha256_bytes(raw_bytes)
        (ver_docs_dir / f"{entry['slug']}.md").write_bytes(raw_bytes)
        (latest_docs_dir / f"{entry['slug']}.md").write_bytes(raw_bytes)
        docs_entries.append(
            {
                "slug": entry["slug"],
                "title": title,
                "section": entry["section"],
                "source_path": entry["path"],
                "versioned_path": f"docs/{tag}/{entry['slug']}.md",
                "latest_path": f"docs/latest/{entry['slug']}.md",
                "sha256": digest,
                "headings": headings,
            }
        )

    examples_entries: list[dict[str, Any]] = []
    for ex in CURATED_EXAMPLES:
        ex_path = ROOT_DIR / ex["source_path"]
        if not ex_path.is_file():
            errors.append(f"missing curated example: {ex['source_path']}")
            continue
        raw_bytes = ex_path.read_bytes()
        examples_entries.append(
            {
                "id": ex["id"],
                "title": ex["title"],
                "category": ex["category"],
                "summary": ex["summary"],
                "source_path": ex["source_path"],
                "sha256": sha256_bytes(raw_bytes),
                "code": raw_bytes.decode("utf-8"),
            }
        )

    if errors:
        raise ValueError("\n".join(errors))

    base_dl = f"https://github.com/{REPO}/releases/download/{tag}"
    platforms_list = []
    for platform in PLATFORMS:
        filename = f"memelang-{tag}-{platform}.tar.gz"
        platforms_list.append(
            {
                "platform": platform,
                "filename": filename,
                "url": f"{base_dl}/{filename}",
                "sha256": checksums.get(filename),
            }
        )

    release_meta: dict[str, Any] = {
        "version": ver,
        "tag": tag,
        "repo": REPO,
        "release_url": f"https://github.com/{REPO}/releases/tag/{tag}",
        "sha256sums_url": f"{base_dl}/SHA256SUMS",
        "sbom_url": f"{base_dl}/memelang-{tag}-sbom.cdx.json",
        "install_script_url": f"{SITE_URL}/install.sh",
        "platforms": platforms_list,
    }

    manifest: dict[str, Any] = {
        "schema_version": 1,
        "version": ver,
        "tag": tag,
        "repo": REPO,
        "site_url": SITE_URL,
        "release": release_meta,
        "docs": docs_entries,
        "examples": examples_entries,
    }

    (out_dir / "release.json").write_text(
        json.dumps(release_meta, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "examples.json").write_text(
        json.dumps(examples_entries, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Export memelang-site bundle.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=Path, help="Output directory for site bundle")
    group.add_argument(
        "--check",
        action="store_true",
        help="Validate bundle export & doc links in a temp directory",
    )
    parser.add_argument(
        "--sha256sums", type=Path, default=None, help="Optional release SHA256SUMS file"
    )
    parser.add_argument(
        "--tag", type=str, default=None, help="Optional expected release tag (v<VER>)"
    )
    args = parser.parse_args()

    try:
        if args.check:
            with tempfile.TemporaryDirectory(prefix="meme_site_bundle_check_") as td:
                manifest = build_bundle(Path(td) / "bundle", args.sha256sums, args.tag)
        else:
            manifest = build_bundle(args.output.resolve(), args.sha256sums, args.tag)
    except Exception as exc:
        print(f"FAIL: export_site_bundle: {exc}", file=sys.stderr)
        return 1

    print(
        f"OK: exported memelang-site bundle {manifest['tag']} "
        f"({len(manifest['docs'])} docs, {len(manifest['examples'])} examples, "
        f"{len(manifest['release']['platforms'])} platforms)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
