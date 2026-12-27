#!/usr/bin/env python3
"""Generate a CycloneDX 1.5 JSON SBOM for a Memelang release directory."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def git_commit_sha() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT_DIR, text=True
        ).strip()
        return out
    except Exception:
        return "unknown"


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate CycloneDX 1.5 SBOM for Memelang release assets.")
    parser.add_argument("--version", required=True, help="Release version without leading 'v' (e.g. 0.8.1)")
    parser.add_argument("--dist-dir", required=True, type=Path, help="Directory containing memelang-v*.tar.gz")
    parser.add_argument("--output", required=True, type=Path, help="Output CycloneDX JSON path")
    args = parser.parse_args()

    ver = args.version.removeprefix("v")
    dist_dir = args.dist_dir.resolve()
    seed_path = ROOT_DIR / "bootstrap" / "selfhost" / "main.c"
    seed_sha = sha256_file(seed_path) if seed_path.is_file() else "unknown"
    commit = git_commit_sha()

    tarballs = sorted(dist_dir.glob(f"memelang-v{ver}-*.tar.gz"))
    if not tarballs:
        raise SystemExit(f"error: no memelang-v{ver}-*.tar.gz tarballs found in {dist_dir}")

    components = [
        {
            "type": "application",
            "name": name,
            "version": ver,
            "licenses": [{"license": {"id": "MIT"}}],
            "description": desc,
        }
        for name, desc in [
            ("memelang", "Portable POSIX/macOS compiler driver"),
            ("memelang-compiler", "Self-hosted Memelang-to-C11 compiler"),
            ("memesh", "Hybrid Memelang + POSIX interactive shell and script runner"),
            ("meme-tui", "Terminal IDE and compiler inspector TUI"),
        ]
    ]

    for tb in tarballs:
        components.append(
            {
                "type": "file",
                "name": tb.name,
                "version": ver,
                "hashes": [{"alg": "SHA-256", "content": sha256_file(tb)}],
            }
        )

    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, f'https://github.com/ahardy11397/memelang/releases/tag/v{ver}')}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "component": {
                "type": "application",
                "name": "memelang",
                "version": ver,
                "licenses": [{"license": {"id": "MIT"}}],
                "externalReferences": [
                    {"type": "vcs", "url": "https://github.com/ahardy11397/memelang"},
                    {"type": "website", "url": "https://memelang.hardytech.us"},
                ],
                "properties": [
                    {"name": "memelang:git_commit", "value": commit},
                    {"name": "memelang:bootstrap_seed_sha256", "value": seed_sha},
                    {"name": "memelang:runtime_dependencies", "value": "libc, libm, C11 compiler (cc)"},
                ],
            },
        },
        "components": components,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(sbom, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote SBOM: {args.output} ({len(tarballs)} tarball(s), commit={commit[:12]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
