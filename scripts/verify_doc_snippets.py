#!/usr/bin/env python3
"""Verify fenced ```meme code blocks in top-level docs/*.md using native memelang.

Supports explicit HTML comment directives immediately before a ```meme fence:
  <!-- meme:fragment -->                  Incomplete syntax fragment (skipped).
  <!-- meme:skip-native reason="..." -->  Documented pre-existing native gap.
  <!-- meme:module=name.meme -->          Save in doc temp dir & `memelang check`.
  <!-- meme:append-to=name.meme -->       Append to prior file, build & run.
  <!-- meme:check-only -->                Run `memelang check` + `memelang build` (do not run).

Unmarked ```meme blocks must pass both `memelang check` and `memelang run`
inside an isolated temporary directory with exit code 0.
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
DOCS_DIR = ROOT_DIR / "docs"
DEFAULT_MEMELANG = ROOT_DIR / "build" / "bin" / "memelang"

FENCE_RE = re.compile(
    r"(?:<!--\s*meme:([^\n>]+?)\s*-->\s*\n)?```meme\n(.*?)\n```",
    flags=re.DOTALL,
)
SKIP_REASON_RE = re.compile(r'skip-native(?:\s+reason="([^"]*)")?')


def run_cmd(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            argv,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(
            args=argv,
            returncode=124,
            stdout="",
            stderr="command timed out after 30s\n",
        )


def main() -> int:
    memelang = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_MEMELANG
    if not memelang.is_file():
        print(f"error: memelang driver not found at {memelang}", file=sys.stderr)
        return 1

    docs = sorted(p for p in DOCS_DIR.glob("*.md") if p.is_file())
    counts = {"run": 0, "check-only": 0, "module": 0, "fragment": 0, "skip-native": 0}
    failures: list[str] = []

    for doc in docs:
        text = doc.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory(prefix=f"meme_docs_{doc.stem}_") as td:
            work = Path(td).resolve()
            for idx, m in enumerate(FENCE_RE.finditer(text), start=1):
                directive = (m.group(1) or "").strip()
                code = m.group(2)
                line_no = text.count("\n", 0, m.start()) + 1
                label = f"{doc.relative_to(ROOT_DIR)}:{line_no} (block #{idx})"

                if directive == "fragment":
                    counts["fragment"] += 1
                    continue

                skip_m = SKIP_REASON_RE.fullmatch(directive)
                if skip_m:
                    reason = skip_m.group(1) or "unspecified"
                    print(f"SKIP {label}: {reason}")
                    counts["skip-native"] += 1
                    continue

                if directive.startswith("module="):
                    fname = directive.split("=", 1)[1].strip()
                    if not re.fullmatch(r"[A-Za-z0-9_.-]+\.meme", fname):
                        failures.append(f"{label}: invalid module filename {fname!r}")
                        continue
                    target = work / fname
                    target.write_text(code + "\n", encoding="utf-8")
                    res = run_cmd([str(memelang), "check", str(target)], cwd=work)
                    if res.returncode != 0:
                        failures.append(f"{label}: module check failed:\n{res.stdout}{res.stderr}")
                    else:
                        counts["module"] += 1
                    continue

                if directive.startswith("append-to="):
                    fname = directive.split("=", 1)[1].strip()
                    if not re.fullmatch(r"[A-Za-z0-9_.-]+\.meme", fname):
                        failures.append(f"{label}: invalid append-to filename {fname!r}")
                        continue
                    target = work / fname
                    if target.resolve().parent != work or not target.is_file():
                        failures.append(f"{label}: append-to target missing or invalid: {fname}")
                        continue
                    combined = work / f"combined_{idx}.meme"
                    combined.write_text(
                        target.read_text(encoding="utf-8").rstrip("\n") + "\n" + code + "\n",
                        encoding="utf-8",
                    )
                    chk = run_cmd([str(memelang), "check", str(combined)], cwd=work)
                    if chk.returncode != 0:
                        failures.append(f"{label}: check failed:\n{chk.stdout}{chk.stderr}")
                        continue
                    run = run_cmd([str(memelang), "run", str(combined)], cwd=work)
                    if run.returncode != 0:
                        failures.append(f"{label}: run failed (rc={run.returncode}):\n{run.stdout}{run.stderr}")
                        continue
                    counts["run"] += 1
                    continue

                snippet_file = work / f"snippet_{idx}.meme"
                snippet_file.write_text(code + "\n", encoding="utf-8")

                chk = run_cmd([str(memelang), "check", str(snippet_file)], cwd=work)
                if chk.returncode != 0:
                    failures.append(f"{label}: check failed:\n{chk.stdout}{chk.stderr}")
                    continue

                if directive == "check-only":
                    out_bin = work / f"snippet_{idx}_bin"
                    bld = run_cmd([str(memelang), "build", str(snippet_file), "-o", str(out_bin)], cwd=work)
                    if bld.returncode != 0:
                        failures.append(f"{label}: build failed:\n{bld.stdout}{bld.stderr}")
                        continue
                    counts["check-only"] += 1
                    continue

                if directive:
                    failures.append(f"{label}: unknown directive {directive!r}")
                    continue

                run = run_cmd([str(memelang), "run", str(snippet_file)], cwd=work)
                if run.returncode != 0:
                    failures.append(f"{label}: run failed (rc={run.returncode}):\n{run.stdout}{run.stderr}")
                    continue
                counts["run"] += 1

    print(
        "Doc snippets summary: "
        f"run={counts['run']}, check-only={counts['check-only']}, "
        f"module={counts['module']}, fragment={counts['fragment']}, "
        f"skip-native={counts['skip-native']}, failed={len(failures)}"
    )
    if failures:
        for msg in failures:
            print(f"FAIL: {msg}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
