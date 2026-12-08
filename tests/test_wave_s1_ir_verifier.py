"""Tests for Wave S1 IR schema, exports, walk, verifier, BaseGen, and input detection."""

from __future__ import annotations

from pathlib import Path
import pytest
from pydantic import ValidationError

from memelang.analyzer.verifier import StaticVerificationError, verify_program, verify_synthesis
from memelang.codegen.base import BaseGen, used_builtin_records
from memelang.ir import (
    BUILTIN_RECORDS,
    ChangeDirStmt,
    CurrentDirExpr,
    ReadLineOptExpr,
    RunCommandExpr,
    RunInteractiveExpr,
    SetEnvVarStmt,
    TryChangeDirExpr,
    builtin_record_stmt,
)
from memelang.ir.schema import (
    BinaryOpExpr,
    CallExpr,
    EmptySetExpr,
    FuncDefStmt,
    FuncParam,
    IfStmt,
    ImportStmt,
    ListLiteralExpr,
    LiteralExpr,
    MapLiteralExpr,
    OptionalNoneExpr,
    OptionalUnwrapExpr,
    OptionalUnwrapOrDefaultExpr,
    PrintStmt,
    ProgramIR,
    ReadInputExpr,
    ReadJsonRecordExpr,
    ReadJsonRecordsExpr,
    RecordDefStmt,
    RecordFieldDef,
    RecordFieldExpr,
    RecordFieldInit,
    RecordLiteralExpr,
    ReturnStmt,
    SynthesisResult,
    TestBlockStmt,
    VarDeclStmt,
    VarRefExpr,
    WhileStmt,
    WriteJsonStmt,
)
from memelang.ir.walk import iter_child_exprs
from memelang.runner.executor import program_uses_input


def _cmd_list(*args: str) -> ListLiteralExpr:
    return ListLiteralExpr(
        elements=[LiteralExpr(value=a, data_type="String") for a in args],
        element_type="String",
    )


def _str(val: str) -> LiteralExpr:
    return LiteralExpr(value=val, data_type="String")


def _int(val: int) -> LiteralExpr:
    return LiteralExpr(value=val, data_type="Int")


def _bool(val: bool) -> LiteralExpr:
    return LiteralExpr(value=val, data_type="Bool")


# --- 1. IR Schema, BUILTIN_RECORDS, Validation & JSON Roundtrip ---


def test_builtin_records_and_helper():
    assert BUILTIN_RECORDS == {
        "ProcessResult": (
            ("exit_code", "Int"),
            ("stdout", "String"),
            ("stderr", "String"),
        ),
    }
    stmt = builtin_record_stmt("ProcessResult")
    assert stmt == RecordDefStmt(
        name="ProcessResult",
        fields=[
            RecordFieldDef(name="exit_code", field_type="Int"),
            RecordFieldDef(name="stdout", field_type="String"),
            RecordFieldDef(name="stderr", field_type="String"),
        ],
    )
    with pytest.raises(KeyError):
        builtin_record_stmt("NonExistentBuiltin")


def test_wave_s1_ir_node_construction_and_validation():
    cmd = RunCommandExpr(argv=_cmd_list("echo", "hi"))
    assert cmd.expr_type == "run_command"

    inter = RunInteractiveExpr(argv=_cmd_list("true"))
    assert inter.expr_type == "run_interactive"

    cwd = CurrentDirExpr()
    assert cwd.expr_type == "current_dir"

    try_cd = TryChangeDirExpr(path=_str("/tmp"))
    assert try_cd.expr_type == "try_change_dir"

    rl_none = ReadLineOptExpr()
    assert rl_none.expr_type == "read_line_opt"
    assert rl_none.prompt == ""
    assert rl_none.default_val is None

    rl_opt = ReadLineOptExpr(default_val=OptionalNoneExpr())
    assert isinstance(rl_opt.default_val, OptionalNoneExpr)

    rl_dflt = ReadLineOptExpr(default_val=_str("dflt"))
    assert rl_dflt.default_val == _str("dflt")

    cd_stmt = ChangeDirStmt(path=_str("/tmp"))
    assert cd_stmt.op == "change_dir"
    assert cd_stmt.source_line is None

    env_stmt = SetEnvVarStmt(var_name=_str("FOO"), value=_str("bar"))
    assert env_stmt.op == "set_env_var"
    assert env_stmt.source_line is None

    # Missing required fields & extra="forbid"
    with pytest.raises(ValidationError):
        RunCommandExpr()  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        RunInteractiveExpr()  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        TryChangeDirExpr()  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        ChangeDirStmt()  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        SetEnvVarStmt(var_name=_str("FOO"))  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        CurrentDirExpr(extra_field=1)  # type: ignore[call-arg]

    # ProgramIR JSON round-trip and SynthesisResult JSON schema discriminators
    prog = ProgramIR(
        statements=[
            VarDeclStmt(name="res", var_type="Optional<ProcessResult>", value=cmd),
            VarDeclStmt(name="code", var_type="Optional<Int>", value=inter),
            VarDeclStmt(name="here", var_type="String", value=cwd),
            VarDeclStmt(name="ok", var_type="Bool", value=try_cd),
            VarDeclStmt(name="line_opt", var_type="Optional<String>", value=rl_opt),
            VarDeclStmt(name="line_str", var_type="String", value=rl_dflt),
            ChangeDirStmt(path=_str("/tmp")),
            SetEnvVarStmt(var_name=_str("FOO"), value=_str("bar")),
        ]
    )
    restored = ProgramIR.model_validate_json(prog.model_dump_json())
    assert restored == prog

    schema = SynthesisResult.model_json_schema()
    defs = schema.get("$defs", {})
    for cls_name in (
        "RunCommandExpr",
        "RunInteractiveExpr",
        "CurrentDirExpr",
        "TryChangeDirExpr",
        "ReadLineOptExpr",
        "ChangeDirStmt",
        "SetEnvVarStmt",
    ):
        assert cls_name in defs, f"{cls_name} missing from SynthesisResult JSON schema"


# --- 2. walk.py (iter_child_exprs) traversal ---


def test_walk_iter_child_exprs_covers_all_wave_s1_nodes():
    argv = VarRefExpr(name="args")
    path = VarRefExpr(name="dir_path")
    var_name = VarRefExpr(name="env_k")
    val = VarRefExpr(name="env_v")
    dflt = VarRefExpr(name="fallback")

    assert list(iter_child_exprs(RunCommandExpr(argv=argv))) == [argv]
    assert list(iter_child_exprs(RunInteractiveExpr(argv=argv))) == [argv]
    assert list(iter_child_exprs(CurrentDirExpr())) == []
    assert list(iter_child_exprs(TryChangeDirExpr(path=path))) == [path]
    assert list(iter_child_exprs(ReadLineOptExpr(default_val=None))) == []
    assert list(iter_child_exprs(ReadLineOptExpr(default_val=dflt))) == [dflt]
    assert list(iter_child_exprs(ChangeDirStmt(path=path))) == [path]
    assert list(iter_child_exprs(SetEnvVarStmt(var_name=var_name, value=val))) == [var_name, val]


# --- 3. Static Verifier Acceptance Cases ---


def test_verifier_accepts_all_wave_s1_constructs():
    prog = ProgramIR(
        statements=[
            VarDeclStmt(
                name="res_opt",
                var_type="Optional<ProcessResult>",
                value=RunCommandExpr(argv=_cmd_list("echo", "hi")),
            ),
            VarDeclStmt(
                name="res",
                var_type="ProcessResult",
                value=OptionalUnwrapExpr(target=VarRefExpr(name="res_opt")),
            ),
            VarDeclStmt(
                name="ec",
                var_type="Int",
                value=RecordFieldExpr(target=VarRefExpr(name="res"), field_name="exit_code"),
            ),
            VarDeclStmt(
                name="out",
                var_type="String",
                value=RecordFieldExpr(target=VarRefExpr(name="res"), field_name="stdout"),
            ),
            VarDeclStmt(
                name="err",
                var_type="String",
                value=RecordFieldExpr(target=VarRefExpr(name="res"), field_name="stderr"),
            ),
            VarDeclStmt(
                name="rc_opt",
                var_type="Optional<Int>",
                value=RunInteractiveExpr(argv=_cmd_list("true")),
            ),
            VarDeclStmt(
                name="cwd",
                var_type="String",
                value=CurrentDirExpr(),
            ),
            ChangeDirStmt(path=_str("/tmp")),
            VarDeclStmt(
                name="moved",
                var_type="Bool",
                value=TryChangeDirExpr(path=_str("/tmp")),
            ),
            SetEnvVarStmt(var_name=_str("FOO"), value=_str("bar")),
            VarDeclStmt(
                name="line_opt",
                var_type="Optional<String>",
                value=ReadLineOptExpr(default_val=OptionalNoneExpr()),
            ),
            VarDeclStmt(
                name="line_opt_none",
                var_type="Optional<String>",
                value=ReadLineOptExpr(default_val=None),
            ),
            VarDeclStmt(
                name="line_str",
                var_type="String",
                value=ReadLineOptExpr(default_val=_str("dflt")),
            ),
            PrintStmt(
                expressions=[
                    VarRefExpr(name="ec"),
                    VarRefExpr(name="out"),
                    VarRefExpr(name="err"),
                    VarRefExpr(name="rc_opt"),
                    VarRefExpr(name="cwd"),
                    VarRefExpr(name="moved"),
                    VarRefExpr(name="line_opt"),
                    VarRefExpr(name="line_opt_none"),
                    VarRefExpr(name="line_str"),
                ]
            ),
        ]
    )
    outcome = verify_synthesis(prog)
    assert outcome.is_unambiguous and outcome.program is not None


def test_verifier_accepts_process_result_standalone_without_run_command():
    pr_lit = RecordLiteralExpr(
        record_name="ProcessResult",
        fields=[
            RecordFieldInit(name="exit_code", value=_int(0)),
            RecordFieldInit(name="stdout", value=_str("")),
            RecordFieldInit(name="stderr", value=_str("")),
        ],
    )
    prog = ProgramIR(
        statements=[
            RecordDefStmt(
                name="JobRecord",
                fields=[RecordFieldDef(name="result", field_type="ProcessResult")],
            ),
            FuncDefStmt(
                name="is_ok",
                params=[FuncParam(name="r", param_type="ProcessResult")],
                return_type="Bool",
                body=[
                    ReturnStmt(
                        value=BinaryOpExpr(
                            op="==",
                            left=RecordFieldExpr(target=VarRefExpr(name="r"), field_name="exit_code"),
                            right=_int(0),
                        )
                    )
                ],
            ),
            VarDeclStmt(name="pr", var_type="ProcessResult", value=pr_lit),
            VarDeclStmt(
                name="prs",
                var_type="List<ProcessResult>",
                value=ListLiteralExpr(elements=[VarRefExpr(name="pr")], element_type="ProcessResult"),
            ),
            VarDeclStmt(
                name="opt_pr",
                var_type="Optional<ProcessResult>",
                value=OptionalNoneExpr(),
            ),
            VarDeclStmt(
                name="job",
                var_type="JobRecord",
                value=RecordLiteralExpr(
                    record_name="JobRecord",
                    fields=[RecordFieldInit(name="result", value=VarRefExpr(name="pr"))],
                ),
            ),
            VarDeclStmt(
                name="ok",
                var_type="Bool",
                value=CallExpr(func_name="is_ok", args=[VarRefExpr(name="pr")]),
            ),
            VarDeclStmt(
                name="eq",
                var_type="Bool",
                value=BinaryOpExpr(op="==", left=VarRefExpr(name="pr"), right=pr_lit),
            ),
            VarDeclStmt(
                name="json_pr",
                var_type="Optional<ProcessResult>",
                value=ReadJsonRecordExpr(record_name="ProcessResult", filepath=_str("pr.json")),
            ),
            WriteJsonStmt(target=VarRefExpr(name="pr"), filepath=_str("out.json")),
            PrintStmt(expressions=[VarRefExpr(name="ok"), VarRefExpr(name="eq"), VarRefExpr(name="prs"), VarRefExpr(name="opt_pr"), VarRefExpr(name="job"), VarRefExpr(name="json_pr")]),
        ]
    )
    assert verify_program(prog) == prog


# --- 4. Static Verifier Rejection Cases ---


def test_verifier_rejects_redefining_builtin_record_top_level():
    bad = ProgramIR(
        statements=[
            RecordDefStmt(
                name="ProcessResult",
                fields=[RecordFieldDef(name="code", field_type="Int")],
            )
        ]
    )
    with pytest.raises(StaticVerificationError, match="cannot redefine built-in record ProcessResult"):
        verify_program(bad)


def test_verifier_rejects_redefining_builtin_record_in_imported_module(tmp_path: Path):
    mod = tmp_path / "bad_mod.meme"
    mod.write_text("record ProcessResult:\n    code: Int\n", encoding="utf-8")
    main = tmp_path / "main.meme"
    main.write_text("use bad_mod\nprint 1\n", encoding="utf-8")

    prog = ProgramIR(
        statements=[
            ImportStmt(module="bad_mod"),
            PrintStmt(expressions=[_int(1)]),
        ]
    )
    with pytest.raises(StaticVerificationError, match="cannot redefine built-in record ProcessResult"):
        verify_program(prog, source_path=main)


def test_verifier_rejects_redefining_builtin_record_in_imported_definitions():
    prog = ProgramIR(
        statements=[
            ImportStmt(module="pre_resolved_mod"),
            PrintStmt(expressions=[_int(1)]),
        ],
        imported_definitions=[
            RecordDefStmt(
                name="ProcessResult",
                fields=[RecordFieldDef(name="code", field_type="Int")],
            )
        ],
    )
    with pytest.raises(StaticVerificationError, match="cannot redefine built-in record ProcessResult"):
        verify_program(prog)


@pytest.mark.parametrize(
    "bad_stmt",
    [
        VarDeclStmt(
            name="x",
            var_type="Optional<ProcessResult>",
            value=RunCommandExpr(
                argv=ListLiteralExpr(elements=[_int(1), _int(2)], element_type="Int")
            ),
        ),
        VarDeclStmt(
            name="x",
            var_type="Optional<Int>",
            value=RunInteractiveExpr(argv=_str("ls")),
        ),
        ChangeDirStmt(path=_int(42)),
        VarDeclStmt(
            name="x",
            var_type="Bool",
            value=TryChangeDirExpr(path=_bool(True)),
        ),
        SetEnvVarStmt(var_name=_int(1), value=_str("a")),
        SetEnvVarStmt(var_name=_str("a"), value=_int(1)),
        VarDeclStmt(
            name="x",
            var_type="String",
            value=ReadLineOptExpr(default_val=_int(123)),
        ),
        PrintStmt(
            expressions=[
                RecordFieldExpr(
                    target=RecordLiteralExpr(
                        record_name="ProcessResult",
                        fields=[
                            RecordFieldInit(name="exit_code", value=_int(0)),
                            RecordFieldInit(name="stdout", value=_str("")),
                            RecordFieldInit(name="stderr", value=_str("")),
                        ],
                    ),
                    field_name="bogus",
                )
            ]
        ),
    ],
)
def test_verifier_rejects_type_mismatches(bad_stmt):
    with pytest.raises(StaticVerificationError):
        verify_program(ProgramIR(statements=[bad_stmt]))


# --- 5. BaseGen.infer_type & used_builtin_records ---


def test_basegen_infer_type_for_wave_s1_exprs():
    class _DummyGen(BaseGen):
        func_returns = {}
        records = {}

    gen = _DummyGen()
    scope: dict[str, str] = {"r": "ProcessResult"}

    assert gen.infer_type(RunCommandExpr(argv=_cmd_list("echo")), scope) == "Optional<ProcessResult>"
    assert gen.infer_type(RunInteractiveExpr(argv=_cmd_list("true")), scope) == "Optional<Int>"
    assert gen.infer_type(CurrentDirExpr(), scope) == "String"
    assert gen.infer_type(TryChangeDirExpr(path=_str("/tmp")), scope) == "Bool"
    assert gen.infer_type(ReadLineOptExpr(default_val=None), scope) == "Optional<String>"
    assert gen.infer_type(ReadLineOptExpr(default_val=OptionalNoneExpr()), scope) == "Optional<String>"
    assert gen.infer_type(ReadLineOptExpr(default_val=_str("dflt")), scope) == "String"
    assert gen.infer_type(RecordFieldExpr(target=VarRefExpr(name="r"), field_name="exit_code"), scope) == "Int"
    assert gen.infer_type(RecordFieldExpr(target=VarRefExpr(name="r"), field_name="stdout"), scope) == "String"
    assert gen.infer_type(RecordFieldExpr(target=VarRefExpr(name="r"), field_name="stderr"), scope) == "String"


def test_used_builtin_records_returns_empty_when_unused():
    prog = ProgramIR(
        statements=[
            RecordDefStmt(name="User", fields=[RecordFieldDef(name="name", field_type="String")]),
            VarDeclStmt(name="cwd", var_type="String", value=CurrentDirExpr()),
            ChangeDirStmt(path=_str("/tmp")),
            SetEnvVarStmt(var_name=_str("A"), value=_str("B")),
            VarDeclStmt(name="rc", var_type="Optional<Int>", value=RunInteractiveExpr(argv=_cmd_list("true"))),
            VarDeclStmt(name="line", var_type="Optional<String>", value=ReadLineOptExpr(default_val=OptionalNoneExpr())),
        ]
    )
    assert used_builtin_records(prog) == []


def test_used_builtin_records_detects_all_reference_sites():
    expected = [builtin_record_stmt("ProcessResult")]

    # 1. RunCommandExpr (direct and nested inside OptionalUnwrapOrDefaultExpr / IfStmt)
    assert used_builtin_records(
        ProgramIR(
            statements=[
                IfStmt(
                    condition=_bool(True),
                    then_body=[
                        PrintStmt(
                            expressions=[
                                OptionalUnwrapOrDefaultExpr(
                                    target=RunCommandExpr(argv=_cmd_list("true")),
                                    default_val=RecordLiteralExpr(
                                        record_name="ProcessResult",
                                        fields=[
                                            RecordFieldInit(name="exit_code", value=_int(1)),
                                            RecordFieldInit(name="stdout", value=_str("")),
                                            RecordFieldInit(name="stderr", value=_str("")),
                                        ],
                                    ),
                                )
                            ]
                        )
                    ],
                )
            ]
        )
    ) == expected

    # 2. VarDeclStmt (including wrapped Optional<ProcessResult> / List<ProcessResult>)
    assert used_builtin_records(
        ProgramIR(
            statements=[
                VarDeclStmt(name="p", var_type="Optional<ProcessResult>", value=OptionalNoneExpr())
            ]
        )
    ) == expected

    # 3. FuncDefStmt (param or return type)
    assert used_builtin_records(
        ProgramIR(
            statements=[
                FuncDefStmt(
                    name="take",
                    params=[FuncParam(name="p", param_type="List<ProcessResult>")],
                    return_type="Void",
                    body=[],
                )
            ]
        )
    ) == expected

    # 4. RecordDefStmt (field type)
    assert used_builtin_records(
        ProgramIR(
            statements=[
                RecordDefStmt(
                    name="Wrapper",
                    fields=[RecordFieldDef(name="inner", field_type="Map<String, ProcessResult>")],
                )
            ]
        )
    ) == expected

    # 5. RecordLiteralExpr
    assert used_builtin_records(
        ProgramIR(
            statements=[
                PrintStmt(
                    expressions=[
                        RecordLiteralExpr(
                            record_name="ProcessResult",
                            fields=[
                                RecordFieldInit(name="exit_code", value=_int(0)),
                                RecordFieldInit(name="stdout", value=_str("")),
                                RecordFieldInit(name="stderr", value=_str("")),
                            ],
                        )
                    ]
                )
            ]
        )
    ) == expected

    # 6. Empty collections (ListLiteralExpr, MapLiteralExpr, EmptySetExpr)
    assert used_builtin_records(
        ProgramIR(
            statements=[
                PrintStmt(expressions=[ListLiteralExpr(elements=[], element_type="ProcessResult")])
            ]
        )
    ) == expected
    assert used_builtin_records(
        ProgramIR(
            statements=[
                PrintStmt(
                    expressions=[
                        MapLiteralExpr(key_type="String", value_type="ProcessResult", entries=[])
                    ]
                )
            ]
        )
    ) == expected
    assert used_builtin_records(
        ProgramIR(
            statements=[
                PrintStmt(expressions=[EmptySetExpr(element_type="ProcessResult")])
            ]
        )
    ) == expected

    # 7. ReadJsonRecordExpr / ReadJsonRecordsExpr
    assert used_builtin_records(
        ProgramIR(
            statements=[
                PrintStmt(
                    expressions=[
                        ReadJsonRecordExpr(record_name="ProcessResult", filepath=_str("p.json"))
                    ]
                )
            ]
        )
    ) == expected
    assert used_builtin_records(
        ProgramIR(
            statements=[
                PrintStmt(
                    expressions=[
                        ReadJsonRecordsExpr(record_name="ProcessResult", filepath=_str("ps.json"))
                    ]
                )
            ]
        )
    ) == expected

    # 8. Inside imported_definitions
    assert used_builtin_records(
        ProgramIR(
            statements=[ImportStmt(module="helper")],
            imported_definitions=[
                FuncDefStmt(
                    name="run_helper",
                    params=[],
                    return_type="Optional<ProcessResult>",
                    body=[ReturnStmt(value=RunCommandExpr(argv=_cmd_list("true")))],
                )
            ],
        )
    ) == expected


# --- 6. program_uses_input ---


def test_program_uses_input_detects_read_line_opt_and_run_interactive():
    assert program_uses_input(
        ProgramIR(
            statements=[
                VarDeclStmt(
                    name="line",
                    var_type="Optional<String>",
                    value=ReadLineOptExpr(default_val=OptionalNoneExpr()),
                )
            ]
        )
    ) is True

    assert program_uses_input(
        ProgramIR(
            statements=[
                IfStmt(
                    condition=_bool(True),
                    then_body=[
                        VarDeclStmt(
                            name="line",
                            var_type="String",
                            value=ReadLineOptExpr(default_val=_str("dflt")),
                        )
                    ],
                )
            ]
        )
    ) is True

    assert program_uses_input(
        ProgramIR(
            statements=[
                IfStmt(
                    condition=_bool(True),
                    then_body=[
                        VarDeclStmt(
                            name="rc",
                            var_type="Optional<Int>",
                            value=RunInteractiveExpr(argv=_cmd_list("sh")),
                        )
                    ],
                )
            ]
        )
    ) is True

    assert program_uses_input(
        ProgramIR(
            statements=[
                WhileStmt(
                    condition=_bool(False),
                    body=[
                        TestBlockStmt(
                            name="t",
                            body=[PrintStmt(expressions=[RunInteractiveExpr(argv=_cmd_list("true"))])],
                        )
                    ],
                )
            ]
        )
    ) is True

    assert program_uses_input(
        ProgramIR(
            statements=[
                VarDeclStmt(
                    name="res",
                    var_type="Optional<ProcessResult>",
                    value=RunCommandExpr(argv=_cmd_list("echo", "hi")),
                ),
                VarDeclStmt(name="cwd", var_type="String", value=CurrentDirExpr()),
                ChangeDirStmt(path=_str("/tmp")),
                SetEnvVarStmt(var_name=_str("FOO"), value=_str("bar")),
                VarDeclStmt(name="ok", var_type="Bool", value=TryChangeDirExpr(path=_str("/tmp"))),
            ]
        )
    ) is False


def test_program_uses_input_scans_imported_definitions():
    for expr in (
        ReadLineOptExpr(default_val=OptionalNoneExpr()),
        RunInteractiveExpr(argv=_cmd_list("sh")),
        ReadInputExpr(),
    ):
        assert program_uses_input(
            ProgramIR(
                statements=[ImportStmt(module="helper")],
                imported_definitions=[
                    FuncDefStmt(
                        name="helper_fn",
                        params=[],
                        return_type="Void",
                        body=[
                            IfStmt(
                                condition=_bool(True),
                                then_body=[PrintStmt(expressions=[expr])],
                            )
                        ],
                    )
                ],
            )
        ) is True

    assert program_uses_input(
        ProgramIR(
            statements=[ImportStmt(module="helper")],
            imported_definitions=[
                FuncDefStmt(
                    name="helper_no_input",
                    params=[],
                    return_type="String",
                    body=[ReturnStmt(value=CurrentDirExpr())],
                )
            ],
        )
    ) is False
