#!/usr/bin/env python3
"""CS 101-103 stress corpus batch runner & 2-axis gap attribution reporter for Memelang."""

import argparse
import json
from pathlib import Path
import sys
import tempfile
from typing import Literal, cast

from pydantic import BaseModel, Field

from memelang.analyzer.verifier import (
    StaticVerificationError,
    VerificationOutcome,
    verify_synthesis,
)
from memelang.codegen import TARGET_LANGS, TargetLang
from memelang.ir.schema import (
    FailStmt,
    IRStatement,
    ProgramIR,
)
from memelang.ir.walk import iter_stmt_bodies
from memelang.llm import LLMProvider, LLMProviderError, get_provider
from memelang.llm.base import synthesize_compat
from memelang.llm.retriever import ExampleRetriever
from memelang.lockfile.manager import LockfileManager
from memelang.runner.executor import execute_ir

WORKSHOP_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]

OutcomeBucket = Literal[
    "PASS",
    "AMBIGUOUS_EXPECTED",
    "AMBIGUOUS_UNEXPECTED",
    "MISSED_AMBIGUITY",
    "SYNTHESIS_ERROR",
    "STATIC_VERIFY_GAP",
    "CODEGEN_OR_RUNTIME_ERROR",
    "OUTPUT_MISMATCH",
]


class ExtensibilityGaps(BaseModel):
    examples: list[str] = Field(default_factory=list)
    language: list[str] = Field(default_factory=list)


class CorpusScriptSpec(BaseModel):
    id: int
    slug: str
    path: str
    course: str
    topic: str
    title: str
    style: Literal["clean", "typo", "ambiguous"]
    stdin: str
    expected_status: Literal["ok", "ambiguous"]
    expected_stdout_contains: str
    feature_tags: list[str] = Field(default_factory=list)
    extensibility_gaps: ExtensibilityGaps = Field(default_factory=ExtensibilityGaps)


class CorpusManifest(BaseModel):
    corpus_version: Literal[1] = 1
    total_scripts: int
    scripts: list[CorpusScriptSpec] = Field(default_factory=list)


class ScriptEvalResult(BaseModel):
    id: int
    slug: str
    course: str
    style: str
    bucket: OutcomeBucket
    detail: str
    examples_gaps: list[str] = Field(default_factory=list)
    language_gaps: list[str] = Field(default_factory=list)


class CorpusRunSummary(BaseModel):
    total: int
    by_bucket: dict[str, int]
    by_course: dict[str, dict[str, int]]
    by_style: dict[str, dict[str, int]]
    top_examples_gaps: list[tuple[str, int]]
    top_language_gaps: list[tuple[str, int]]
    axis1_examples_gaps: dict[str, int] = Field(default_factory=dict)
    axis2_language_gaps: dict[str, int] = Field(default_factory=dict)
    results: list[ScriptEvalResult] = Field(default_factory=list)


def parse_id_filter(spec: str, max_id: int = 500) -> set[int]:
    """Parses a comma-separated ID range string like '1-3,7,10-11' into a set of integers.

    Enforces 1 <= id <= max_id and valid ascending ranges. Raises ValueError on any invalid spec.
    """
    if not spec or not spec.strip():
        raise ValueError("ID filter specification cannot be empty.")

    result: set[int] = set()
    raw_segments = spec.split(",")
    for raw in raw_segments:
        part = raw.strip()
        if not part:
            raise ValueError(f"Empty segment in ID filter: {spec!r}")
        if "-" in part:
            lo_s, sep, hi_s = part.partition("-")
            try:
                lo = int(lo_s.strip())
                hi = int(hi_s.strip())
            except ValueError as exc:
                raise ValueError(f"Invalid range in ID filter: {part!r}") from exc
            if lo > hi:
                raise ValueError(f"Range start cannot exceed end: {part!r}")
            if lo < 1 or hi > max_id:
                raise ValueError(f"IDs must be in 1..{max_id}, got range {lo}-{hi}")
            result.update(range(lo, hi + 1))
        else:
            try:
                val = int(part)
            except ValueError as exc:
                raise ValueError(f"Invalid integer in ID filter: {part!r}") from exc
            if val < 1 or val > max_id:
                raise ValueError(f"IDs must be in 1..{max_id}, got {val}")
            result.add(val)
    return result


def _stmts_have_fail(stmts: list[IRStatement]) -> bool:
    for s in stmts:
        if isinstance(s, FailStmt):
            return True
        if any(_stmts_have_fail(body) for body in iter_stmt_bodies(s)):
            return True
    return False


def _program_has_fail(program: ProgramIR) -> bool:
    # Scan imported definitions too (mirrors executor input-usage), so a corpus
    # program whose only `fail` lives in an imported module function is still
    # bucketed as an expected-fail exit rather than a codegen/runtime error.
    return _stmts_have_fail(program.statements) or _stmts_have_fail(
        program.imported_definitions
    )


def get_advanced_and_root_specs() -> list[CorpusScriptSpec]:
    """Loads the advanced 501+ specs (advanced examples, 524_build, root demos).

    The corpus data lives in ``corpus/manifests/advanced_manifest.json`` with the
    same entry shape as ``corpus/manifests/manifest.json``.
    """
    manifest_path = REPO_ROOT / "corpus" / "manifests" / "advanced_manifest.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    return [CorpusScriptSpec.model_validate(item) for item in data["scripts"]]



def evaluate_script(
    spec: CorpusScriptSpec,
    provider: LLMProvider,
    target: TargetLang,
    lock_mgr: LockfileManager,
    repo_root: Path,
    timeout_sec: float = 10.0,
    retriever: ExampleRetriever | None = None,
) -> ScriptEvalResult:
    """Evaluates a single corpus script against isolated lockfile and records 2-axis gap attribution."""
    script_path = (repo_root / spec.path).resolve()
    if not script_path.exists():
        return ScriptEvalResult(
            id=spec.id,
            slug=spec.slug,
            course=spec.course,
            style=spec.style,
            bucket="SYNTHESIS_ERROR",
            detail=f"Source file not found: {spec.path}",
            examples_gaps=spec.extensibility_gaps.examples,
            language_gaps=spec.extensibility_gaps.language,
        )

    if retriever is not None and hasattr(provider, "retriever"):
        provider.retriever = retriever

    source_text = script_path.read_text(encoding="utf-8")

    # Step 1: Synthesis or Lockfile Retrieval (Zero-LLM lockfile contract)
    program: ProgramIR | None = None
    outcome: VerificationOutcome | None = None

    source_keys = [spec.path]
    try:
        source_keys.append(script_path.relative_to(repo_root.resolve()).as_posix())
    except ValueError:
        pass

    extra_candidates: list[Path] = [repo_root / "build.lock", lock_mgr.lockfile_path]
    lock_candidates = LockfileManager.lockfile_candidates(
        script_path,
        extra_candidates=extra_candidates,
    )

    for lock_cand in lock_candidates:
        if lock_cand and lock_cand.is_file():
            try:
                cand_mgr = LockfileManager(lock_cand)
                for skey in source_keys:
                    cached_ir = cand_mgr.get_cached_program(skey, source_text)
                    if cached_ir is not None:
                        program = cached_ir
                        outcome = VerificationOutcome(program=program, ambiguities=[])
                        break
            except Exception:
                pass
        if program is not None:
            break

    if outcome is None:
        try:
            synthesis = synthesize_compat(provider, source_text, script_path)
        except LLMProviderError as exc:
            return ScriptEvalResult(
                id=spec.id,
                slug=spec.slug,
                course=spec.course,
                style=spec.style,
                bucket="SYNTHESIS_ERROR",
                detail=str(exc),
                examples_gaps=spec.extensibility_gaps.examples,
                language_gaps=spec.extensibility_gaps.language,
            )
        except Exception as exc:
            return ScriptEvalResult(
                id=spec.id,
                slug=spec.slug,
                course=spec.course,
                style=spec.style,
                bucket="SYNTHESIS_ERROR",
                detail=str(exc),
                examples_gaps=spec.extensibility_gaps.examples,
                language_gaps=spec.extensibility_gaps.language,
            )

        # Step 2: Static Verification
        try:
            outcome = verify_synthesis(synthesis, source_path=script_path)
        except StaticVerificationError as exc:
            if spec.expected_status == "ambiguous":
                return ScriptEvalResult(
                    id=spec.id,
                    slug=spec.slug,
                    course=spec.course,
                    style=spec.style,
                    bucket="AMBIGUOUS_EXPECTED",
                    detail=f"Static verification halted as expected on ambiguous script: {exc}",
                    examples_gaps=spec.extensibility_gaps.examples,
                    language_gaps=spec.extensibility_gaps.language,
                )
            return ScriptEvalResult(
                id=spec.id,
                slug=spec.slug,
                course=spec.course,
                style=spec.style,
                bucket="STATIC_VERIFY_GAP",
                detail=str(exc),
                examples_gaps=spec.extensibility_gaps.examples,
                language_gaps=spec.extensibility_gaps.language,
            )
        except Exception as exc:
            return ScriptEvalResult(
                id=spec.id,
                slug=spec.slug,
                course=spec.course,
                style=spec.style,
                bucket="STATIC_VERIFY_GAP",
                detail=str(exc),
                examples_gaps=spec.extensibility_gaps.examples,
                language_gaps=spec.extensibility_gaps.language,
            )

        # Step 3: Record into isolated lockfile
        try:
            provider_name = getattr(provider, "name", "unknown")
            lock_mgr.record_outcome(
                source_key=spec.path,
                source_text=source_text,
                provider_name=provider_name,
                synthesis=synthesis,
                outcome=outcome,
            )
        except Exception:
            pass

    # Step 4: Check ambiguity vs expected status
    if outcome.ambiguities or outcome.program is None:
        if spec.expected_status == "ambiguous":
            return ScriptEvalResult(
                id=spec.id,
                slug=spec.slug,
                course=spec.course,
                style=spec.style,
                bucket="AMBIGUOUS_EXPECTED",
                detail=f"{len(outcome.ambiguities)} ambiguity diagnostic(s) detected as expected",
                examples_gaps=spec.extensibility_gaps.examples,
                language_gaps=spec.extensibility_gaps.language,
            )
        else:
            first_reason = (
                outcome.ambiguities[0].reason if outcome.ambiguities else "Unknown ambiguity"
            )
            return ScriptEvalResult(
                id=spec.id,
                slug=spec.slug,
                course=spec.course,
                style=spec.style,
                bucket="AMBIGUOUS_UNEXPECTED",
                detail=f"Unexpected ambiguity diagnostic: {first_reason}",
                examples_gaps=spec.extensibility_gaps.examples,
                language_gaps=spec.extensibility_gaps.language,
            )

    if spec.expected_status == "ambiguous":
        return ScriptEvalResult(
            id=spec.id,
            slug=spec.slug,
            course=spec.course,
            style=spec.style,
            bucket="MISSED_AMBIGUITY",
            detail="Expected ambiguity diagnostic, but program compiled cleanly",
            examples_gaps=spec.extensibility_gaps.examples,
            language_gaps=spec.extensibility_gaps.language,
        )

    # Step 5: Execution in an isolated temp directory (never write artifacts to repo root)
    import shutil

    try:
        with tempfile.TemporaryDirectory(prefix="meme_corpus_run_") as run_root_s:
            run_root = Path(run_root_s)
            run_cwd = run_root / "work"
            run_cwd.mkdir(parents=True, exist_ok=True)
            stdin_text = spec.stdin
            # Copy referenced fixture files (no symlinks — O_NOFOLLOW rejects them)
            if "524_build" in spec.path:
                (run_cwd / "examples" / "524_build").mkdir(parents=True, exist_ok=True)
            if "numbers.json" in stdin_text:
                src_num = repo_root / "corpus" / "numbers.json"
                if src_num.is_file():
                    (run_cwd / "corpus").mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_num, run_cwd / "corpus" / "numbers.json")
                    (run_cwd / "examples").mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_num, run_cwd / "examples" / "numbers.json")
            if "../fixtures/" in stdin_text:
                src_fix = repo_root / "corpus" / "fixtures"
                if src_fix.is_dir():
                    shutil.copytree(src_fix, run_root / "fixtures")
            exec_res = execute_ir(
                outcome.program,
                target=target,
                timeout_sec=timeout_sec,
                stdin_text=stdin_text,
                interactive_io=False,
                source_dir=script_path.parent,
                quiet_prompts=True,
                cwd=run_cwd,
            )
    except Exception as exc:
        return ScriptEvalResult(
            id=spec.id,
            slug=spec.slug,
            course=spec.course,
            style=spec.style,
            bucket="CODEGEN_OR_RUNTIME_ERROR",
            detail=f"Execution exception: {exc}",
            examples_gaps=spec.extensibility_gaps.examples,
            language_gaps=spec.extensibility_gaps.language,
        )

    is_expected_fail_exit = (
        exec_res.returncode == 1
        and not exec_res.stderr.strip()
        and _program_has_fail(outcome.program)
    )
    if exec_res.returncode != 0 and not is_expected_fail_exit:
        err_msg = exec_res.stderr.strip() or f"Process exited with code {exec_res.returncode}"
        return ScriptEvalResult(
            id=spec.id,
            slug=spec.slug,
            course=spec.course,
            style=spec.style,
            bucket="CODEGEN_OR_RUNTIME_ERROR",
            detail=err_msg,
            examples_gaps=spec.extensibility_gaps.examples,
            language_gaps=spec.extensibility_gaps.language,
        )

    # Step 6: Output checking (prompts suppressed at runtime via MEME_QUIET_PROMPTS=1)
    # Exclusion: 529 clock_and_env verifies via relational assertions, excluded from exact-stdout comparison
    if spec.id == 529 or not spec.expected_stdout_contains or spec.expected_stdout_contains in exec_res.stdout:
        return ScriptEvalResult(
            id=spec.id,
            slug=spec.slug,
            course=spec.course,
            style=spec.style,
            bucket="PASS",
            detail=f"Matched {spec.expected_stdout_contains!r}" if spec.expected_stdout_contains else "Clean execution",
            examples_gaps=spec.extensibility_gaps.examples,
            language_gaps=spec.extensibility_gaps.language,
        )
    else:
        return ScriptEvalResult(
            id=spec.id,
            slug=spec.slug,
            course=spec.course,
            style=spec.style,
            bucket="OUTPUT_MISMATCH",
            detail=f"Expected {spec.expected_stdout_contains!r} in stdout, got {exec_res.stdout.strip()!r}",
            examples_gaps=spec.extensibility_gaps.examples,
            language_gaps=spec.extensibility_gaps.language,
        )


def summarize_results(results: list[ScriptEvalResult]) -> CorpusRunSummary:
    """Aggregates outcome buckets and 2-axis gap rankings across non-passing scripts."""
    by_bucket: dict[str, int] = {
        "PASS": 0,
        "AMBIGUOUS_EXPECTED": 0,
        "AMBIGUOUS_UNEXPECTED": 0,
        "MISSED_AMBIGUITY": 0,
        "SYNTHESIS_ERROR": 0,
        "STATIC_VERIFY_GAP": 0,
        "CODEGEN_OR_RUNTIME_ERROR": 0,
        "OUTPUT_MISMATCH": 0,
    }
    by_course: dict[str, dict[str, int]] = {}
    by_style: dict[str, dict[str, int]] = {}

    examples_counter: dict[str, int] = {}
    language_counter: dict[str, int] = {}

    for res in results:
        by_bucket[res.bucket] = by_bucket.get(res.bucket, 0) + 1

        if res.course not in by_course:
            by_course[res.course] = {}
        by_course[res.course][res.bucket] = by_course[res.course].get(res.bucket, 0) + 1

        if res.style not in by_style:
            by_style[res.style] = {}
        by_style[res.style][res.bucket] = by_style[res.style].get(res.bucket, 0) + 1

        if res.bucket not in ("PASS", "AMBIGUOUS_EXPECTED"):
            for eg in res.examples_gaps:
                examples_counter[eg] = examples_counter.get(eg, 0) + 1
            for lg in res.language_gaps:
                language_counter[lg] = language_counter.get(lg, 0) + 1

    top_examples = sorted(examples_counter.items(), key=lambda x: (-x[1], x[0]))
    top_language = sorted(language_counter.items(), key=lambda x: (-x[1], x[0]))

    return CorpusRunSummary(
        total=len(results),
        by_bucket=by_bucket,
        by_course=by_course,
        by_style=by_style,
        top_examples_gaps=top_examples,
        top_language_gaps=top_language,
        axis1_examples_gaps=dict(top_examples),
        axis2_language_gaps=dict(top_language),
        results=results,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="run_corpus",
        description="Memelang CS 101-103 stress corpus batch runner & 2-axis gap attribution reporter",
    )
    parser.add_argument(
        "--course",
        choices=["all", "cs101", "cs102", "cs103", "cs104", "cs105", "cs106"],
        default="all",
        help="Filter by curriculum course (default: all)",
    )
    parser.add_argument(
        "--style",
        choices=["all", "clean", "typo", "ambiguous"],
        default="all",
        help="Filter by script authoring style (default: all)",
    )
    parser.add_argument(
        "--ids",
        type=str,
        default=None,
        help="Filter by script IDs (e.g. '1-20,105,201-210')",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of scripts to evaluate",
    )
    parser.add_argument(
        "--provider",
        type=str,
        default="auto",
        help="LLM frontend provider: auto, heuristic, ollama[:model], etc. (default: auto)",
    )
    parser.add_argument(
        "--all-targets",
        action="store_true",
        default=False,
        help="Run every example across all six targets and meme test",
    )
    parser.add_argument(
        "--target",
        choices=["python", "rust", "cpp", "go", "c", "ts"],
        default="python",
        help="Target runtime language (default: python)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="Per-script execution timeout in seconds (default: 10.0)",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Path to manifest.json (default: tests/corpus/manifest.json)",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=None,
        help="Path to save machine-readable JSON summary report",
    )
    parser.add_argument(
        "--retriever",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Use dynamic few-shot example retriever when compiling (default: --retriever)",
    )

    args = parser.parse_args(argv)

    if args.all_targets and args.provider == "auto":
        args.provider = "heuristic"

    if args.ids is not None:
        try:
            allowed_ids = parse_id_filter(args.ids, max_id=1000)
        except ValueError as exc:
            print(f"Error: Invalid --ids filter: {exc}", file=sys.stderr)
            return 2
    else:
        allowed_ids = None

    manifest_path = args.manifest or (REPO_ROOT / "corpus" / "manifests" / "manifest.json")
    if not manifest_path.exists():
        print(f"Error: Manifest file not found at {manifest_path}", file=sys.stderr)
        return 1

    try:
        manifest = CorpusManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"Error: Failed to parse manifest {manifest_path}: {exc}", file=sys.stderr)
        return 1

    manifest_scripts = manifest.scripts
    extra_specs = get_advanced_and_root_specs()

    if args.all_targets:
        locked_manifest = []
        for s in manifest_scripts:
            p = REPO_ROOT / s.path
            if Path(str(p) + ".lock").is_file():
                locked_manifest.append(s)
        scripts = locked_manifest + extra_specs
    else:
        scripts = manifest_scripts + extra_specs

    if args.course != "all":
        scripts = [s for s in scripts if s.course == args.course]
    if args.style != "all":
        scripts = [s for s in scripts if s.style == args.style]
    if allowed_ids is not None:
        full_pool = manifest_scripts + extra_specs
        scripts = [s for s in full_pool if s.id in allowed_ids]
    if args.limit is not None and args.limit >= 0:
        scripts = scripts[: args.limit]

    retriever: ExampleRetriever | None = None
    if args.retriever:
        retriever = ExampleRetriever(examples_dir=REPO_ROOT / "corpus")
        retriever.index_corpus()

    try:
        provider = get_provider(args.provider, retriever=retriever)
    except Exception as exc:
        print(f"Error: Failed to initialize provider {args.provider!r}: {exc}", file=sys.stderr)
        return 1

    if args.all_targets:
        import memelang.cli

        all_targets: list[TargetLang] = ["python", "rust", "cpp", "go", "c", "ts"]
        any_failed = False
        target_summaries: list[str] = []

        print(
            f"Memelang Release Gate (--all-targets): evaluating {len(scripts)} programs across 6 targets + meme test..."
        )

        for target in all_targets:
            failed_count = 0
            with tempfile.TemporaryDirectory(prefix=f"meme_corpus_lock_{target}_") as tmp_dir:
                lock_file = Path(tmp_dir) / "corpus.lock"
                lock_mgr = LockfileManager(lock_file)
                for idx, spec in enumerate(scripts, start=1):
                    res = evaluate_script(
                        spec=spec,
                        provider=provider,
                        target=target,
                        lock_mgr=lock_mgr,
                        repo_root=REPO_ROOT,
                        timeout_sec=args.timeout,
                        retriever=retriever,
                    )
                    status_indicator = "✓" if res.bucket in ("PASS", "AMBIGUOUS_EXPECTED") else "✗"
                    if res.bucket not in ("PASS", "AMBIGUOUS_EXPECTED"):
                        failed_count += 1
                        print(
                            f"[{target}] [{idx:3d}/{len(scripts):3d}] #{spec.id:03d} {spec.slug:30s} {status_indicator} {res.bucket:25s} {res.detail[:40]}"
                        )

            # Run meme test on legacy/python-workshop/tests/meme/ for this target
            meme_test_dir = str(WORKSHOP_ROOT / "tests" / "meme")
            rc_test = memelang.cli.main(["test", meme_test_dir, "--target", target])
            if rc_test != 0:
                failed_count += 1
                print(f"[{target}] meme test FAILED on {meme_test_dir}")

            verdict = f"target={target}: {len(scripts)} programs, {failed_count} failed"
            target_summaries.append(verdict)
            if failed_count > 0:
                any_failed = True

        print("\n" + "=" * 60)
        print("RELEASE GATE SUMMARY")
        print("=" * 60)
        for v in target_summaries:
            print(v)

        return 1 if any_failed else 0

    print(f"Memelang CS Corpus Runner: evaluating {len(scripts)} scripts...")

    with tempfile.TemporaryDirectory(prefix="meme_corpus_lock_") as tmp_dir:
        lock_file = Path(tmp_dir) / "corpus.lock"
        lock_mgr = LockfileManager(lock_file)

        results: list[ScriptEvalResult] = []
        for idx, spec in enumerate(scripts, start=1):
            res = evaluate_script(
                spec=spec,
                provider=provider,
                target=cast(TargetLang, args.target),
                lock_mgr=lock_mgr,
                repo_root=REPO_ROOT,
                timeout_sec=args.timeout,
                retriever=retriever,
            )
            results.append(res)
            status_indicator = "✓" if res.bucket in ("PASS", "AMBIGUOUS_EXPECTED") else "✗"
            print(
                f"[{idx:3d}/{len(scripts):3d}] #{spec.id:03d} {spec.slug:30s} {status_indicator} {res.bucket:25s} {res.detail[:40]}"
            )

    summary = summarize_results(results)

    print("\n" + "=" * 60)
    print("CORPUS RUN SUMMARY")
    print("=" * 60)
    print(f"Total scripts evaluated: {summary.total}")
    print("\nOutcome Buckets:")
    for b_name, b_count in summary.by_bucket.items():
        if b_count > 0:
            pct = (b_count / summary.total * 100) if summary.total else 0.0
            print(f"  {b_name:25s}: {b_count:4d} ({pct:5.1f}%)")

    print("\nBy Course:")
    for c_name, c_buckets in summary.by_course.items():
        c_pass = c_buckets.get("PASS", 0) + c_buckets.get("AMBIGUOUS_EXPECTED", 0)
        c_tot = sum(c_buckets.values())
        pct = (c_pass / c_tot * 100) if c_tot else 0.0
        print(f"  {c_name:8s}: {c_pass}/{c_tot} passed ({pct:5.1f}%)")

    print("\nBy Style:")
    for s_name, s_buckets in summary.by_style.items():
        s_pass = s_buckets.get("PASS", 0) + s_buckets.get("AMBIGUOUS_EXPECTED", 0)
        s_tot = sum(s_buckets.values())
        pct = (s_pass / s_tot * 100) if s_tot else 0.0
        print(f"  {s_name:10s}: {s_pass}/{s_tot} passed ({pct:5.1f}%)")

    print("\nAxis 1 Top Gaps (examples/ syntax/idioms):")
    if summary.top_examples_gaps:
        for eg, cnt in summary.top_examples_gaps[:10]:
            print(f"  - {eg:30s}: {cnt}")
    else:
        print("  (none)")

    print("\nAxis 2 Top Gaps (src/ language IR/codegen):")
    if summary.top_language_gaps:
        for lg, cnt in summary.top_language_gaps[:10]:
            print(f"  - {lg:30s}: {cnt}")
    else:
        print("  (none)")

    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(summary.model_dump_json(indent=2) + "\n", encoding="utf-8")
        print(f"\nSaved report to {args.report}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
