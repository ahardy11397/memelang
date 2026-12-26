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


def test_c_and_cpp_trigraph_escaping_prevents_code_injection() -> None:
    payload = '??/' + ', 0); exit(42); //'
    ir = ProgramIR(
        statements=[
            PrintStmt(expressions=[LiteralExpr(value=payload, data_type="String")]),
        ]
    )
    for target in ("c", "cpp"):
        code = generate_code(ir, target)
        assert "??" not in code, f"{target} emitted raw trigraph sequence in generated source"
    if _have_target_toolchain("c"):
        src = 'define x: String as "??/" + ", 0); exit(42); //"\nprint x\n'
        res = run_parity(src, "c")
        assert res.returncode == 0, res.stderr
        assert res.stdout.strip() == payload


def test_c_or_else_statement_expr_does_not_shadow_user_vars() -> None:
    if not _have_target_toolchain("c"):
        return
    src = (
        'define _o: String as "safe_o"\n'
        'define _val: Int as 77\n'
        'define _o_int: Int as 99\n'
        'print integer value of "bad" or else _val\n'
        'print read string from file "nonexistent_shadow.txt" or else _o\n'
        'print environment variable "MEME_NONEXISTENT_SHADOW" or else _o\n'
        'define opt_i: Optional<Int> as nothing\n'
        'print value of opt_i or else _o_int\n'
    )
    res = run_parity(src, "c")
    assert res.returncode == 0, res.stderr
    assert res.stdout.splitlines() == ["77", "safe_o", "safe_o", "99"]


def test_batch1_c_assert_trigraph_escaping(tmp_path: Path) -> None:
    from memelang.ir.schema import AssertStmt, BinaryOpExpr

    ir = ProgramIR(
        statements=[
            AssertStmt(
                condition=BinaryOpExpr(
                    left=LiteralExpr(value=1, data_type="Int"),
                    op="==",
                    right=LiteralExpr(value=2, data_type="Int"),
                ),
                source_line=1,
                source_text='assert "??=" == "??)"',
            )
        ]
    )
    c_src = generate_code(ir, "c")
    assert "??=" not in c_src
    assert "??)" not in c_src

    if _have_target_toolchain("c"):
        import subprocess

        c_file = tmp_path / "assert_trigraph.c"
        bin_file = tmp_path / "assert_trigraph_bin"
        c_file.write_text(c_src, encoding="utf-8")
        comp = subprocess.run(
            ["gcc", "-std=c11", "-trigraphs", "-Wall", "-Wextra", "-Werror", str(c_file), "-o", str(bin_file), "-lm"],
            capture_output=True,
            text=True,
        )
        assert comp.returncode == 0, comp.stderr
        run = subprocess.run([str(bin_file)], capture_output=True, text=True)
        assert run.returncode != 0
        assert "??=" in (run.stdout + run.stderr)


def test_batch1_abs_symlink_ancestor_and_delete_file_hardening(tmp_path: Path) -> None:
    real_dir = tmp_path / "real_dir"
    real_dir.mkdir()
    inside = real_dir / "inside.txt"
    inside.write_text("KEEP", encoding="utf-8")
    dir_link = tmp_path / "dir_link"
    os.symlink(real_dir, dir_link)

    victim = tmp_path / "victim.txt"
    victim.write_text("SAFE", encoding="utf-8")
    file_link = tmp_path / "file_link.txt"
    os.symlink(victim, file_link)

    abs_dir_link = dir_link.as_posix()
    bad_programs = [
        f'write file "{abs_dir_link}/escaped.txt" with "pwned"\n',
        f'create directory "{abs_dir_link}/nested"\n',
        f'append "pwned" to file "{abs_dir_link}/inside.txt"\n',
        f'delete file "{abs_dir_link}/inside.txt"\n',
        'delete file "file_link.txt"\n',
        'delete file "dir_link/inside.txt"\n',
        'delete file "real_dir"\n',
        'delete file "real_dir/"\n',
        'delete file "   "\n',
    ]

    for target in ("c", "python"):
        if not _have_target_toolchain(target):
            continue
        for prog_src in bad_programs:
            res = run_parity(prog_src, target, cwd=tmp_path)
            assert res.returncode != 0, f"{target} unexpectedly succeeded on {prog_src!r}"
            assert inside.read_text(encoding="utf-8") == "KEEP"
            assert victim.read_text(encoding="utf-8") == "SAFE"
            assert os.path.lexists(file_link)
            assert real_dir.exists()
            assert not (real_dir / "escaped.txt").exists()
            assert not (real_dir / "nested").exists()

        reg = tmp_path / f"del_{target}.txt"
        reg.write_text("bye", encoding="utf-8")
        ok = run_parity(f'delete file "{reg.name}"\n', target, cwd=tmp_path)
        assert ok.returncode == 0, ok.stderr
        assert not reg.exists()

        if os.path.realpath(tmp_path) == os.path.abspath(tmp_path):
            reg_abs = tmp_path / f"del_abs_{target}.txt"
            reg_abs.write_text("bye", encoding="utf-8")
            ok_abs = run_parity(f'delete file "{reg_abs.as_posix()}"\n', target, cwd=tmp_path)
            assert ok_abs.returncode == 0, ok_abs.stderr
            assert not reg_abs.exists()


def test_batch1_c_read_json_list_invalid_element_type_rejected() -> None:
    bad_expr = ReadJsonListExpr.model_construct(
        filepath=LiteralExpr(value="data.json", data_type="String"),
        element_type="Record",
    )
    ir = ProgramIR(
        statements=[
            VarDeclStmt(name="xs", var_type="List<String>", value=bad_expr),
        ]
    )
    with pytest.raises(ValueError, match="Unsupported ReadJsonList"):
        generate_code(ir, "c")


def _compile_target_run_cmd(ir: ProgramIR, target: TargetLang, build_dir: Path) -> list[str]:
    import subprocess
    from memelang.runner.executor import _TARGET_RECIPES, _format_cmd, _tsc_bin

    build_dir.mkdir(parents=True, exist_ok=True)
    code = generate_code(ir, target)
    recipe = _TARGET_RECIPES[target]
    src_path = build_dir / recipe.source_name
    src_path.write_text(code, encoding="utf-8")
    subs = {
        "src": src_path,
        "bin": build_dir / (recipe.bin_name or recipe.run_name),
        "run": build_dir / recipe.run_name,
        "tmp": build_dir,
        "tsc": _tsc_bin(),
    }
    if recipe.compile_cmd is not None:
        comp = subprocess.run(
            _format_cmd(recipe.compile_cmd, subs),
            capture_output=True,
            text=True,
            timeout=60.0,
        )
        assert comp.returncode == 0, f"{target} compile failed:\n{comp.stderr}\n{comp.stdout}"
    return _format_cmd(recipe.run_cmd, subs)


def test_batch2_fs_hardening_all_targets(tmp_path: Path) -> None:
    import subprocess
    from memelang.analyzer.verifier import verify_synthesis
    from memelang.llm.heuristic import HeuristicProvider

    dispatcher_src = (
        "define op: String as argument 1\n"
        "define p1: String as argument 2\n"
        "define p2: String as argument 3\n"
        'if op == "mkdir":\n'
        "    create directory p1\n"
        'if op == "write":\n'
        "    write file p1 with p2\n"
        'if op == "append":\n'
        "    append p2 to file p1\n"
        'if op == "copy":\n'
        "    copy file p1 to p2\n"
        'if op == "move":\n'
        "    move file p1 to p2\n"
        'if op == "rename":\n'
        "    rename file p1 to p2\n"
        'if op == "delete":\n'
        "    delete file p1\n"
    )
    outcome = verify_synthesis(HeuristicProvider().synthesize(dispatcher_src))
    assert outcome.program is not None

    work = tmp_path / "work"
    work.mkdir()
    real_dir = work / "real_dir"
    real_dir.mkdir()
    inside = real_dir / "inside.txt"
    inside.write_text("KEEP", encoding="utf-8")
    dir_link = work / "dir_link"
    os.symlink(real_dir, dir_link)

    victim = work / "victim.txt"
    victim.write_text("SAFE", encoding="utf-8")
    link_file = work / "link_file.txt"
    os.symlink(victim, link_file)

    move_src = work / "move_src.txt"
    move_src.write_text("payload", encoding="utf-8")
    rename_src = work / "rename_src.txt"
    rename_src.write_text("rn_payload", encoding="utf-8")

    abs_dir_link = dir_link.as_posix()
    bad_cases = [
        ("mkdir", "victim.txt", ""),
        ("mkdir", "victim.txt/sub", ""),
        ("mkdir", "dir_link", ""),
        ("mkdir", "dir_link/nested", ""),
        ("mkdir", f"{abs_dir_link}/nested", ""),
        ("write", "dir_link/escaped.txt", "pwned"),
        ("write", f"{abs_dir_link}/escaped.txt", "pwned"),
        ("write", "real_dir/", "pwned"),
        ("write", "   ", "pwned"),
        ("append", "dir_link/inside.txt", "pwned"),
        ("append", "dir_link/escaped.txt", "pwned"),
        ("append", f"{abs_dir_link}/inside.txt", "pwned"),
        ("append", "real_dir/", "pwned"),
        ("append", "link_file.txt", "pwned"),
        ("copy", "move_src.txt", "dir_link/escaped.txt"),
        ("copy", "move_src.txt", "real_dir/"),
        ("copy", "move_src.txt", "link_file.txt"),
        ("move", "move_src.txt", "link_file.txt"),
        ("move", "move_src.txt", "dir_link/escaped.txt"),
        ("move", "move_src.txt", "real_dir/"),
        ("move", "dir_link/inside.txt", "moved_out.txt"),
        ("rename", "rename_src.txt", "link_file.txt"),
        ("rename", "rename_src.txt", "../escaped.txt"),
        ("rename", "rename_src.txt", "/tmp/escaped.txt"),
        ("rename", "rename_src.txt", "real_dir/escaped.txt"),
        ("rename", "rename_src.txt", "."),
        ("rename", "rename_src.txt", ".."),
        ("rename", "rename_src.txt", ""),
        ("rename", "rename_src.txt", "a\\b"),
        ("rename", "dir_link/inside.txt", "rn2.txt"),
        ("delete", "file_link_missing", ""),
        ("delete", "link_file.txt", ""),
        ("delete", "dir_link/inside.txt", ""),
        ("delete", f"{abs_dir_link}/inside.txt", ""),
        ("delete", "real_dir", ""),
        ("delete", "real_dir/", ""),
        ("delete", "   ", ""),
    ]

    builds_root = tmp_path / "builds"
    for target in ALL_TARGETS:
        if not _have_target_toolchain(target):
            continue
        run_cmd = _compile_target_run_cmd(outcome.program, target, builds_root / target)

        for op, p1, p2 in bad_cases:
            res = subprocess.run(
                [*run_cmd, op, p1, p2],
                cwd=work,
                capture_output=True,
                text=True,
                timeout=15.0,
            )
            assert res.returncode != 0, f"{target} unexpectedly succeeded on {(op, p1, p2)!r}: {res.stdout}"
            assert inside.read_text(encoding="utf-8") == "KEEP"
            assert victim.read_text(encoding="utf-8") == "SAFE"
            assert move_src.read_text(encoding="utf-8") == "payload"
            assert rename_src.read_text(encoding="utf-8") == "rn_payload"
            assert os.path.lexists(link_file)
            assert not (real_dir / "nested").exists()
            assert not (real_dir / "escaped.txt").exists()
            assert not (work / "moved_out.txt").exists()
            assert not (real_dir / "rn2.txt").exists()

        # Positive round-trip per target in its own subdirectory
        ok_dir = tmp_path / f"pos_{target}"
        ok_dir.mkdir()
        pos_ops = [
            ("mkdir", "   ", ""),
            ("mkdir", f"sub_{target}/deep", ""),
            ("write", f"sub_{target}/deep/a.txt", "hello "),
            ("append", f"sub_{target}/deep/a.txt", "world"),
            ("copy", f"sub_{target}/deep/a.txt", f"sub_{target}/deep/b.txt"),
            ("rename", f"sub_{target}/deep/b.txt", "c.txt"),
            ("move", f"sub_{target}/deep/c.txt", f"sub_{target}/d.txt"),
        ]
        for op, p1, p2 in pos_ops:
            res = subprocess.run([*run_cmd, op, p1, p2], cwd=ok_dir, capture_output=True, text=True, timeout=15.0)
            assert res.returncode == 0, f"{target} positive {(op, p1, p2)!r} failed: {res.stdout} {res.stderr}"
        assert (ok_dir / f"sub_{target}" / "deep" / "a.txt").read_text(encoding="utf-8") == "hello world"
        assert (ok_dir / f"sub_{target}" / "d.txt").read_text(encoding="utf-8") == "hello world"
        assert not (ok_dir / f"sub_{target}" / "deep" / "b.txt").exists()
        assert not (ok_dir / f"sub_{target}" / "deep" / "c.txt").exists()

        for del_target in (f"sub_{target}/deep/a.txt", f"sub_{target}/d.txt"):
            res = subprocess.run([*run_cmd, "delete", del_target, ""], cwd=ok_dir, capture_output=True, text=True, timeout=15.0)
            assert res.returncode == 0, f"{target} delete {del_target!r} failed: {res.stdout} {res.stderr}"
            assert not (ok_dir / del_target).exists()


def test_batch2_cpp_and_rust_assert_escaping(tmp_path: Path) -> None:
    import subprocess
    from memelang.ir.schema import AssertStmt, BinaryOpExpr

    ir = ProgramIR(
        statements=[
            AssertStmt(
                condition=BinaryOpExpr(
                    left=LiteralExpr(value=1, data_type="Int"),
                    op="==",
                    right=LiteralExpr(value=2, data_type="Int"),
                ),
                source_line=1,
                source_text='assert "??=" == "??)" \x01\x1b',
            )
        ]
    )

    cpp_src = generate_code(ir, "cpp")
    assert "??=" not in cpp_src
    assert "??)" not in cpp_src
    if _have_target_toolchain("cpp"):
        cpp_file = tmp_path / "assert_trigraph.cpp"
        cpp_bin = tmp_path / "assert_trigraph_cpp_bin"
        cpp_file.write_text(cpp_src, encoding="utf-8")
        comp = subprocess.run(
            ["g++", "-std=c++20", "-trigraphs", "-Wall", "-Wextra", "-Werror", str(cpp_file), "-o", str(cpp_bin)],
            capture_output=True,
            text=True,
        )
        assert comp.returncode == 0, comp.stderr
        run = subprocess.run([str(cpp_bin)], capture_output=True, text=True)
        assert run.returncode != 0
        assert "??=" in (run.stdout + run.stderr)

    rust_src = generate_code(ir, "rust")
    assert "\\u0001" not in rust_src
    assert "\\u001b" not in rust_src
    if _have_target_toolchain("rust"):
        rs_file = tmp_path / "assert_ctrl.rs"
        rs_bin = tmp_path / "assert_ctrl_rs_bin"
        rs_file.write_text(rust_src, encoding="utf-8")
        comp = subprocess.run(
            ["rustc", "--edition=2021", "-D", "warnings", str(rs_file), "-o", str(rs_bin)],
            capture_output=True,
            text=True,
        )
        assert comp.returncode == 0, comp.stderr
        run = subprocess.run([str(rs_bin)], capture_output=True, text=True)
        assert run.returncode != 0
        assert "ASSERT FAILED" in (run.stdout + run.stderr)


@pytest.mark.parametrize("target", ALL_TARGETS)
def test_batch2_read_json_list_and_field_validation_all_targets(target: TargetLang) -> None:
    bad_expr = ReadJsonListExpr.model_construct(
        filepath=LiteralExpr(value="data.json", data_type="String"),
        element_type="Record",
    )
    ir = ProgramIR(
        statements=[
            VarDeclStmt(name="xs", var_type="List<String>", value=bad_expr),
        ]
    )
    with pytest.raises(ValueError, match="Unsupported ReadJsonList"):
        generate_code(ir, target)

    bad_rec_ir = ProgramIR.model_construct(
        statements=[
            RecordDefStmt.model_construct(
                name="SafeRec",
                fields=[RecordFieldDef.model_construct(name="bad; field", field_type="Int")],
            ),
            VarDeclStmt.model_construct(
                name="r",
                var_type="Optional<SafeRec>",
                value=ReadJsonRecordExpr.model_construct(
                    record_name="SafeRec",
                    filepath=LiteralExpr(value="x.json", data_type="String"),
                ),
            ),
        ]
    )
    with pytest.raises(ValueError, match="Invalid Memelang identifier"):
        generate_code(bad_rec_ir, target)


@pytest.mark.parametrize("target", ALL_TARGETS)
def test_batch2_read_line_unbuffered_mixed_and_closed_stdin(target: TargetLang, tmp_path: Path) -> None:
    if not _have_target_toolchain(target):
        pytest.skip(f"{target} toolchain not installed")
    import subprocess
    from memelang.ir.schema import OptionalIsNothingExpr, ReadInputExpr, ReadLineOptExpr, RunInteractiveExpr

    ir = verify_program(
        ProgramIR(
            statements=[
                VarDeclStmt(name="a", var_type="String", value=ReadInputExpr(prompt="P1:", target_type="String")),
                VarDeclStmt(
                    name="rc",
                    var_type="Optional<Int>",
                    value=RunInteractiveExpr(
                        argv=LiteralExpr(value="cat", data_type="String")  # replaced below
                        if False
                        else __import__("memelang.ir.schema", fromlist=["ListLiteralExpr"]).ListLiteralExpr(
                            elements=[LiteralExpr(value="cat", data_type="String")],
                            element_type="String",
                        )
                    ),
                ),
                VarDeclStmt(
                    name="b",
                    var_type="Optional<String>",
                    value=ReadLineOptExpr(prompt="P2:", default_val=LiteralExpr(value="", data_type="String").model_copy() if False else __import__("memelang.ir.schema", fromlist=["OptionalNoneExpr"]).OptionalNoneExpr()),
                ),
                PrintStmt(expressions=[VarRefExpr(name="a")]),
                PrintStmt(expressions=[OptionalIsNothingExpr(target=VarRefExpr(name="b"))]),
            ]
        )
    )
    res = execute_ir(ir, target, stdin_text="line1\nline2\n", quiet_prompts=True, cwd=tmp_path)
    assert res.returncode == 0, res.stderr
    assert res.stdout == "line2\nline1\ntrue\n"

    # Also test ReadInputExpr + ReadLineOptExpr cleanly handles closed stdin (fd 0 closed) without panic/hang
    closed_ir = verify_program(
        ProgramIR(
            statements=[
                VarDeclStmt(name="a", var_type="String", value=ReadInputExpr(prompt="", target_type="String")),
                VarDeclStmt(
                    name="b",
                    var_type="Optional<String>",
                    value=ReadLineOptExpr(
                        prompt="",
                        default_val=__import__("memelang.ir.schema", fromlist=["OptionalNoneExpr"]).OptionalNoneExpr(),
                    ),
                ),
                PrintStmt(expressions=[VarRefExpr(name="a"), OptionalIsNothingExpr(target=VarRefExpr(name="b"))]),
            ]
        )
    )
    run_cmd = _compile_target_run_cmd(closed_ir, target, tmp_path / f"closed_{target}")
    closed_run = subprocess.run(
        ["sh", "-c", 'exec 0<&-; "$@"', "meme", *run_cmd],
        capture_output=True,
        text=True,
        timeout=10.0,
    )
    assert closed_run.returncode == 0, closed_run.stderr
    assert closed_run.stdout == " true\n"


def test_batch2_cpp_fifo_and_spawn_closed_fd_alias(tmp_path: Path) -> None:
    if not _have_target_toolchain("cpp"):
        pytest.skip("g++ not installed")
    import subprocess
    from memelang.ir.schema import (
        AppendFileStmt,
        CopyFileStmt,
        OptionalIsNothingExpr,
        OptionalNoneExpr,
        ReadFileStringExpr,
        RunCommandExpr,
        ListLiteralExpr,
        WriteFileStmt,
    )

    fifo_path = tmp_path / "test.fifo"
    os.mkfifo(fifo_path)

    read_fifo_ir = verify_program(
        ProgramIR(
            statements=[
                RecordDefStmt(name="Item", fields=[RecordFieldDef(name="n", field_type="Int")]),
                VarDeclStmt(
                    name="s",
                    var_type="String",
                    value=ReadFileStringExpr(
                        filepath=LiteralExpr(value="test.fifo", data_type="String"),
                        default_val=LiteralExpr(value="fifo_fb", data_type="String"),
                    ),
                ),
                VarDeclStmt(
                    name="r",
                    var_type="Optional<Item>",
                    value=ReadJsonRecordExpr(
                        record_name="Item",
                        filepath=LiteralExpr(value="test.fifo", data_type="String"),
                        default_val=OptionalNoneExpr(),
                    ),
                ),
                PrintStmt(expressions=[VarRefExpr(name="s"), OptionalIsNothingExpr(target=VarRefExpr(name="r"))]),
            ]
        )
    )
    res_read = execute_ir(read_fifo_ir, "cpp", cwd=tmp_path, timeout_sec=5.0)
    assert res_read.returncode == 0, res_read.stderr
    assert res_read.stdout.strip() == "fifo_fb true"

    for write_stmt in (
        AppendFileStmt(
            filepath=LiteralExpr(value="test.fifo", data_type="String"),
            content=LiteralExpr(value="x", data_type="String"),
        ),
        CopyFileStmt(
            src=LiteralExpr(value="test.fifo", data_type="String"),
            dst=LiteralExpr(value="out.txt", data_type="String"),
        ),
    ):
        res_w = execute_ir(verify_program(ProgramIR(statements=[write_stmt])), "cpp", cwd=tmp_path, timeout_sec=5.0)
        assert res_w.returncode != 0
        assert not (tmp_path / "out.txt").exists()

    # Closed fd 0 and fd 2 forces out_pipe[1] / err_pipe[1] aliasing with stdio unless _meme_dup_above_stdio shifts them
    spawn_ir = verify_program(
        ProgramIR(
            statements=[
                VarDeclStmt(
                    name="res",
                    var_type="Optional<ProcessResult>",
                    value=RunCommandExpr(
                        argv=ListLiteralExpr(
                            elements=[
                                LiteralExpr(value="sh", data_type="String"),
                                LiteralExpr(value="-c", data_type="String"),
                                LiteralExpr(value="printf out_ok; printf err_ok >&2", data_type="String"),
                            ],
                            element_type="String",
                        )
                    ),
                ),
                WriteFileStmt(
                    filepath=LiteralExpr(value="spawn_out.txt", data_type="String"),
                    content=__import__("memelang.ir.schema", fromlist=["RecordFieldExpr"]).RecordFieldExpr(
                        target=__import__("memelang.ir.schema", fromlist=["OptionalUnwrapExpr"]).OptionalUnwrapExpr(
                            target=VarRefExpr(name="res")
                        ),
                        field_name="stdout",
                    ),
                ),
                WriteFileStmt(
                    filepath=LiteralExpr(value="spawn_err.txt", data_type="String"),
                    content=__import__("memelang.ir.schema", fromlist=["RecordFieldExpr"]).RecordFieldExpr(
                        target=__import__("memelang.ir.schema", fromlist=["OptionalUnwrapExpr"]).OptionalUnwrapExpr(
                            target=VarRefExpr(name="res")
                        ),
                        field_name="stderr",
                    ),
                ),
            ]
        )
    )
    cpp_cmd = _compile_target_run_cmd(spawn_ir, "cpp", tmp_path / "cpp_alias_build")
    alias_run = subprocess.run(
        ["sh", "-c", 'exec 0<&- 2>&-; "$@"', "meme", *cpp_cmd],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=10.0,
    )
    assert alias_run.returncode == 0, alias_run.stderr
    assert (tmp_path / "spawn_out.txt").read_text(encoding="utf-8") == "out_ok"
    assert (tmp_path / "spawn_err.txt").read_text(encoding="utf-8") == "err_ok"


def test_batch2_ts_nonblocking_eagain_and_maxbuffer(tmp_path: Path) -> None:
    if not _have_target_toolchain("ts"):
        pytest.skip("node/tsc not installed")
    import subprocess
    from memelang.ir.schema import ListLiteralExpr, OptionalIsNothingExpr, OptionalNoneExpr, ReadLineOptExpr, RunCommandExpr

    ir_read = verify_program(
        ProgramIR(
            statements=[
                VarDeclStmt(
                    name="ln",
                    var_type="Optional<String>",
                    value=ReadLineOptExpr(prompt="", default_val=OptionalNoneExpr()),
                ),
                PrintStmt(expressions=[OptionalIsNothingExpr(target=VarRefExpr(name="ln"))]),
            ]
        )
    )
    ts_cmd = _compile_target_run_cmd(ir_read, "ts", tmp_path / "ts_eagain")

    # Pass a non-blocking pipe read-end (empty, writer kept open in parent) on fd 0 -> readSync gets EAGAIN.
    r_fd, w_fd = os.pipe()
    os.set_blocking(r_fd, False)
    try:
        res = subprocess.run(
            ts_cmd,
            stdin=r_fd,
            capture_output=True,
            text=True,
            timeout=3.0,
        )
        assert res.returncode == 0, res.stderr
        assert res.stdout.strip() == "true"
    finally:
        os.close(r_fd)
        os.close(w_fd)

    # Verify maxBuffer: Infinity handles >64 MiB output without ENOBUFS spoofing `nothing`
    ir_cmd = verify_program(
        ProgramIR(
            statements=[
                VarDeclStmt(
                    name="r",
                    var_type="Optional<ProcessResult>",
                    value=RunCommandExpr(
                        argv=ListLiteralExpr(
                            elements=[
                                LiteralExpr(value="node", data_type="String"),
                                LiteralExpr(
                                    value="-e",
                                    data_type="String",
                                ),
                                LiteralExpr(
                                    value="process.stdout.write(Buffer.alloc(65 * 1024 * 1024, 65))",
                                    data_type="String",
                                ),
                            ],
                            element_type="String",
                        )
                    ),
                ),
                PrintStmt(expressions=[OptionalIsNothingExpr(target=VarRefExpr(name="r"))]),
            ]
        )
    )
    ts_src = generate_code(ir_cmd, "ts")
    assert "maxBuffer: Infinity" in ts_src
    res_big = execute_ir(ir_cmd, "ts", cwd=tmp_path, timeout_sec=15.0)
    assert res_big.returncode == 0, res_big.stderr
    assert res_big.stdout.strip() == "false"



