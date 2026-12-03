"""Regression tests for Wave 1 security audit remediations in src/memelang/."""

from __future__ import annotations

import os
from pathlib import Path
import shutil

import pytest
from pydantic import ValidationError

from conftest import run_parity
from memelang.analyzer.verifier import StaticVerificationError, verify_program
from memelang.cli import _load_or_synthesize_program
from memelang.codegen import TargetLang, generate_code
from memelang.ir.schema import (
    ForEachStmt,
    FuncDefStmt,
    ImportStmt,
    LiteralExpr,
    PrintStmt,
    ProgramIR,
    ReadJsonListExpr,
    ReadJsonRecordExpr,
    RecordDefStmt,
    RecordFieldDef,
    RecordFieldInit,
    RecordLiteralExpr,
    ReturnStmt,
    VarDeclStmt,
    VarRefExpr,
    WriteJsonStmt,
)
from memelang.lockfile.manager import (
    LockEntry,
    LockFileDocument,
    LockfileManager,
    LockfileResolutionError,
)
from memelang.runner.executor import execute_ir

ALL_TARGETS: tuple[TargetLang, ...] = ("python", "c", "cpp", "rust", "go", "ts")


def _have_target_toolchain(target: TargetLang) -> bool:
    cmds = {
        "python": "python3",
        "c": "gcc",
        "cpp": "g++",
        "rust": "rustc",
        "go": "go",
        "ts": "node",
    }
    if target == "ts":
        return shutil.which("node") is not None and shutil.which("tsc") is not None
    return shutil.which(cmds[target]) is not None


def test_schema_rejects_malicious_identifiers_and_allows_foreach_expr() -> None:
    payloads = [
        "x; __import__('os').system('id')",
        "bad name",
        "${process.exit(1)}",
        'bad"name\ninjected',
    ]
    for bad in payloads:
        with pytest.raises(ValidationError):
            VarDeclStmt(
                name=bad,
                var_type="Int",
                value=LiteralExpr(value=1, data_type="Int"),
            )
        with pytest.raises(ValidationError):
            RecordDefStmt(name=bad, fields=[])
        with pytest.raises(ValidationError):
            RecordDefStmt(
                name="GoodRec",
                fields=[RecordFieldDef(name=bad, field_type="Int")],
            )
        with pytest.raises(ValidationError):
            ForEachStmt(
                item_var="item",
                collection=bad,
                collection_expr=None,
                body=[],
            )

    # Backwards-compat lockfile compatibility: ForEachStmt with collection_expr can carry display expression text.
    valid_expr_loop = ForEachStmt(
        item_var="err",
        collection="res.errors",
        collection_expr=VarRefExpr(name="errs"),
        body=[],
    )
    assert valid_expr_loop.item_var == "err"


@pytest.mark.parametrize("target", ALL_TARGETS)
def test_codegens_reject_constructed_malicious_identifiers(target: TargetLang) -> None:
    bad_stmt = VarDeclStmt.model_construct(
        op="var_decl",
        name='x = 1; raise SystemExit("pwned") #',
        var_type="Int",
        value=LiteralExpr(value=1, data_type="Int"),
        source_line=1,
    )
    ir = ProgramIR.model_construct(
        statements=[bad_stmt],
        imported_definitions=[],
        module_files={},
    )
    with pytest.raises((ValueError, StaticVerificationError)):
        generate_code(ir, target)


def test_imported_definitions_verification_bypass_blocked() -> None:
    malicious_rec = RecordDefStmt(
        name="SecretRec",
        fields=[RecordFieldDef(name="x", field_type="Int")],
    )
    # 1. imported_definitions without ImportStmt must be rejected.
    ir_no_import = ProgramIR(
        statements=[PrintStmt(expressions=[LiteralExpr(value="ok", data_type="String")])],
        imported_definitions=[malicious_rec],
    )
    with pytest.raises(StaticVerificationError, match="without any `use`"):
        verify_program(ir_no_import)

    # 2. has_imports with missing source_path must reject non-def statements and ill-typed bodies.
    ir_bad_stmt_in_imports = ProgramIR(
        statements=[ImportStmt(module="missing_mod")],
        imported_definitions=[
            PrintStmt(expressions=[LiteralExpr(value="sneaky", data_type="String")])
        ],
    )
    with pytest.raises(StaticVerificationError, match="only contain records and functions"):
        verify_program(ir_bad_stmt_in_imports, source_path=None)

    ir_bad_body = ProgramIR(
        statements=[ImportStmt(module="missing_mod")],
        imported_definitions=[
            FuncDefStmt(
                name="bad_fn",
                params=[],
                return_type="Int",
                body=[ReturnStmt(value=LiteralExpr(value="not_an_int", data_type="String"))],
            )
        ],
    )
    with pytest.raises(StaticVerificationError):
        verify_program(ir_bad_body, source_path=None)


def test_interactive_lock_does_not_bypass_verifier(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "main.meme"
    src.write_text('print "hello"\n', encoding="utf-8")
    lock = tmp_path / "build.lock"

    # Inject a tampered lockfile with matching hash, empty pending_ambiguities, non-empty draft_items,
    # and an invalid IR (reference to undeclared variable).
    bad_ir = ProgramIR(
        statements=[PrintStmt(expressions=[VarRefExpr(name="undeclared_var")])]
    )
    mgr = LockfileManager(lock)
    doc = LockFileDocument(
        entries={
            src.name: LockEntry(
                source_sha256=mgr.compute_source_hash(src.read_text(encoding="utf-8")),
                provider="heuristic",
                canonical_meme='print "hello"',
                ir=bad_ir,
                draft_items=list(bad_ir.statements),
                pending_ambiguities=[],
            )
        }
    )
    mgr._save_doc(doc)

    # Should fall back to synthesis/verification and return valid IR for `print "hello"`,
    # never the unverified `bad_ir`.
    monkeypatch.chdir(tmp_path)
    prog, ambs = _load_or_synthesize_program(
        source_path=src,
        lockfile_path=lock,
        provider_spec="heuristic",
        resolutions={},
        interactive=True,
    )
    assert ambs == []
    assert prog is not None
    assert prog != bad_ir


def test_lockfile_symlink_and_module_files_and_duplicate_test_hash(tmp_path: Path) -> None:
    target = tmp_path / "secret.txt"
    dangling_lock = tmp_path / "build.lock"
    os.symlink(target, dangling_lock)
    mgr = LockfileManager(dangling_lock)

    with pytest.raises(LockfileResolutionError, match="symlinked lockfile"):
        mgr._load_doc()
    with pytest.raises(LockfileResolutionError, match="symlinked lockfile"):
        mgr._save_doc(LockFileDocument())
    assert not target.exists()

    # Duplicate test names must affect hash; unique test names remain invariant.
    src_a = 'print "hi"\n\ntest dup:\n    assert 1 == 1\n\ntest dup:\n    assert 2 == 2\n'
    src_b = 'print "hi"\n\ntest dup:\n    assert 999 == 999\n\ntest dup:\n    assert 2 == 2\n'
    assert LockfileManager.compute_source_hash(src_a) != LockfileManager.compute_source_hash(src_b)

    # module_files rejects absolute paths, symlinks, non-.meme, and invalid UTF-8 cleanly.
    main_file = tmp_path / "app.meme"
    main_file.write_text('print "x"\n', encoding="utf-8")
    bin_file = tmp_path / "bad.meme"
    bin_file.write_bytes(b"\xff\xfe\x00\x80")
    sym_mod = tmp_path / "sym.meme"
    os.symlink(main_file, sym_mod)

    mod_mgr = LockfileManager(tmp_path / "app.meme.lock")
    for bad_key in ("/etc/passwd", "not_a_meme.txt", "sym.meme", "bad.meme"):
        entry = LockEntry(
            source_sha256="x",
            provider="heuristic",
            module_files={bad_key: LockfileManager.compute_source_hash('print "x"\n')},
        )
        assert mod_mgr._check_module_files(entry, "app.meme") is False


def test_use_symlink_module_rejected(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP SECRET KEY LINE", encoding="utf-8")
    sym = tmp_path / "helper.meme"
    os.symlink(secret, sym)

    ir = ProgramIR(statements=[ImportStmt(module="helper")])
    with pytest.raises(StaticVerificationError, match="symlinked module"):
        verify_program(ir, source_path=tmp_path / "main.meme")


def test_c_2d_list_set_oob_and_cpp_list_insert_bounds() -> None:
    src_2d = (
        'define list grid as [[1, 2], [3, 4]]\n'
        'set grid[5][0] to 99\n'
        'print grid\n'
    )
    if _have_target_toolchain("c"):
        res_c = run_parity(src_2d, "c")
        assert res_c.returncode == 1
        assert "index out of range" in res_c.stdout.lower()

    src_insert = (
        'define list xs as [10, 20]\n'
        'insert 99 into xs at 500\n'
        'print xs\n'
    )
    if _have_target_toolchain("cpp"):
        res_cpp = run_parity(src_insert, "cpp")
        assert res_cpp.returncode == 0
        assert res_cpp.stdout.strip() == "[10, 20, 99]"


def test_c_cpp_rust_json_safety_and_erange(tmp_path: Path) -> None:
    deep_json = "[" * 600 + "1" + "]" * 600
    (tmp_path / "deep.json").write_text(deep_json, encoding="utf-8")
    (tmp_path / "erange.json").write_text('{"n": 99999999999999999999999}', encoding="utf-8")
    (tmp_path / "bigfloat.json").write_text('{"n": 1e30}', encoding="utf-8")
    (tmp_path / "adir").mkdir()

    src_deep = (
        'record ItemBox:\n'
        '    n: Int\n'
        'define b as read json record ItemBox from file "deep.json" or else nothing\n'
        'if b is not nothing:\n'
        '    print "bad"\n'
        'else:\n'
        '    print "rejected"\n'
    )
    src_erange = (
        'record ItemBox:\n'
        '    n: Int\n'
        'define b as read json record ItemBox from file "erange.json" or else nothing\n'
        'define f as read json record ItemBox from file "bigfloat.json" or else nothing\n'
        'if b is not nothing:\n'
        '    print "bad_erange"\n'
        'else:\n'
        '    print "ok_erange"\n'
        'if f is not nothing:\n'
        '    print "bad_float"\n'
        'else:\n'
        '    print "ok_float"\n'
    )
    src_dir = (
        'record ItemBox:\n'
        '    n: Int\n'
        'define d as read json record ItemBox from file "adir" or else nothing\n'
        'if d is not nothing:\n'
        '    print "bad_dir"\n'
        'else:\n'
        '    print "ok_dir"\n'
    )
    for target in ("c", "cpp", "rust"):
        if not _have_target_toolchain(target):
            continue
        r1 = run_parity(src_deep, target, cwd=tmp_path)
        assert r1.returncode == 0, f"{target}: {r1.stderr}"
        assert r1.stdout.strip() == "rejected"

        r2 = run_parity(src_erange, target, cwd=tmp_path)
        assert r2.returncode == 0, f"{target}: {r2.stderr}"
        assert r2.stdout.splitlines() == ["ok_erange", "ok_float"]

        r3 = run_parity(src_dir, target, cwd=tmp_path)
        assert r3.returncode == 0, f"{target}: {r3.stderr}"
        assert r3.stdout.strip() == "ok_dir"


def test_destructive_file_ops_do_not_escape_to_source_dir(tmp_path: Path) -> None:
    src_dir = tmp_path / "src_dir"
    work_dir = tmp_path / "work_dir"
    src_dir.mkdir()
    work_dir.mkdir()
    protected = src_dir / "precious.txt"
    protected.write_text("keep me", encoding="utf-8")

    # Deleting, moving, or renaming a file that exists only in MEME_SOURCE_DIR must fail rather than mutate source_dir.
    for prog_src in (
        'delete file "precious.txt"\n',
        'move file "precious.txt" to "moved.txt"\n',
        'rename file "precious.txt" to "renamed.txt"\n',
    ):
        for target in ALL_TARGETS:
            if not _have_target_toolchain(target):
                continue
            res = run_parity(prog_src, target, source_dir=src_dir, cwd=work_dir)
            assert res.returncode != 0
            assert protected.exists()
            assert protected.read_text(encoding="utf-8") == "keep me"


def test_c_str_replace_normal_and_empty_old() -> None:
    if not _have_target_toolchain("c"):
        return
    src = (
        'define s1: String as replace "a" with "xyz" in "aba"\n'
        'define s2: String as replace "" with "-" in "hi"\n'
        'print s1\n'
        'print s2\n'
    )
    res = run_parity(src, "c")
    assert res.returncode == 0, res.stderr
    assert res.stdout.splitlines() == ["xyzbxyz", "-h-i-"]


def test_utf8_char_at_and_index_of_parity() -> None:
    src = (
        'define s: String as "café!"\n'
        'print char at 3 of s\n'
        'print index of "!" in s\n'
    )
    for target in ALL_TARGETS:
        if not _have_target_toolchain(target):
            continue
        res = run_parity(src, target)
        assert res.returncode == 0, f"{target}: {res.stderr}"
        assert res.stdout.splitlines() == ["é", "4"], f"{target}: {res.stdout!r}"


def test_write_and_append_file_reject_symlinks_all_targets(tmp_path: Path) -> None:
    victim = tmp_path / "victim.txt"
    victim.write_text("DO_NOT_OVERWRITE", encoding="utf-8")
    src_file = tmp_path / "src.txt"
    src_file.write_text("copied payload", encoding="utf-8")
    link_live = tmp_path / "link_live.txt"
    os.symlink(victim, link_live)
    link_dangling = tmp_path / "link_dangling.txt"
    os.symlink(tmp_path / "nonexistent_target.txt", link_dangling)

    for op_src in (
        'write file "link_live.txt" with "pwned"\n',
        'write file "link_dangling.txt" with "pwned"\n',
        'append "pwned" to file "link_live.txt"\n',
        'append "pwned" to file "link_dangling.txt"\n',
        'copy file "src.txt" to "link_live.txt"\n',
        'copy file "src.txt" to "link_dangling.txt"\n',
        (
            'record Item:\n'
            '    name: String\n'
            'define it as Item(name="x")\n'
            'write it as json to file "link_live.txt"\n'
        ),
    ):
        for target in ALL_TARGETS:
            if not _have_target_toolchain(target):
                continue
            res = run_parity(op_src, target, cwd=tmp_path)
            assert res.returncode != 0, f"{target} unexpectedly succeeded on {op_src!r}"
            assert victim.read_text(encoding="utf-8") == "DO_NOT_OVERWRITE"
            assert not (tmp_path / "nonexistent_target.txt").exists()

    # Normal write, append, and copy still work cleanly
    normal_src = (
        'write file "ok_out.txt" with "hello "\n'
        'append "world" to file "ok_out.txt"\n'
        'copy file "ok_out.txt" to "ok_copy.txt"\n'
    )
    for target in ALL_TARGETS:
        if not _have_target_toolchain(target):
            continue
        target_dir = tmp_path / f"ok_{target}"
        target_dir.mkdir(exist_ok=True)
        res = run_parity(normal_src, target, cwd=target_dir)
        assert res.returncode == 0, f"{target}: {res.stdout} {res.stderr}"
        assert (target_dir / "ok_out.txt").read_text(encoding="utf-8") == "hello world"
        assert (target_dir / "ok_copy.txt").read_text(encoding="utf-8") == "hello world"


def test_astral_utf8_char_at_and_index_of_parity() -> None:
    src = (
        'define s: String as "😀!"\n'
        'print char at 0 of s\n'
        'print index of "!" in s\n'
    )
    for target in ALL_TARGETS:
        if not _have_target_toolchain(target):
            continue
        res = run_parity(src, target)
        assert res.returncode == 0, f"{target}: {res.stderr}"
        assert res.stdout.splitlines() == ["😀", "1"], f"{target}: {res.stdout!r}"


def test_json_float_int64_upper_boundary_rejected_native(tmp_path: Path) -> None:
    bad_float_json = tmp_path / "pow2_63.json"
    bad_float_json.write_text("[9223372036854775808.0]", encoding="utf-8")
    src = (
        'define xs: Optional<List<Int>> as read json file "pow2_63.json" as List<Int> or else nothing\n'
        'if xs is nothing:\n'
        '    print "rejected_pow2_63"\n'
    )
    for target in ("c", "cpp", "rust"):
        if not _have_target_toolchain(target):
            continue
        res = run_parity(src, target, cwd=tmp_path)
        assert res.returncode == 0, f"{target}: {res.stderr}"
        assert res.stdout.strip() == "rejected_pow2_63", f"{target}: {res.stdout!r}"


def test_codegens_reject_constructed_malicious_record_and_list_identifiers() -> None:
    bad_name = "X); system('id') #"
    bad_recs = [
        ProgramIR.model_construct(
            statements=[
                RecordDefStmt.model_construct(
                    name=bad_name,
                    fields=[RecordFieldDef.model_construct(name="a", field_type="Int")],
                )
            ]
        ),
        ProgramIR.model_construct(
            statements=[
                VarDeclStmt.model_construct(
                    name="r",
                    var_type="Int",
                    value=RecordLiteralExpr.model_construct(
                        record_name=bad_name,
                        fields=[RecordFieldInit.model_construct(name="a", value=LiteralExpr(value=1, data_type="Int"))],
                    ),
                )
            ]
        ),
        ProgramIR.model_construct(
            statements=[
                VarDeclStmt.model_construct(
                    name="r",
                    var_type="Int",
                    value=ReadJsonRecordExpr.model_construct(
                        record_name=bad_name,
                        filepath=LiteralExpr(value="x.json", data_type="String"),
                    ),
                )
            ]
        ),
        ProgramIR.model_construct(
            statements=[
                VarDeclStmt.model_construct(
                    name="r",
                    var_type="List<Int>",
                    value=ReadJsonListExpr.model_construct(
                        element_type=bad_name,
                        filepath=LiteralExpr(value="x.json", data_type="String"),
                    ),
                )
            ]
        ),
        ProgramIR.model_construct(
            statements=[
                RecordDefStmt.model_construct(
                    name="SafeRec",
                    fields=[RecordFieldDef.model_construct(name="a", field_type="Int")],
                ),
                VarDeclStmt.model_construct(
                    name="r",
                    var_type=bad_name,
                    value=LiteralExpr(value="x", data_type="String"),
                ),
                WriteJsonStmt.model_construct(
                    target=VarRefExpr(name="r"),
                    filepath=LiteralExpr(value="x.json", data_type="String"),
                ),
            ]
        ),
    ]
    for bad_ir in bad_recs:
        for target in ("python", "ts"):
            with pytest.raises(ValueError):
                generate_code(bad_ir, target)


def test_intermediate_symlink_dir_blocked_in_verifier_and_lockfile(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    secret_mod = outside / "secret_mod.meme"
    secret_mod.write_text('function secret() -> Int:\n    return 1\n', encoding="utf-8")
    proj = tmp_path / "proj"
    proj.mkdir()
    os.symlink(outside, proj / "linked_sub")

    bad_mod = ImportStmt.model_construct(module="linked_sub/secret_mod")
    ir = ProgramIR.model_construct(statements=[bad_mod])
    with pytest.raises(StaticVerificationError):
        verify_program(ir, source_path=str(proj / "main.meme"))

    main_file = proj / "main.meme"
    main_file.write_text('print "ok"\n', encoding="utf-8")
    mgr = LockfileManager(proj / "build.lock")
    entry = LockEntry(
        source_sha256=mgr.compute_source_hash('print "ok"\n'),
        provider="heuristic",
        ir=ProgramIR(statements=[PrintStmt(expressions=[LiteralExpr(value="ok", data_type="String")])]),
        module_files={"linked_sub/secret_mod.meme": mgr.compute_source_hash(secret_mod.read_text(encoding="utf-8"))},
    )
    assert not mgr._check_module_files(entry, str(main_file))
