"""Compiler warning cleanliness and target-specific low-level Wave S1 checks (C11, C++20, Rust)."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess

import pytest

from conftest import run_parity
from memelang.analyzer.verifier import verify_program, verify_synthesis
from memelang.codegen import TargetLang, generate_code
from memelang.ir.schema import (
    ArgAtExpr,
    AssertStmt,
    BinaryOpExpr,
    ChangeDirStmt,
    IfStmt,
    ListLiteralExpr,
    LiteralExpr,
    OptionalIsNothingExpr,
    PrintStmt,
    ProgramIR,
    ReadLineOptExpr,
    RunCommandExpr,
    RunInteractiveExpr,
    SetEnvVarStmt,
    StringLengthExpr,
    TryChangeDirExpr,
    VarDeclStmt,
    VarRefExpr,
)
from memelang.llm.heuristic import HeuristicProvider

NATIVE_WARN_TARGETS: tuple[TargetLang, ...] = ("c", "cpp", "rust")


def _require_compiler(target: TargetLang) -> None:
    if target == "c" and shutil.which("gcc") is None:
        pytest.skip("gcc not installed")
    if target == "cpp" and shutil.which("g++") is None:
        pytest.skip("g++ not installed")
    if target == "rust" and shutil.which("rustc") is None:
        pytest.skip("rustc not installed")


def _assert_c_wall_clean(ir: ProgramIR, tmp_path: Path, name: str = "check.c") -> None:
    if shutil.which("gcc") is None:
        return
    c_code = generate_code(ir, "c")
    c_file = tmp_path / name
    c_file.write_text(c_code, encoding="utf-8")
    comp = subprocess.run(
        ["gcc", "-std=c11", "-fsyntax-only", "-Wall", "-Wextra", "-Werror", str(c_file)],
        capture_output=True,
        text=True,
    )
    assert comp.returncode == 0, f"gcc failed:\n{comp.stderr}"
    assert comp.stderr.strip() == "", f"gcc emitted warnings:\n{comp.stderr}"


def _assert_cpp_wall_clean(ir: ProgramIR, tmp_path: Path, name: str = "check.cpp") -> None:
    if shutil.which("g++") is None:
        return
    cpp_code = generate_code(ir, "cpp")
    cpp_file = tmp_path / name
    cpp_file.write_text(cpp_code, encoding="utf-8")
    comp = subprocess.run(
        ["g++", "-std=c++20", "-fsyntax-only", "-Wall", "-Wextra", "-Werror", str(cpp_file)],
        capture_output=True,
        text=True,
    )
    assert comp.returncode == 0, f"g++ failed:\n{comp.stderr}"
    assert comp.stderr.strip() == "", f"g++ emitted warnings:\n{comp.stderr}"


def _assert_rust_warn_clean(ir: ProgramIR, tmp_path: Path, name: str = "check.rs") -> None:
    if shutil.which("rustc") is None:
        return
    rs_code = generate_code(ir, "rust")
    rs_file = tmp_path / name
    rs_file.write_text(rs_code, encoding="utf-8")
    bin_file = tmp_path / (name.removesuffix(".rs") + "_bin")
    comp = subprocess.run(
        ["rustc", "--edition=2021", "-D", "warnings", "-O", str(rs_file), "-o", str(bin_file)],
        capture_output=True,
        text=True,
    )
    assert comp.returncode == 0, f"rustc failed:\n{comp.stderr}"
    assert comp.stderr.strip() == "", f"rustc emitted warnings:\n{comp.stderr}"


def _assert_target_warn_clean(
    ir: ProgramIR, target: TargetLang, tmp_path: Path, stem: str
) -> None:
    if target == "c":
        _assert_c_wall_clean(ir, tmp_path, f"{stem}.c")
    elif target == "cpp":
        _assert_cpp_wall_clean(ir, tmp_path, f"{stem}.cpp")
    elif target == "rust":
        _assert_rust_warn_clean(ir, tmp_path, f"{stem}.rs")


def test_batch1_c_header_gating_and_wall_clean(tmp_path: Path) -> None:
    plain_ir = ProgramIR(
        statements=[PrintStmt(expressions=[LiteralExpr(value="hi", data_type="String")])]
    )
    plain_c = generate_code(plain_ir, "c")
    assert "#include <poll.h>" not in plain_c
    assert "#include <sys/wait.h>" not in plain_c
    assert "#include <signal.h>" not in plain_c

    rich_src = (
        "record Item:\n"
        "    name: String\n"
        "    count: Int\n"
        'define line0: String as read String with prompt ""\n'
        'define line1 as read line or else "fallback"\n'
        'define cmd_res as run command ["printf", "ok"]\n'
        'define rc as run interactive ["true"]\n'
        'write file "sample.txt" with "a\\nb"\n'
        'define s1 as read string from file "sample.txt"\n'
        'define s2 as read string from file "missing.txt" or else "none"\n'
        'define l1 as read lines from file "sample.txt"\n'
        'define l2 as read lines from file "missing.txt" or else nothing\n'
        'define item as Item(name="n", count=1)\n'
        'write item as json to file "item.json"\n'
        'define r1 as read json record Item from file "item.json" or else nothing\n'
        'define items as [item]\n'
        'write items as json to file "items.json"\n'
        'define rs as read json records Item from file "items.json" or else nothing\n'
        'write file "nums.json" with "[1, 2, 3]"\n'
        'define xs as read json file "nums.json" as List<Int>\n'
        'delete file "sample.txt"\n'
        "print line0, line1, s1, s2, length of l1, length of xs\n"
    )
    rich_ir = ProgramIR(statements=list(HeuristicProvider().synthesize(rich_src).items))
    rich_ir.statements.append(
        AssertStmt(
            condition=BinaryOpExpr(
                left=LiteralExpr(value=1, data_type="Int"),
                op="==",
                right=LiteralExpr(value=1, data_type="Int"),
            ),
            source_line=1,
            source_text='assert "??=" == "??="',
        )
    )
    rich_c = generate_code(rich_ir, "c")
    assert "#include <poll.h>" in rich_c
    assert "#include <sys/wait.h>" in rich_c
    assert "#include <signal.h>" in rich_c

    if shutil.which("gcc"):
        _assert_c_wall_clean(rich_ir, tmp_path, "batch1_rich.c")


@pytest.mark.parametrize("target", NATIVE_WARN_TARGETS)
def test_declaration_ordering_process_result_and_shadowing_warnings(
    target: TargetLang, tmp_path: Path
) -> None:
    _require_compiler(target)

    # 1. Program using run command with NO user records
    src_no_rec = (
        'define res as run command ["printf", "solo"]\n'
        "if res is not nothing:\n"
        "    print (value of res).stdout\n"
    )

    # 2. Program using run command WITH user records (ProcessResult & Optional<ProcessResult> fields)
    src_with_rec = (
        "record Job:\n"
        "    label: String\n"
        "    result: ProcessResult\n"
        "    opt_res: Optional<ProcessResult>\n"
        "record Other:\n"
        "    n: Int\n"
        'define res as run command ["printf", "withrec"]\n'
        "define o as Other(n=42)\n"
        "if res is not nothing:\n"
        '    define j as Job(label="build", result=value of res, opt_res=res)\n'
        "    print j.label, j.result.exit_code, j.result.stdout, o.n\n"
        "    if j.opt_res is not nothing:\n"
        "        print (value of j.opt_res).stdout\n"
    )

    # 3. Standalone ProcessResult + List<ProcessResult> + JSON roundtrip WITHOUT run command
    src_standalone = (
        'define r as ProcessResult(exit_code=0, stdout="ok", stderr="")\n'
        'define r2 as ProcessResult(exit_code=0, stdout="ok", stderr="")\n'
        "define list rs as [r]\n"
        'write r as json to file "pr.json"\n'
        'define pr_back as read json record ProcessResult from file "pr.json" or else nothing\n'
        'write rs as json to file "prs.json"\n'
        'define prs_back as read json records ProcessResult from file "prs.json" or else nothing\n'
        "print r.exit_code, r.stdout, length of rs, r == r2\n"
        "print r\n"
        "if pr_back is not nothing:\n"
        "    print (value of pr_back) == r\n"
        "if prs_back is not nothing:\n"
        "    print length of (value of prs_back)\n"
    )

    # 4. User variable shadowing around ReadLineOptExpr + RunCommandExpr
    src_shadow = (
        'define _o as "user_o"\n'
        'define _meme_o_1 as "user_meme_o_1"\n'
        'define sys as "user_sys"\n'
        'define any as "user_any"\n'
        'define stdin as "user_stdin"\n'
        'define stdout as "user_stdout"\n'
        'define stderr as "user_stderr"\n'
        'define r as run command ["printf", "ok"]\n'
        'define ln as read line or else _o + ":" + _meme_o_1\n'
        "print sys, any, stdin, stdout, stderr, ln\n"
        "if r is not nothing:\n"
        "    print (value of r).stdout\n"
    )

    for idx, src in enumerate((src_no_rec, src_with_rec, src_standalone, src_shadow)):
        prog = verify_synthesis(HeuristicProvider().synthesize(src)).program
        assert prog is not None
        _assert_target_warn_clean(prog, target, tmp_path, f"decl_{idx}")

    # Verify runtime execution of Job record with ProcessResult & Optional<ProcessResult> fields
    rec_prog = verify_synthesis(HeuristicProvider().synthesize(src_with_rec)).program
    assert rec_prog is not None
    if target == "c":
        bin_path = tmp_path / "decl_rec_c_bin"
        c_file = tmp_path / "decl_1.c"
        comp = subprocess.run(
            ["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", str(c_file), "-o", str(bin_path), "-lm"],
            capture_output=True,
            text=True,
        )
        assert comp.returncode == 0, comp.stderr
    elif target == "cpp":
        bin_path = tmp_path / "decl_rec_cpp_bin"
        cpp_file = tmp_path / "decl_1.cpp"
        comp = subprocess.run(
            ["g++", "-std=c++20", "-Wall", "-Wextra", "-Werror", str(cpp_file), "-o", str(bin_path)],
            capture_output=True,
            text=True,
        )
        assert comp.returncode == 0, comp.stderr
    else:
        bin_path = tmp_path / "decl_1_bin"
    rec_run = subprocess.run([str(bin_path)], capture_output=True, text=True, timeout=15.0)
    assert rec_run.returncode == 0, rec_run.stderr
    assert rec_run.stdout == "build 0 withrec 42\nwithrec\n"

    # 5. Direct IR ReadLineOptExpr prompt check
    prompt_ir = verify_program(
        ProgramIR(
            statements=[
                VarDeclStmt(
                    name="ln",
                    var_type="String",
                    value=ReadLineOptExpr(
                        prompt="Enter: ",
                        default_val=LiteralExpr(value="dflt", data_type="String"),
                    ),
                ),
                PrintStmt(expressions=[LiteralExpr(value="done", data_type="String")]),
            ]
        )
    )
    _assert_target_warn_clean(prompt_ir, target, tmp_path, "read_prompt")


def test_c_env_var_heap_copy_uaf_safety(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _require_compiler("c")
    monkeypatch.setenv("MEME_S1_VAR", "initial_val")

    pad_stmts = "\n".join(
        f'set environment variable "MEME_S1_PAD_{i}" to "pad_{i}"'
        for i in range(30)
    )
    src = (
        'define before as environment variable "MEME_S1_VAR" or else "missing"\n'
        'define before_opt as environment variable "MEME_S1_VAR"\n'
        'set environment variable "MEME_S1_VAR" to "new_val"\n'
        f"{pad_stmts}\n"
        'define after as environment variable "MEME_S1_VAR" or else "missing"\n'
        'define child_opt as run command ["sh", "-c", "printf \'%s\' \\"$MEME_S1_VAR\\""]\n'
        "print before\n"
        "print before_opt is not nothing, value of before_opt\n"
        "print after\n"
        "if child_opt is not nothing:\n"
        "    print (value of child_opt).stdout\n"
    )
    prog = verify_synthesis(HeuristicProvider().synthesize(src)).program
    assert prog is not None
    _assert_c_wall_clean(prog, tmp_path, "env_uaf.c")

    res = run_parity(src, "c", stdin_text="")
    assert res.returncode == 0, res.stderr
    assert res.stdout.splitlines() == [
        "initial_val",
        "true initial_val",
        "new_val",
        "new_val",
    ]


@pytest.mark.parametrize("target", ("cpp", "rust"))
def test_cpp_and_rust_interior_nul_preservation_and_warnings(
    target: TargetLang, tmp_path: Path
) -> None:
    _require_compiler(target)

    def _eq_arg(val: str) -> BinaryOpExpr:
        return BinaryOpExpr(
            left=ArgAtExpr(index=LiteralExpr(value=1, data_type="Int")),
            op="==",
            right=LiteralExpr(value=val, data_type="String"),
        )

    nul_dispatch_ir = verify_program(
        ProgramIR(
            statements=[
                IfStmt(
                    condition=_eq_arg("check_nul"),
                    then_body=[
                        VarDeclStmt(
                            name="nul_str",
                            var_type="String",
                            value=LiteralExpr(value="a\x00b", data_type="String"),
                        ),
                        VarDeclStmt(
                            name="r_nul",
                            var_type="Optional<ProcessResult>",
                            value=RunCommandExpr(
                                argv=ListLiteralExpr(
                                    elements=[
                                        LiteralExpr(value="echo", data_type="String"),
                                        VarRefExpr(name="nul_str"),
                                    ],
                                    element_type="String",
                                )
                            ),
                        ),
                        VarDeclStmt(
                            name="i_nul",
                            var_type="Optional<Int>",
                            value=RunInteractiveExpr(
                                argv=ListLiteralExpr(
                                    elements=[
                                        LiteralExpr(value="echo", data_type="String"),
                                        VarRefExpr(name="nul_str"),
                                    ],
                                    element_type="String",
                                )
                            ),
                        ),
                        VarDeclStmt(
                            name="cd_nul",
                            var_type="Bool",
                            value=TryChangeDirExpr(
                                path=LiteralExpr(value="/tmp\x00bad", data_type="String")
                            ),
                        ),
                        PrintStmt(
                            expressions=[
                                StringLengthExpr(target=VarRefExpr(name="nul_str")),
                                OptionalIsNothingExpr(target=VarRefExpr(name="r_nul")),
                                OptionalIsNothingExpr(target=VarRefExpr(name="i_nul")),
                                VarRefExpr(name="cd_nul"),
                            ]
                        ),
                    ],
                ),
                IfStmt(
                    condition=_eq_arg("cd_nul"),
                    then_body=[
                        ChangeDirStmt(
                            path=LiteralExpr(value="/tmp\x00bad", data_type="String")
                        )
                    ],
                ),
                IfStmt(
                    condition=_eq_arg("env_nul_key"),
                    then_body=[
                        SetEnvVarStmt(
                            var_name=LiteralExpr(value="BAD\x00KEY", data_type="String"),
                            value=LiteralExpr(value="val", data_type="String"),
                        )
                    ],
                ),
                IfStmt(
                    condition=_eq_arg("env_nul_val"),
                    then_body=[
                        SetEnvVarStmt(
                            var_name=LiteralExpr(value="GOOD_KEY", data_type="String"),
                            value=LiteralExpr(value="bad\x00val", data_type="String"),
                        )
                    ],
                ),
            ]
        )
    )
    _assert_target_warn_clean(nul_dispatch_ir, target, tmp_path, "nul_dispatch")

    from memelang.runner.executor import _TARGET_RECIPES, _format_cmd, _tsc_bin

    build_dir = tmp_path / f"nul_build_{target}"
    build_dir.mkdir(parents=True, exist_ok=True)
    recipe = _TARGET_RECIPES[target]
    src_path = build_dir / recipe.source_name
    src_path.write_text(generate_code(nul_dispatch_ir, target), encoding="utf-8")
    subs = {
        "src": src_path,
        "bin": build_dir / (recipe.bin_name or recipe.run_name),
        "run": build_dir / recipe.run_name,
        "tmp": build_dir,
        "tsc": _tsc_bin(),
    }
    assert recipe.compile_cmd is not None
    comp = subprocess.run(
        _format_cmd(recipe.compile_cmd, subs),
        capture_output=True,
        text=True,
        timeout=60.0,
    )
    assert comp.returncode == 0, comp.stderr
    run_cmd = _format_cmd(recipe.run_cmd, subs)

    res_ok = subprocess.run([*run_cmd, "check_nul"], capture_output=True, text=True, timeout=15.0)
    assert res_ok.returncode == 0, res_ok.stderr
    assert res_ok.stdout.strip() == "3 true true false"

    for case, expected_prefix in (
        ("cd_nul", "Error changing directory:"),
        ("env_nul_key", "Error setting environment variable:"),
        ("env_nul_val", "Error setting environment variable:"),
    ):
        res_err = subprocess.run([*run_cmd, case], capture_output=True, text=True, timeout=15.0)
        assert res_err.returncode == 1
        assert res_err.stdout.startswith(expected_prefix)
