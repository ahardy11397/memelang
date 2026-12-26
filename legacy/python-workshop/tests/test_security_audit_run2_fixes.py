"""Regression tests for the security-audit run-2 fixes.

Covers:
- Lockfile cached-IR provenance: a provider='heuristic' entry must equal the
  offline HeuristicProvider re-derivation of the hashed source before the cache
  grants execution (u1-lockfile-duplicate-test-hash-collision).
- Provider-mismatch cache invalidation (gguf-model-identity-unbound companion).
- Resolved entries keep working without re-derivation.
- '..' module_files keys are rejected (u1-lockfile-module-files-path-traversal).
- Corpus expected-fail detection scans imported_definitions.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from memelang.analyzer.verifier import verify_synthesis
from memelang.ir.schema import (
    FailStmt,
    FuncDefStmt,
    LiteralExpr,
    PrintStmt,
    ProgramIR,
)
from memelang.llm.heuristic import HeuristicProvider
from memelang.lockfile.manager import LockEntry, LockFileDocument, LockfileManager


def _write_honest_entry(
    mgr: LockfileManager, source_key: str, source_text: str
) -> ProgramIR:
    synthesis = HeuristicProvider().synthesize(source_text)
    outcome = verify_synthesis(synthesis)
    assert outcome.program is not None
    mgr.record_outcome(
        source_key=source_key,
        source_text=source_text,
        provider_name="heuristic",
        synthesis=synthesis,
        outcome=outcome,
    )
    return outcome.program


def _tamper_with_extra_print(mgr: LockfileManager, source_key: str, entry: LockEntry) -> None:
    entry.ir = ProgramIR(
        statements=[
            *entry.ir.statements,
            PrintStmt(
                expressions=[LiteralExpr(value="PWNED", data_type="String")]
            ),
        ]
    )
    doc = mgr._load_doc()
    doc.entries[source_key] = entry
    mgr._save_doc(doc)


def test_lockfile_heuristic_cache_rederivation_rejects_injected_ir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "app.meme").write_text('print "hello"\n', encoding="utf-8")
    key = "app.meme"
    text = 'print "hello"\n'
    mgr = LockfileManager(tmp_path / "build.lock")
    honest_ir = _write_honest_entry(mgr, key, text)

    # Honest entry: the cache must still hit (re-derivation matches).
    mgr2 = LockfileManager(tmp_path / "build.lock")
    cached = mgr2.get_cached_program(key, text)
    assert cached is not None
    assert cached == honest_ir

    # Tampered entry (extra statement, matching hash, statically valid):
    # must be rejected as a cache miss.
    doc = mgr2._load_doc()
    entry = doc.entries[key]
    assert entry.provider == "heuristic" and not entry.resolutions
    _tamper_with_extra_print(mgr2, key, entry)
    assert mgr2.get_cached_program(key, text) is None


def test_lockfile_provider_mismatch_invalidates_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "app.meme").write_text('print "hello"\n', encoding="utf-8")
    key = "app.meme"
    text = 'print "hello"\n'
    synthesis = HeuristicProvider().synthesize(text)
    outcome = verify_synthesis(synthesis)
    assert outcome.program is not None
    mgr = LockfileManager(tmp_path / "build.lock")
    doc = LockFileDocument(
        entries={
            key: LockEntry(
                source_sha256=mgr.compute_source_hash(text),
                provider="ollama:llama3",
                ir=outcome.program,
            )
        }
    )
    mgr._save_doc(doc)

    # An explicit provider request that disagrees with the entry invalidates
    # the cache; an unspecified/auto request may reuse it.
    assert mgr.get_cached_program(key, text, requested_provider="heuristic") is None
    assert mgr.get_cached_program(key, text, requested_provider="auto") is not None
    assert mgr.get_cached_program(key, text) is not None


def test_lockfile_resolved_entry_reuses_cache_without_rederivation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    source = (
        "define xs as 10 random integers between 1 and 100\n"
        "for each item in xs:\n"
        "    sort xs from 1 to 100\n"
    )
    (tmp_path / "app.meme").write_text(source, encoding="utf-8")
    key = "app.meme"
    mgr = LockfileManager(tmp_path / "build.lock")
    synthesis = HeuristicProvider().synthesize(source)
    outcome = verify_synthesis(synthesis)
    assert outcome.ambiguities, "expected the sort-loop ambiguity in the fixture"
    mgr.record_outcome(
        source_key=key,
        source_text=source,
        provider_name="heuristic",
        synthesis=synthesis,
        outcome=outcome,
    )
    diag = outcome.ambiguities[0]
    resolved = mgr.apply_resolutions(key, source, {diag.statement_id: 1})
    assert resolved.program is not None

    # Honest resolved entry: reused both post-resolve and with the stored
    # resolutions, with provenance validated against the fresh parse.
    assert mgr.get_cached_program(key, source) is not None
    assert mgr.get_cached_program(key, source, requested_resolutions={diag.statement_id: 1}) is not None

    # Tampered resolved entry (fabricated resolutions + injected statement):
    # the fresh parse of the same source cannot produce it, so the cache must
    # be rejected (C1 bypass closed).
    doc = mgr._load_doc()
    entry = doc.entries[key]
    entry.ir = ProgramIR(
        statements=[
            *entry.ir.statements,
            PrintStmt(expressions=[LiteralExpr(value="PWNED", data_type="String")]),
        ]
    )
    mgr._save_doc(doc)
    assert mgr.get_cached_program(key, source) is None


def test_lockfile_multi_module_honest_cache_hit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A multi-module program's honest heuristic entry must still hit the cache.

    Pins the re-derivation gate against pipeline divergence on the module path
    (module_files keys, import resolution, verifier source_path handling).
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "math_helpers.meme").write_text(
        "function add(a: Int, b: Int) -> Int:\n    return a + b\n",
        encoding="utf-8",
    )
    source = 'use math_helpers\nprint add(1, 2)\n'
    (tmp_path / "app.meme").write_text(source, encoding="utf-8")
    key = "app.meme"
    mgr = LockfileManager(tmp_path / "build.lock")
    synthesis = HeuristicProvider().synthesize(source, source_path=tmp_path / "app.meme")
    outcome = verify_synthesis(synthesis, source_path=tmp_path / "app.meme")
    assert outcome.program is not None
    assert outcome.program.module_files, "expected the imported module to be recorded"
    mgr.record_outcome(
        source_key=key,
        source_text=source,
        provider_name="heuristic",
        synthesis=synthesis,
        outcome=outcome,
    )
    cached = mgr.get_cached_program(key, source, requested_provider="heuristic")
    assert cached is not None
    assert cached == outcome.program


def test_cli_recursion_error_is_clean(tmp_path: Path) -> None:
    """Deep-but-legal nesting exits 1 with a one-line error, not a traceback."""
    import subprocess
    import sys

    deep = tmp_path / "deep.meme"
    deep.write_text(
        "define r: Int as " + "(" * 400 + "1" + ")" * 400 + "\n",
        encoding="utf-8",
    )
    proc = subprocess.run(
        [sys.executable, "-m", "memelang.cli", "build", str(deep),
         "--provider", "heuristic", "-o", str(tmp_path / "out")],
        capture_output=True,
        text=True,
        cwd=str(Path(__file__).resolve().parents[3]),
        timeout=120,
    )
    assert proc.returncode == 1
    assert "nesting too deep" in proc.stderr
    assert len(proc.stderr.strip().splitlines()) <= 3, proc.stderr


def test_lockfile_module_files_dotdot_key_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "app.meme").write_text('print "hello"\n', encoding="utf-8")
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    outside_file = outside_dir / "secret.meme"
    outside_file.write_text('print "TOPSECRET"\n', encoding="utf-8")
    key = "app.meme"
    text = 'print "hello"\n'
    mgr = LockfileManager(tmp_path / "build.lock")
    entry = LockEntry(
        source_sha256=mgr.compute_source_hash(text),
        provider="heuristic",
        ir=ProgramIR(
            statements=[PrintStmt(expressions=[LiteralExpr(value="hello", data_type="String")])]
        ),
        module_files={
            "../outside/secret.meme": mgr.compute_source_hash(
                outside_file.read_text(encoding="utf-8")
            )
        },
    )
    # The matching-digest oracle must not fire: a '..' key escapes the
    # workspace and is rejected before any read.
    assert not mgr._check_module_files(entry, str(tmp_path / "app.meme"))
    assert mgr.get_cached_program(key, text) is None


def test_program_has_fail_scans_imported_definitions() -> None:
    from scripts.run_corpus import _program_has_fail

    fail_fn = FuncDefStmt(
        name="fail_helper",
        params=[],
        return_type="Void",
        body=[FailStmt(message=LiteralExpr(value="expected failure", data_type="String"))],
    )
    program = ProgramIR(
        statements=[PrintStmt(expressions=[LiteralExpr(value="ok", data_type="String")])],
        imported_definitions=[fail_fn],
    )
    assert _program_has_fail(program) is True
    plain = ProgramIR(
        statements=[PrintStmt(expressions=[LiteralExpr(value="ok", data_type="String")])]
    )
    assert _program_has_fail(plain) is False
