"""Tests for Wave S2 IR schema, exports, BUILTIN_RECORDS, verifier, base helpers, and runner input detection."""

from __future__ import annotations

from pathlib import Path

import pytest

from memelang.analyzer.verifier import (
    StaticVerificationError,
    _stmts_reference_var,
    verify_program,
)
from memelang.codegen.base import BaseGen, used_builtin_records
from memelang.ir import (
    BUILTIN_RECORDS,
    CallExpr,
    EnterRawModeStmt,
    ExitRawModeStmt,
    FuncDefStmt,
    FuncParam,
    IfStmt,
    IsTerminalExpr,
    ListLiteralExpr,
    LiteralExpr,
    OptionalNoneExpr,
    OptionalUnwrapExpr,
    OptionalUnwrapOrDefaultExpr,
    PrintRawStmt,
    ProgramIR,
    ReadKeyExpr,
    ReturnStmt,
    SleepMsStmt,
    TerminalSizeExpr,
    VarDeclStmt,
    VarRefExpr,
    builtin_record_stmt,
)
from memelang.ir.schema import (
    ImportStmt,
    RecordDefStmt,
    RecordFieldDef,
    RecordFieldExpr,
    RecordFieldInit,
    RecordLiteralExpr,
)
from memelang.ir.walk import iter_child_exprs
from memelang.runner.executor import program_uses_input


def test_builtin_records_contains_terminal_size():
    assert BUILTIN_RECORDS["TerminalSize"] == (("rows", "Int"), ("cols", "Int"))
    rec = builtin_record_stmt("TerminalSize")
    assert rec.name == "TerminalSize"
    assert [(f.name, f.field_type) for f in rec.fields] == [
        ("rows", "Int"),
        ("cols", "Int"),
    ]


def test_wave_s2_node_construction_and_model_dump():
    is_tty = IsTerminalExpr()
    assert is_tty.model_dump() == {"expr_type": "is_terminal"}

    term_sz = TerminalSizeExpr()
    assert term_sz.model_dump() == {"expr_type": "terminal_size"}

    rk_block = ReadKeyExpr()
    assert rk_block.model_dump() == {"expr_type": "read_key", "timeout_ms": None}

    rk_timed = ReadKeyExpr(timeout_ms=LiteralExpr(value=50, data_type="Int"))
    assert rk_timed.model_dump() == {
        "expr_type": "read_key",
        "timeout_ms": {"expr_type": "literal", "value": 50, "data_type": "Int"},
    }

    enter = EnterRawModeStmt(source_line=3)
    assert enter.model_dump() == {"op": "enter_raw_mode", "source_line": 3}

    exit_raw = ExitRawModeStmt(source_line=4)
    assert exit_raw.model_dump() == {"op": "exit_raw_mode", "source_line": 4}

    print_raw = PrintRawStmt(
        expressions=[
            LiteralExpr(value="a", data_type="String"),
            LiteralExpr(value=1, data_type="Int"),
        ],
        source_line=5,
    )
    assert print_raw.model_dump() == {
        "op": "print_raw",
        "expressions": [
            {"expr_type": "literal", "value": "a", "data_type": "String"},
            {"expr_type": "literal", "value": 1, "data_type": "Int"},
        ],
        "source_line": 5,
    }

    sleep_stmt = SleepMsStmt(
        duration_ms=LiteralExpr(value=10, data_type="Int"),
        source_line=6,
    )
    assert sleep_stmt.model_dump() == {
        "op": "sleep_ms",
        "duration_ms": {"expr_type": "literal", "value": 10, "data_type": "Int"},
        "source_line": 6,
    }

    # Ensure full ProgramIR validation roundtrip works for all 7 nodes.
    prog = ProgramIR(
        statements=[
            enter,
            VarDeclStmt(name="tty", var_type="Bool", value=is_tty),
            VarDeclStmt(name="sz", var_type="Optional<TerminalSize>", value=term_sz),
            VarDeclStmt(name="k1", var_type="Optional<String>", value=rk_block),
            VarDeclStmt(name="k2", var_type="Optional<String>", value=rk_timed),
            print_raw,
            sleep_stmt,
            exit_raw,
        ]
    )
    assert ProgramIR.model_validate_json(prog.model_dump_json()) == prog


def test_iter_child_exprs_traverses_wave_s2_nodes():
    timeout_expr = LiteralExpr(value=50, data_type="Int")
    e1 = LiteralExpr(value="a", data_type="String")
    e2 = LiteralExpr(value=1, data_type="Int")
    dur_expr = LiteralExpr(value=10, data_type="Int")

    assert list(iter_child_exprs(ReadKeyExpr())) == []
    assert list(iter_child_exprs(ReadKeyExpr(timeout_ms=timeout_expr))) == [timeout_expr]
    assert list(iter_child_exprs(PrintRawStmt(expressions=[e1, e2]))) == [e1, e2]
    assert list(iter_child_exprs(SleepMsStmt(duration_ms=dur_expr))) == [dur_expr]
    assert list(iter_child_exprs(EnterRawModeStmt())) == []
    assert list(iter_child_exprs(ExitRawModeStmt())) == []
    assert list(iter_child_exprs(IsTerminalExpr())) == []
    assert list(iter_child_exprs(TerminalSizeExpr())) == []


def test_verifier_accepts_valid_wave_s2_program():
    prog = ProgramIR(
        statements=[
            EnterRawModeStmt(),
            VarDeclStmt(name="tty", var_type="Bool", value=IsTerminalExpr()),
            VarDeclStmt(
                name="maybe_sz",
                var_type="Optional<TerminalSize>",
                value=TerminalSizeExpr(),
            ),
            VarDeclStmt(
                name="sz",
                var_type="TerminalSize",
                value=OptionalUnwrapExpr(target=VarRefExpr(name="maybe_sz")),
            ),
            VarDeclStmt(
                name="r",
                var_type="Int",
                value=RecordFieldExpr(target=VarRefExpr(name="sz"), field_name="rows"),
            ),
            VarDeclStmt(
                name="c",
                var_type="Int",
                value=RecordFieldExpr(target=VarRefExpr(name="sz"), field_name="cols"),
            ),
            VarDeclStmt(
                name="fallback",
                var_type="TerminalSize",
                value=OptionalUnwrapOrDefaultExpr(
                    target=TerminalSizeExpr(),
                    default_val=RecordLiteralExpr(
                        record_name="TerminalSize",
                        fields=[
                            RecordFieldInit(
                                name="rows", value=LiteralExpr(value=24, data_type="Int")
                            ),
                            RecordFieldInit(
                                name="cols", value=LiteralExpr(value=80, data_type="Int")
                            ),
                        ],
                    ),
                ),
            ),
            VarDeclStmt(
                name="k1",
                var_type="Optional<String>",
                value=ReadKeyExpr(),
            ),
            VarDeclStmt(
                name="k2",
                var_type="Optional<String>",
                value=ReadKeyExpr(timeout_ms=LiteralExpr(value=50, data_type="Int")),
            ),
            PrintRawStmt(
                expressions=[
                    LiteralExpr(value="a", data_type="String"),
                    LiteralExpr(value=1, data_type="Int"),
                    VarRefExpr(name="r"),
                    VarRefExpr(name="c"),
                ]
            ),
            SleepMsStmt(duration_ms=LiteralExpr(value=10, data_type="Int")),
            ExitRawModeStmt(),
        ]
    )
    assert verify_program(prog) is prog


def test_verifier_accepts_terminal_size_types_without_terminal_size_expr():
    prog = ProgramIR(
        statements=[
            VarDeclStmt(
                name="lit",
                var_type="TerminalSize",
                value=RecordLiteralExpr(
                    record_name="TerminalSize",
                    fields=[
                        RecordFieldInit(
                            name="rows", value=LiteralExpr(value=24, data_type="Int")
                        ),
                        RecordFieldInit(
                            name="cols", value=LiteralExpr(value=80, data_type="Int")
                        ),
                    ],
                ),
            ),
            VarDeclStmt(
                name="opt",
                var_type="Optional<TerminalSize>",
                value=OptionalNoneExpr(),
            ),
            VarDeclStmt(
                name="sizes",
                var_type="List<TerminalSize>",
                value=ListLiteralExpr(elements=[], element_type="TerminalSize"),
            ),
        ]
    )
    assert verify_program(prog) is prog


def test_verifier_rejects_top_level_terminal_size_redefinition():
    prog = ProgramIR(
        statements=[
            RecordDefStmt(
                name="TerminalSize",
                fields=[RecordFieldDef(name="rows", field_type="Int")],
            )
        ]
    )
    with pytest.raises(StaticVerificationError, match="cannot redefine built-in record TerminalSize"):
        verify_program(prog)


def test_verifier_rejects_imported_terminal_size_redefinition_preloaded():
    prog = ProgramIR(
        statements=[ImportStmt(module="bad_mod")],
        imported_definitions=[
            RecordDefStmt(
                name="TerminalSize",
                fields=[RecordFieldDef(name="rows", field_type="Int")],
            )
        ],
    )
    with pytest.raises(StaticVerificationError, match="cannot redefine built-in record TerminalSize"):
        verify_program(prog)


def test_verifier_rejects_imported_terminal_size_redefinition_file(tmp_path: Path):
    mod_file = tmp_path / "bad_mod.meme"
    mod_file.write_text("record TerminalSize:\n    rows: Int\n", encoding="utf-8")
    main_file = tmp_path / "main.meme"
    prog = ProgramIR(statements=[ImportStmt(module="bad_mod")])
    with pytest.raises(StaticVerificationError, match="cannot redefine built-in record TerminalSize"):
        verify_program(prog, source_path=main_file)


def test_verifier_rejects_bad_read_key_timeout_type():
    prog = ProgramIR(
        statements=[
            VarDeclStmt(
                name="k",
                var_type="Optional<String>",
                value=ReadKeyExpr(timeout_ms=LiteralExpr(value="fast", data_type="String")),
            )
        ]
    )
    with pytest.raises(StaticVerificationError, match="Int"):
        verify_program(prog)


@pytest.mark.parametrize(
    "bad_duration",
    [
        LiteralExpr(value=1.5, data_type="Float"),
        LiteralExpr(value="10", data_type="String"),
    ],
)
def test_verifier_rejects_bad_sleep_duration_type(bad_duration):
    prog = ProgramIR(statements=[SleepMsStmt(duration_ms=bad_duration)])
    with pytest.raises(StaticVerificationError, match="Int"):
        verify_program(prog)


def test_verifier_rejects_void_call_in_print_raw():
    prog = ProgramIR(
        statements=[
            FuncDefStmt(
                name="noop",
                params=[],
                return_type="Void",
                body=[ReturnStmt(value=None)],
            ),
            PrintRawStmt(expressions=[CallExpr(func_name="noop", args=[])]),
        ]
    )
    with pytest.raises(StaticVerificationError, match="Void"):
        verify_program(prog)


def test_used_builtin_records_tracks_terminal_size():
    expected = [builtin_record_stmt("TerminalSize")]

    ir_expr = ProgramIR(
        statements=[
            VarDeclStmt(
                name="sz",
                var_type="Optional<TerminalSize>",
                value=TerminalSizeExpr(),
            )
        ]
    )
    assert used_builtin_records(ir_expr) == expected

    # TerminalSizeExpr alone (without explicit TerminalSize type annotation)
    ir_expr_only = ProgramIR(
        statements=[
            PrintRawStmt(expressions=[TerminalSizeExpr()]),
        ]
    )
    assert used_builtin_records(ir_expr_only) == expected

    # RecordLiteralExpr
    ir_lit = ProgramIR(
        statements=[
            PrintRawStmt(
                expressions=[
                    RecordLiteralExpr(
                        record_name="TerminalSize",
                        fields=[
                            RecordFieldInit(
                                name="rows", value=LiteralExpr(value=24, data_type="Int")
                            ),
                            RecordFieldInit(
                                name="cols", value=LiteralExpr(value=80, data_type="Int")
                            ),
                        ],
                    )
                ]
            )
        ]
    )
    assert used_builtin_records(ir_lit) == expected

    # VarDeclStmt with Optional<TerminalSize>
    ir_opt = ProgramIR(
        statements=[
            VarDeclStmt(
                name="opt",
                var_type="Optional<TerminalSize>",
                value=OptionalNoneExpr(),
            )
        ]
    )
    assert used_builtin_records(ir_opt) == expected

    # Empty typed list of TerminalSize (represented via ListLiteralExpr with elements=[])
    ir_list = ProgramIR(
        statements=[
            PrintRawStmt(
                expressions=[ListLiteralExpr(elements=[], element_type="TerminalSize")]
            )
        ]
    )
    assert used_builtin_records(ir_list) == expected

    # Unrelated program
    ir_none = ProgramIR(
        statements=[PrintRawStmt(expressions=[LiteralExpr(value="hi", data_type="String")])]
    )
    assert used_builtin_records(ir_none) == []


def test_base_gen_infer_type_for_wave_s2_exprs():
    gen = BaseGen()
    gen.func_returns = {}
    gen.records = {}
    assert gen.infer_type(IsTerminalExpr(), {}) == "Bool"
    assert gen.infer_type(TerminalSizeExpr(), {}) == "Optional<TerminalSize>"
    assert gen.infer_type(ReadKeyExpr(), {}) == "Optional<String>"
    assert (
        gen.infer_type(ReadKeyExpr(timeout_ms=LiteralExpr(value=10, data_type="Int")), {})
        == "Optional<String>"
    )


def test_program_uses_input_detects_read_key_and_enter_raw_mode():
    ir_rk_top = ProgramIR(
        statements=[VarDeclStmt(name="k", var_type="Optional<String>", value=ReadKeyExpr())]
    )
    assert program_uses_input(ir_rk_top) is True

    ir_rk_if = ProgramIR(
        statements=[
            IfStmt(
                condition=LiteralExpr(value=True, data_type="Bool"),
                then_body=[PrintRawStmt(expressions=[ReadKeyExpr()])],
            )
        ]
    )
    assert program_uses_input(ir_rk_if) is True

    ir_rk_func = ProgramIR(
        statements=[
            FuncDefStmt(
                name="poll_key",
                params=[FuncParam(name="ms", param_type="Int")],
                return_type="Optional<String>",
                body=[ReturnStmt(value=ReadKeyExpr(timeout_ms=VarRefExpr(name="ms")))],
            )
        ]
    )
    assert program_uses_input(ir_rk_func) is True

    ir_raw_top = ProgramIR(statements=[EnterRawModeStmt()])
    assert program_uses_input(ir_raw_top) is True

    ir_raw_if = ProgramIR(
        statements=[
            IfStmt(
                condition=IsTerminalExpr(),
                then_body=[EnterRawModeStmt()],
            )
        ]
    )
    assert program_uses_input(ir_raw_if) is True

    ir_raw_func = ProgramIR(
        statements=[
            FuncDefStmt(
                name="setup",
                params=[],
                return_type="Void",
                body=[EnterRawModeStmt()],
            )
        ]
    )
    assert program_uses_input(ir_raw_func) is True

    ir_no_input = ProgramIR(
        statements=[
            VarDeclStmt(name="tty", var_type="Bool", value=IsTerminalExpr()),
            VarDeclStmt(name="sz", var_type="Optional<TerminalSize>", value=TerminalSizeExpr()),
            SleepMsStmt(duration_ms=LiteralExpr(value=10, data_type="Int")),
            ExitRawModeStmt(),
        ]
    )
    assert program_uses_input(ir_no_input) is False


def test_stmts_reference_var_handles_sleep_ms_without_target_attr():
    stmts_ref = [SleepMsStmt(duration_ms=VarRefExpr(name="delay_ms"))]
    assert _stmts_reference_var(stmts_ref, "delay_ms") is True
    assert _stmts_reference_var(stmts_ref, "other") is False

    stmts_lit = [SleepMsStmt(duration_ms=LiteralExpr(value=10, data_type="Int"))]
    assert _stmts_reference_var(stmts_lit, "delay_ms") is False
