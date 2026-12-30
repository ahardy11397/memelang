"""Deterministic static type/scope verifier and structural ambiguity safety net."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re
from typing import cast

from memelang.ir.canonical import format_expr, to_canonical_meme
from memelang.ir.walk import iter_child_exprs, iter_stmt_bodies
from memelang.ir.schema import (
    AmbiguityCandidate,
    AmbiguityDiagnostic,
    AppendFileStmt,
    ArgAtExpr,
    ArgCountExpr,
    AssertStmt,
    AssignStmt,
    BUILTIN_RECORDS,
    Base64DecodeExpr,
    Base64EncodeExpr,
    BinaryOpExpr,
    BreakStmt,
    BytesFromListExpr,
    BytesFromFloatBufferExpr,
    BytesFromStringExpr,
    BytesLengthExpr,
    BytesOfSizeExpr,
    BytesSliceExpr,
    BytesToHexExpr,
    CallExpr,
    CallStmt,
    ChangeDirStmt,
    CharacterOfExpr,
    ClampCollectionStmt,
    CompoundAssignStmt,
    ContinueStmt,
    CopyFileStmt,
    CreateDirectoryStmt,
    CurrentDirExpr,
    CurrentEpochExpr,
    DeleteFileStmt,
    EmptyBytesExpr,
    EmptyFloatBufferExpr,
    EmptySetExpr,
    EnterRawModeStmt,
    EnvVarExpr,
    ExitRawModeStmt,
    ExitStmt,
    FailStmt,
    FileExistsExpr,
    FileStatExpr,
    FillFloatBufferStmt,
    FilterCollectionStmt,
    FloatBufferDotExpr,
    FloatBufferFromBytesExpr,
    FloatBufferFromListExpr,
    FloatBufferLengthExpr,
    FloatBufferOfSizeExpr,
    FloatBufferSliceExpr,
    FloatBufferSumExpr,
    FloatOfExpr,
    ForEachStmt,
    FormatIntExpr,
    FormatFloatExpr,
    ForRangeStmt,
    FuncDefStmt,
    IRExpr,
    IRStatement,
    IfStmt,
    ImportStmt,
    IntOfExpr,
    IsDigitExpr,
    IsLetterExpr,
    IsUpperExpr,
    IsLowerExpr,
    IsTerminalExpr,
    ListAppendStmt,
    ListFilesExpr,
    ListFromFloatBufferExpr,
    ListIndexExpr,
    ListInsertStmt,
    ListLengthExpr,
    ListLiteralExpr,
    ListRemoveStmt,
    ListSetIndexStmt,
    LiteralExpr,
    MATH_FUNC_NAMES,
    MapGetExpr,
    MapHasKeyExpr,
    MapLiteralExpr,
    MapSetStmt,
    MathConstExpr,
    MathFuncExpr,
    MemeType,
    MoveFileStmt,
    MonotonicMsExpr,
    NumberOfExpr,
    OptionalIsNothingExpr,
    OptionalNoneExpr,
    OptionalUnwrapExpr,
    OptionalUnwrapOrDefaultExpr,
    OptionalWrapExpr,
    ParseIntExpr,
    ParseIntOrDefaultExpr,
    PathWithinExpr,
    PrintErrorStmt,
    PrintRawStmt,
    PrintStmt,
    ProgramIR,
    RandomFloatExpr,
    RandomIntExpr,
    RandomListExpr,
    RandomUuidExpr,
    SecureRandomHexExpr,
    SecureRandomIntExpr,
    SeedRandomStmt,
    ReadFileStringExpr,
    ReadFileLinesExpr,
    ReadFileBytesExpr,
    ReadFileBytesChunkExpr,
    ReadInputExpr,
    ReadJsonListExpr,
    ReadJsonRecordExpr,
    ReadJsonRecordsExpr,
    ReadKeyExpr,
    ReadLineOptExpr,
    RealpathExpr,
    RecordDefStmt,
    RecordFieldExpr,
    RecordLiteralExpr,
    RecordSetFieldStmt,
    RenameFileStmt,
    ReturnStmt,
    RunCommandExpr,
    RunInteractiveExpr,
    SetAddStmt,
    SetContainsExpr,
    SetEnvVarStmt,
    SetLengthExpr,
    SetLiteralExpr,
    SetRemoveStmt,
    Sha256Expr,
    Sha256FileExpr,
    SleepMsStmt,
    SortCollectionStmt,
    StrContainsExpr,
    StrEndsWithExpr,
    StrStartsWithExpr,
    StringCharAtExpr,
    StringFromBytesExpr,
    StringIndexOfExpr,
    StringJoinExpr,
    StringLengthExpr,
    StringLowerExpr,
    StringReplaceExpr,
    StringSliceExpr,
    StringSplitExpr,
    StringTrimExpr,
    StringUpperExpr,
    SwitchStmt,
    SynthesisItem,
    SynthesisResult,
    TerminalSizeExpr,
    TestBlockStmt,
    TryChangeDirExpr,
    UnaryOpExpr,
    VarDeclStmt,
    VarRefExpr,
    WhileStmt,
    WriteFileBytesStmt,
    WriteFileStmt,
    WriteJsonStmt,
)


class StaticVerificationError(Exception):
    """Raised when IR fails static scope, type, or safety verification."""

    def __init__(self, message: str, statement_index: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.statement_index = statement_index


@dataclass
class VerificationOutcome:
    program: ProgramIR | None
    ambiguities: list[AmbiguityDiagnostic]
    normalized_items: list[SynthesisItem] = field(default_factory=list)

    @property
    def is_unambiguous(self) -> bool:
        return len(self.ambiguities) == 0 and self.program is not None

    @property
    def passed(self) -> bool:
        return self.is_unambiguous


class _Scope:
    def __init__(self, parent: _Scope | None = None) -> None:
        self.parent = parent
        self.symbols: dict[str, MemeType] = {}
        self.empty_lists: set[str] = set()

    def lookup(self, name: str) -> MemeType | None:
        if name in self.symbols:
            return self.symbols[name]
        if self.parent is not None:
            return self.parent.lookup(name)
        return None

    def define(self, name: str, meme_type: MemeType, is_empty_list: bool = False) -> None:
        self.symbols[name] = meme_type
        if is_empty_list:
            self.empty_lists.add(name)

    def mark_populated(self, name: str) -> None:
        if name in self.symbols:
            self.empty_lists.discard(name)
        elif self.parent is not None:
            self.parent.mark_populated(name)

    def is_unpopulated_empty_list(self, name: str) -> bool:
        if name in self.symbols:
            return name in self.empty_lists
        if self.parent is not None:
            return self.parent.is_unpopulated_empty_list(name)
        return False


def _element_type_of(list_type: MemeType) -> MemeType | None:
    if list_type.startswith("List<") and list_type.endswith(">"):
        return cast(MemeType, list_type[5:-1])
    return None


def _map_types_of(map_type: MemeType) -> tuple[MemeType, MemeType] | None:
    if map_type.startswith("Map<") and map_type.endswith(">"):
        inner = map_type[4:-1]
        depth = 0
        comma_pos = -1
        for i, ch in enumerate(inner):
            if ch == "<":
                depth += 1
            elif ch == ">":
                depth -= 1
            elif ch == "," and depth == 0:
                comma_pos = i
                break
        if comma_pos != -1:
            k = inner[:comma_pos].strip()
            v = inner[comma_pos + 1 :].strip()
            return cast(MemeType, k), cast(MemeType, v)
    return None


def _optional_type_of(opt_type: MemeType) -> MemeType | None:
    if opt_type.startswith("Optional<") and opt_type.endswith(">"):
        return cast(MemeType, opt_type[9:-1])
    return None


def _set_type_of(set_type: MemeType) -> MemeType | None:
    if set_type.startswith("Set<") and set_type.endswith(">"):
        return cast(MemeType, set_type[4:-1])
    return None


_COLLECTION_MUTATION_STMTS = (
    SortCollectionStmt,
    ClampCollectionStmt,
    FilterCollectionStmt,
    ListAppendStmt,
    ListInsertStmt,
    ListSetIndexStmt,
    ListRemoveStmt,
    SetAddStmt,
    SetRemoveStmt,
    FillFloatBufferStmt,
)


def _find_collection_mutations(stmts: list[IRStatement], collection: str) -> list[IRStatement]:
    hits: list[IRStatement] = []
    for s in stmts:
        if isinstance(s, _COLLECTION_MUTATION_STMTS) and s.target == collection:
            hits.append(s)
        for body in iter_stmt_bodies(s):
            hits.extend(_find_collection_mutations(body, collection))
    return hits


def _branch_adds_to(stmts: list[IRStatement], target: str) -> bool:
    for s in stmts:
        if isinstance(s, (ListInsertStmt, ListAppendStmt)) and s.target == target:
            return True
        if isinstance(s, IfStmt) and (
            _branch_adds_to(s.then_body, target) or _branch_adds_to(s.else_body, target)
        ):
            return True
        if isinstance(s, SwitchStmt) and (
            any(_branch_adds_to(c.body, target) for c in s.cases)
            or _branch_adds_to(s.default_body, target)
        ):
            return True
        if isinstance(s, (ForEachStmt, ForRangeStmt, WhileStmt)) and _branch_adds_to(
            s.body, target
        ):
            return True
    return False


def _has_asymmetric_insert(stmts: list[IRStatement], target: str) -> bool:
    for s in stmts:
        if isinstance(s, IfStmt):
            t_adds = _branch_adds_to(s.then_body, target)
            e_adds = _branch_adds_to(s.else_body, target)
            if t_adds != e_adds:
                return True
            if _has_asymmetric_insert(s.then_body, target) or _has_asymmetric_insert(
                s.else_body, target
            ):
                return True
        elif isinstance(s, SwitchStmt):
            if any(_has_asymmetric_insert(c.body, target) for c in s.cases) or _has_asymmetric_insert(
                s.default_body, target
            ):
                return True
        elif isinstance(s, (ForEachStmt, ForRangeStmt, WhileStmt)):
            if _has_asymmetric_insert(s.body, target):
                return True
    return False


def _contains_loop_with_asymmetric_insert(stmts: list[IRStatement], target: str) -> bool:
    for s in stmts:
        if isinstance(s, (ForEachStmt, ForRangeStmt, WhileStmt)):
            if _has_asymmetric_insert(s.body, target) or _contains_loop_with_asymmetric_insert(
                s.body, target
            ):
                return True
        elif isinstance(s, IfStmt):
            if _contains_loop_with_asymmetric_insert(
                s.then_body, target
            ) or _contains_loop_with_asymmetric_insert(s.else_body, target):
                return True
        elif isinstance(s, SwitchStmt):
            if any(
                _contains_loop_with_asymmetric_insert(c.body, target) for c in s.cases
            ) or _contains_loop_with_asymmetric_insert(s.default_body, target):
                return True
    return False


def _returns_index_of(stmts: list[IRStatement], target: str) -> bool:
    for s in stmts:
        if isinstance(s, ReturnStmt) and isinstance(s.value, ListIndexExpr):
            if isinstance(s.value.target, VarRefExpr) and s.value.target.name == target:
                return True
        elif isinstance(s, IfStmt):
            if _returns_index_of(s.then_body, target) or _returns_index_of(s.else_body, target):
                return True
        elif isinstance(s, SwitchStmt):
            if any(_returns_index_of(c.body, target) for c in s.cases) or _returns_index_of(
                s.default_body, target
            ):
                return True
        elif isinstance(s, (ForEachStmt, ForRangeStmt, WhileStmt)):
            if _returns_index_of(s.body, target):
                return True
    return False


def _collect_empty_list_decls(stmts: list[IRStatement]) -> list[str]:
    names: list[str] = []
    for s in stmts:
        if (
            isinstance(s, VarDeclStmt)
            and isinstance(s.value, ListLiteralExpr)
            and len(s.value.elements) == 0
        ):
            names.append(s.name)
        elif isinstance(s, IfStmt):
            names.extend(_collect_empty_list_decls(s.then_body))
            names.extend(_collect_empty_list_decls(s.else_body))
        elif isinstance(s, SwitchStmt):
            for c in s.cases:
                names.extend(_collect_empty_list_decls(c.body))
            names.extend(_collect_empty_list_decls(s.default_body))
    return names


def _build_lossy_partial_sort_ambiguity(
    statement_id: int,
    func_stmt: FuncDefStmt,
) -> AmbiguityDiagnostic | None:
    if len(func_stmt.params) != 1:
        return None
    param = func_stmt.params[0]
    elem_t = _element_type_of(param.param_type)
    if elem_t is None or elem_t != func_stmt.return_type:
        return None

    empty_lists = _collect_empty_list_decls(func_stmt.body)
    acc_name: str | None = None
    for cand_acc in empty_lists:
        if _contains_loop_with_asymmetric_insert(func_stmt.body, cand_acc) and _returns_index_of(
            func_stmt.body, cand_acc
        ):
            acc_name = cand_acc
            break

    if acc_name is None:
        return None

    # Ensure the literal function itself is type-valid before offering it as Option 2
    checker = _StaticChecker()
    checker.check_stmt(func_stmt, _Scope(), stmt_idx=statement_id)

    copy_var = "unsorted" if param.name != "unsorted" else "sorted_copy"
    opt1_fn = FuncDefStmt(
        name=func_stmt.name,
        params=func_stmt.params,
        return_type=func_stmt.return_type,
        source_line=func_stmt.source_line,
        body=[
            IfStmt(
                condition=BinaryOpExpr(
                    op="==",
                    left=ListLengthExpr(target=VarRefExpr(name=param.name)),
                    right=LiteralExpr(value=0, data_type="Int"),
                ),
                then_body=[FailStmt(message=LiteralExpr(value="Empty list", data_type="String"))],
                else_body=[],
            ),
            VarDeclStmt(
                name=copy_var,
                var_type=param.param_type,
                value=VarRefExpr(name=param.name),
            ),
            SortCollectionStmt(target=copy_var, direction="ascending"),
            ReturnStmt(
                value=ListIndexExpr(
                    target=VarRefExpr(name=copy_var),
                    index=BinaryOpExpr(
                        op="-",
                        left=ListLengthExpr(target=VarRefExpr(name=copy_var)),
                        right=LiteralExpr(value=1, data_type="Int"),
                    ),
                )
            ),
        ],
    )

    return AmbiguityDiagnostic(
        statement_id=statement_id,
        source_line=func_stmt.source_line or statement_id,
        source_text=f"function {func_stmt.name}({param.name})",
        reason=(
            f"Loop in `{func_stmt.name}` only inserts items into `{acc_name}` on one branch "
            f"(skipping larger elements in `else`), contradicting full-sort / largest-element intent."
        ),
        candidates=[
            AmbiguityCandidate(
                option=1,
                description=f"Sort all elements of `{param.name}` ascending and return the last (largest) item",
                canonical_meme=to_canonical_meme(ProgramIR(statements=[opt1_fn])),
                replacement_ir=[opt1_fn],
                replaces_whole_program=False,
            ),
            AmbiguityCandidate(
                option=2,
                description=f"Execute partial insertion into `{acc_name}` literally (skipping larger elements) and return `{acc_name}`'s last item",
                canonical_meme=to_canonical_meme(ProgramIR(statements=[func_stmt])),
                replacement_ir=[func_stmt],
                replaces_whole_program=False,
            ),
        ],
    )


def _build_loop_collision_ambiguity(
    statement_id: int,
    loop_stmt: ForEachStmt,
    preceding_stmts: list[IRStatement],
    following_stmts: list[IRStatement],
) -> AmbiguityDiagnostic:
    target = loop_stmt.collection
    direction = "ascending"
    min_bound = LiteralExpr(value=1, data_type="Int")
    max_bound = LiteralExpr(value=10, data_type="Int")

    for s in loop_stmt.body:
        if isinstance(s, SortCollectionStmt) and s.target == target:
            direction = s.direction
        elif isinstance(s, ClampCollectionStmt) and s.target == target:
            min_bound = s.min_val
            max_bound = s.max_val

    opt1_ir: list[IRStatement] = [SortCollectionStmt(target=target, direction=direction)]
    opt2_ir: list[IRStatement] = [
        ClampCollectionStmt(target=target, min_val=min_bound, max_val=max_bound),
        SortCollectionStmt(target=target, direction=direction),
    ]
    bounds_str = f"[{format_expr(min_bound)}, {format_expr(max_bound)}]"

    candidates: list[AmbiguityCandidate] = [
        AmbiguityCandidate(
            option=1,
            description=f"Mutate `{target}` by sorting all elements in {direction} order",
            canonical_meme=to_canonical_meme(ProgramIR(statements=opt1_ir)),
            replacement_ir=opt1_ir,
            replaces_whole_program=False,
        ),
        AmbiguityCandidate(
            option=2,
            description=f"Clamp each item in `{target}` to {bounds_str}, then sort {direction}",
            canonical_meme=to_canonical_meme(ProgramIR(statements=opt2_ir)),
            replacement_ir=opt2_ir,
            replaces_whole_program=False,
        ),
    ]

    # Check if an earlier VarDeclStmt initialized `target` with a RandomListExpr
    rebuilt_whole: list[IRStatement] = []
    found_random_decl = False
    for prev in preceding_stmts:
        if (
            isinstance(prev, VarDeclStmt)
            and prev.name == target
            and isinstance(prev.value, RandomListExpr)
        ):
            found_random_decl = True
            rebuilt_whole.append(
                VarDeclStmt(
                    name=prev.name,
                    var_type=prev.var_type,
                    value=RandomListExpr(
                        count=prev.value.count,
                        min_val=min_bound,
                        max_val=max_bound,
                        implicit_bounds=False,
                    ),
                    source_line=prev.source_line,
                )
            )
        else:
            rebuilt_whole.append(prev)

    if found_random_decl:
        rebuilt_whole.append(SortCollectionStmt(target=target, direction=direction))
        rebuilt_whole.extend(following_stmts)
        candidates.append(
            AmbiguityCandidate(
                option=3,
                description=f"Generate random integers restricted to {bounds_str} for `{target}` and sort {direction}",
                canonical_meme=to_canonical_meme(ProgramIR(statements=rebuilt_whole)),
                replacement_ir=rebuilt_whole,
                replaces_whole_program=True,
            )
        )

    return AmbiguityDiagnostic(
        statement_id=statement_id,
        source_line=loop_stmt.source_line or statement_id,
        source_text=f"for each {loop_stmt.item_var} in {target}: <mutates {target}>",
        reason=(
            f"Looping over `{target}` while performing a whole-collection mutation on `{target}` "
            "inside the loop body is semantically ambiguous."
        ),
        candidates=candidates,
    )


def _check_literal_bounds(lo: IRExpr, hi: IRExpr, stmt_idx: int | None) -> None:
    if (
        isinstance(lo, LiteralExpr)
        and isinstance(hi, LiteralExpr)
        and isinstance(lo.value, (int, float))
        and isinstance(hi.value, (int, float))
        and not isinstance(lo.value, bool)
        and not isinstance(hi.value, bool)
        and lo.value > hi.value
    ):
        raise StaticVerificationError(
            f"Minimum bound ({lo.value}) cannot exceed maximum bound ({hi.value})",
            stmt_idx,
        )


# ---------------------------------------------------------------------------
# Negative Indexing Policy (Phase 2 Task 13)
# ---------------------------------------------------------------------------
# Design decision: KEEP the static ban on negative indices across lists and
# strings (`ListIndexExpr`, `ListInsertStmt`, `ListSetIndexStmt`,
# `StringCharAtExpr`, `StringSliceExpr`) and upgrade the verifier diagnostic
# to suggest the explicit 0-based positive-index equivalent using
# `length of <list> - k` or `length of string <str> - k`.
# Both `LiteralExpr(value=-k, data_type="Int")` and
# `UnaryOpExpr(op="-", operand=LiteralExpr(value=k, data_type="Int"))` are
# recognized as negative literal indices.
def _extract_negative_int_literal(expr: IRExpr) -> int | None:
    if (
        isinstance(expr, LiteralExpr)
        and isinstance(expr.value, int)
        and not isinstance(expr.value, bool)
        and expr.value < 0
    ):
        return expr.value
    if (
        isinstance(expr, UnaryOpExpr)
        and expr.op == "-"
        and isinstance(expr.operand, LiteralExpr)
        and isinstance(expr.operand.value, int)
        and not isinstance(expr.operand.value, bool)
        and expr.operand.value > 0
    ):
        return -expr.operand.value
    return None


def _has_exit_stmt(stmts: list[IRStatement]) -> bool:
    for s in stmts:
        if isinstance(s, ExitStmt):
            return True
        if any(_has_exit_stmt(body) for body in iter_stmt_bodies(s)):
            return True
    return False


_VERIFIER_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _validate_identifier(name: str, kind: str, stmt_idx: int | None = None) -> None:
    if not _VERIFIER_IDENT_RE.fullmatch(name):
        raise StaticVerificationError(
            f"Invalid {kind} identifier `{name}`; expected `[A-Za-z_][A-Za-z0-9_]*`",
            stmt_idx,
        )


def _reject_builtin_record(name: str, stmt_idx: int | None = None) -> None:
    if name in ("Bytes", "FloatBuffer"):
        raise StaticVerificationError(
            f"cannot redefine built-in type: {name}", stmt_idx
        )
    if name in BUILTIN_RECORDS:
        raise StaticVerificationError(
            f"cannot redefine built-in record {name}", stmt_idx
        )


def _register_record_slot(
    records: dict[str, dict[str, MemeType]],
    name: str,
    stmt_idx: int | None = None,
) -> None:
    _reject_builtin_record(name, stmt_idx)
    if name in records and records[name]:
        raise StaticVerificationError(
            f"Duplicate record definition `{name}`", stmt_idx
        )
    records[name] = {}


class _StaticChecker:
    def __init__(self) -> None:
        self.functions: dict[str, tuple[list[MemeType], MemeType]] = {}
        self.records: dict[str, dict[str, MemeType]] = {
            name: {fn: ft for fn, ft in fields}
            for name, fields in BUILTIN_RECORDS.items()
        }

    def _expect_type(
        self,
        expr: IRExpr,
        expected: MemeType,
        scope: _Scope,
        stmt_idx: int | None,
        msg: str,
    ) -> MemeType:
        actual = self.infer_expr_type(expr, scope, stmt_idx)
        if actual != expected:
            raise StaticVerificationError(f"{msg}, got {actual}", stmt_idx)
        return actual

    def _infer_opt_with_fallback(
        self,
        default_val: IRExpr | None,
        base_type: MemeType,
        op_name: str,
        scope: _Scope,
        stmt_idx: int | None,
        *,
        none_is_optional: bool = True,
    ) -> MemeType:
        if default_val is not None and not isinstance(default_val, OptionalNoneExpr):
            self._expect_type(
                default_val,
                base_type,
                scope,
                stmt_idx,
                f"`{op_name}` fallback must have type {base_type}",
            )
            return base_type
        if default_val is not None or none_is_optional:
            return cast(MemeType, f"Optional<{base_type}>")
        return base_type

    def register_func_signature(
        self, stmt: FuncDefStmt, stmt_idx: int | None = None
    ) -> None:
        _validate_identifier(stmt.name, "function", stmt_idx)
        if stmt.name == "main":
            raise StaticVerificationError(
                "Error: do not define main() — Memelang programs are top-level statements; use 'call <fn>(...)' or top-level code",
                stmt_idx,
            )
        if stmt.name in MATH_FUNC_NAMES:
            raise StaticVerificationError(
                f"cannot redefine built-in math function: {stmt.name}",
                stmt_idx,
            )
        if stmt.name in self.functions:
            raise StaticVerificationError(
                f"Duplicate function definition `{stmt.name}`", stmt_idx
            )
        param_types: list[MemeType] = []
        fn_param_names: set[str] = set()
        for p in stmt.params:
            _validate_identifier(p.name, "parameter", stmt_idx)
            if p.param_type == "Void":
                raise StaticVerificationError(
                    f"Parameter `{p.name}` cannot have type Void", stmt_idx
                )
            self._validate_type(p.param_type, stmt_idx, allow_void=False)
            if p.name in fn_param_names:
                raise StaticVerificationError(
                    f"Duplicate parameter name `{p.name}` in function `{stmt.name}`", stmt_idx
                )
            fn_param_names.add(p.name)
            param_types.append(p.param_type)
        self._validate_type(stmt.return_type, stmt_idx, allow_void=True)
        self.functions[stmt.name] = (param_types, stmt.return_type)

    def _validate_type(
        self, meme_type: MemeType, stmt_idx: int | None, allow_void: bool = False
    ) -> None:
        if meme_type == "Void":
            if allow_void:
                return
            raise StaticVerificationError("Type `Void` is not allowed here", stmt_idx)
        if meme_type in ("Int", "Float", "Bool", "String", "Bytes", "FloatBuffer"):
            return
        if meme_type in self.records:
            return
        el_t = _element_type_of(meme_type)
        if el_t is not None:
            self._validate_type(el_t, stmt_idx, allow_void=False)
            return
        map_t = _map_types_of(meme_type)
        if map_t is not None:
            k_t, v_t = map_t
            if k_t not in ("Int", "Bool", "String"):
                raise StaticVerificationError(
                    f"Map key type must be Int, Bool, or String, got {k_t}", stmt_idx
                )
            self._validate_type(v_t, stmt_idx, allow_void=False)
            return
        opt_t = _optional_type_of(meme_type)
        if opt_t is not None:
            if opt_t.startswith("Optional<"):
                raise StaticVerificationError(
                    f"Nested Optional types are not allowed: `{meme_type}`", stmt_idx
                )
            self._validate_type(opt_t, stmt_idx, allow_void=False)
            return
        set_t = _set_type_of(meme_type)
        if set_t is not None:
            if set_t not in ("Int", "Float", "Bool", "String") and set_t not in self.records:
                raise StaticVerificationError(
                    f"Set element type must be Int, Float, Bool, String, or record, got `{set_t}`", stmt_idx
                )
            if self._type_contains_bytes(set_t):
                raise StaticVerificationError(
                    f"Set element type cannot contain Bytes or FloatBuffer: `{set_t}`", stmt_idx
                )
            self._validate_type(set_t, stmt_idx, allow_void=False)
            return
        raise StaticVerificationError(f"Unknown type `{meme_type}`", stmt_idx)

    def _type_contains_bytes(self, meme_type: str, visited: set[str] | None = None) -> bool:
        if meme_type in ("Bytes", "FloatBuffer"):
            return True
        opt_t = _optional_type_of(meme_type)
        if opt_t is not None:
            return self._type_contains_bytes(opt_t, visited)
        list_t = _element_type_of(meme_type)
        if list_t is not None:
            return self._type_contains_bytes(list_t, visited)
        set_t = _set_type_of(meme_type)
        if set_t is not None:
            return self._type_contains_bytes(set_t, visited)
        map_t = _map_types_of(meme_type)
        if map_t is not None:
            _, v_t = map_t
            return self._type_contains_bytes(v_t, visited)
        if meme_type in self.records:
            vis = set() if visited is None else set(visited)
            if meme_type in vis:
                return False
            vis.add(meme_type)
            for ftype in self.records[meme_type].values():
                if self._type_contains_bytes(ftype, vis):
                    return True
        return False

    def _validate_json_field_type(
        self,
        ftype: str,
        fname: str,
        rec_name: str,
        op_name: str,
        stmt_idx: int | None,
        allow_records: bool = True,
        visited_records: set[str] | None = None,
    ) -> None:
        if visited_records is None:
            visited_records = set()

        base_t = ftype[9:-1] if (ftype.startswith("Optional<") and ftype.endswith(">")) else ftype
        if base_t in self.records:
            if not allow_records:
                raise StaticVerificationError(
                    f"`{op_name}` record `{rec_name}` field `{fname}` has nested record type `{base_t}`; nested records in JSON are not supported",
                    stmt_idx,
                )
            if base_t not in visited_records:
                visited_records.add(base_t)
                for sub_fname, sub_ftype in self.records[base_t].items():
                    self._validate_json_field_type(
                        sub_ftype, sub_fname, base_t, op_name, stmt_idx, allow_records=True, visited_records=visited_records
                    )
            return

        if base_t in ("Int", "Float", "String", "Bool"):
            return

        if base_t.startswith("List<") and base_t.endswith(">"):
            el_t = base_t[5:-1]
            el_base = el_t[9:-1] if (el_t.startswith("Optional<") and el_t.endswith(">")) else el_t
            if el_base in self.records:
                if not allow_records:
                    raise StaticVerificationError(
                        f"`{op_name}` record `{rec_name}` field `{fname}` has nested record type `{el_base}`; nested records in JSON are not supported",
                        stmt_idx,
                    )
                if el_base not in visited_records:
                    visited_records.add(el_base)
                    for sub_fname, sub_ftype in self.records[el_base].items():
                        self._validate_json_field_type(
                            sub_ftype, sub_fname, el_base, op_name, stmt_idx, allow_records=True, visited_records=visited_records
                        )
                return
            if el_base in ("Int", "Float", "String", "Bool"):
                return
            raise StaticVerificationError(
                f"`{op_name}` record `{rec_name}` field `{fname}` has unsupported List element type `{el_t}` in JSON",
                stmt_idx,
            )

        if base_t.startswith("Set<") and base_t.endswith(">"):
            el_t = base_t[4:-1]
            if el_t in self.records:
                if not allow_records:
                    raise StaticVerificationError(
                        f"`{op_name}` record `{rec_name}` field `{fname}` has nested record type `{el_t}`; nested records in JSON are not supported",
                        stmt_idx,
                    )
                if el_t not in visited_records:
                    visited_records.add(el_t)
                    for sub_fname, sub_ftype in self.records[el_t].items():
                        self._validate_json_field_type(
                            sub_ftype, sub_fname, el_t, op_name, stmt_idx, allow_records=True, visited_records=visited_records
                        )
                return
            if el_t in ("Int", "Float", "String", "Bool"):
                return
            raise StaticVerificationError(
                f"`{op_name}` record `{rec_name}` field `{fname}` has unsupported Set element type `{el_t}` in JSON",
                stmt_idx,
            )

        if base_t.startswith("Map<") and base_t.endswith(">"):
            mt = _map_types_of(base_t)
            if not mt:
                raise StaticVerificationError(
                    f"`{op_name}` record `{rec_name}` field `{fname}` has invalid Map type `{base_t}`",
                    stmt_idx,
                )
            k_t, v_t = mt
            if k_t not in ("String", "Int"):
                raise StaticVerificationError(
                    f"`{op_name}` record `{rec_name}` field `{fname}` Map key must be String or Int in JSON, got `{k_t}`",
                    stmt_idx,
                )
            v_base = v_t[9:-1] if (v_t.startswith("Optional<") and v_t.endswith(">")) else v_t
            if v_base in self.records:
                if not allow_records:
                    raise StaticVerificationError(
                        f"`{op_name}` record `{rec_name}` field `{fname}` has nested record type `{v_base}`; nested records in JSON are not supported",
                        stmt_idx,
                    )
                if v_base not in visited_records:
                    visited_records.add(v_base)
                    for sub_fname, sub_ftype in self.records[v_base].items():
                        self._validate_json_field_type(
                            sub_ftype, sub_fname, v_base, op_name, stmt_idx, allow_records=True, visited_records=visited_records
                        )
                return
            if v_base in ("Int", "Float", "String", "Bool"):
                return
            if v_base.startswith("List<") or v_base.startswith("Set<") or v_base.startswith("Map<"):
                self._validate_json_field_type(
                    v_base, fname, rec_name, op_name, stmt_idx, allow_records=allow_records, visited_records=visited_records
                )
                return
            raise StaticVerificationError(
                f"`{op_name}` record `{rec_name}` field `{fname}` has unsupported Map value type `{v_t}` in JSON",
                stmt_idx,
            )

        raise StaticVerificationError(
            f"`{op_name}` record `{rec_name}` field `{fname}` has unsupported type `{ftype}` in JSON",
            stmt_idx,
        )

    def infer_expr_type(self, expr: IRExpr, scope: _Scope, stmt_idx: int | None) -> MemeType:
        if isinstance(expr, LiteralExpr):
            return expr.data_type

        if isinstance(expr, ListLiteralExpr):
            self._validate_type(expr.element_type, stmt_idx, allow_void=False)
            for el in expr.elements:
                el_t = self.infer_expr_type(el, scope, stmt_idx)
                if el_t != expr.element_type:
                    raise StaticVerificationError(
                        f"List literal expected {expr.element_type} elements, got {el_t}",
                        stmt_idx,
                    )
            return cast(MemeType, f"List<{expr.element_type}>")

        if isinstance(expr, VarRefExpr):
            found = scope.lookup(expr.name)
            if found is None:
                raise StaticVerificationError(
                    f"Reference to undeclared variable `{expr.name}`", stmt_idx
                )
            return found

        if isinstance(expr, RandomIntExpr):
            lo_t = self.infer_expr_type(expr.min_val, scope, stmt_idx)
            hi_t = self.infer_expr_type(expr.max_val, scope, stmt_idx)
            if lo_t != "Int" or hi_t != "Int":
                raise StaticVerificationError(
                    f"RandomIntExpr bounds must be Int, got ({lo_t}, {hi_t})", stmt_idx
                )
            _check_literal_bounds(expr.min_val, expr.max_val, stmt_idx)
            return "Int"

        if isinstance(expr, RandomListExpr):
            c_t = self.infer_expr_type(expr.count, scope, stmt_idx)
            lo_t = self.infer_expr_type(expr.min_val, scope, stmt_idx)
            hi_t = self.infer_expr_type(expr.max_val, scope, stmt_idx)
            if c_t != "Int" or lo_t != "Int" or hi_t != "Int":
                raise StaticVerificationError(
                    f"RandomListExpr count and bounds must be Int, got ({c_t}, {lo_t}, {hi_t})",
                    stmt_idx,
                )
            _check_literal_bounds(expr.min_val, expr.max_val, stmt_idx)
            return "List<Int>"

        if isinstance(expr, UnaryOpExpr):
            op_t = self.infer_expr_type(expr.operand, scope, stmt_idx)
            if expr.op == "not":
                if op_t != "Bool":
                    raise StaticVerificationError(
                        f"`not` requires Bool operand, got {op_t}", stmt_idx
                    )
                return "Bool"
            if op_t not in ("Int", "Float"):
                raise StaticVerificationError(
                    f"Unary `-` requires numeric operand, got {op_t}", stmt_idx
                )
            return op_t

        if isinstance(expr, BinaryOpExpr):
            left_t = self.infer_expr_type(expr.left, scope, stmt_idx)
            right_t = self.infer_expr_type(expr.right, scope, stmt_idx)

            if expr.op in ("/", "//", "%") and isinstance(expr.right, LiteralExpr):
                if expr.right.value in (0, 0.0) and not isinstance(expr.right.value, bool):
                    raise StaticVerificationError(
                        f"Division or modulo by literal zero (`{expr.op} 0`)", stmt_idx
                    )

            if expr.op == "//":
                if left_t == "Int" and right_t == "Int":
                    return "Int"
                raise StaticVerificationError(
                    f"Incompatible operand types for `//`: {left_t} and {right_t}",
                    stmt_idx,
                )

            if expr.op == "+":
                if left_t == right_t and left_t in ("Int", "Float", "String"):
                    return left_t
                raise StaticVerificationError(
                    f"Incompatible operand types for `+`: {left_t} and {right_t}", stmt_idx
                )

            if expr.op in ("-", "*", "/", "%"):
                if left_t == right_t and left_t in ("Int", "Float"):
                    return left_t
                raise StaticVerificationError(
                    f"Incompatible operand types for `{expr.op}`: {left_t} and {right_t}",
                    stmt_idx,
                )

            if expr.op in ("<", "<=", ">", ">="):
                if left_t == right_t and left_t in ("Int", "Float", "String"):
                    return "Bool"
                raise StaticVerificationError(
                    f"Incompatible comparison `{expr.op}` between {left_t} and {right_t}",
                    stmt_idx,
                )

            if expr.op in ("==", "!="):
                if left_t == right_t and left_t != "Void":
                    return "Bool"
                raise StaticVerificationError(
                    f"Incompatible equality check `{expr.op}` between {left_t} and {right_t}",
                    stmt_idx,
                )

            if expr.op in ("and", "or"):
                if left_t == "Bool" and right_t == "Bool":
                    return "Bool"
                raise StaticVerificationError(
                    f"Logical `{expr.op}` requires Bool operands, got {left_t} and {right_t}",
                    stmt_idx,
                )

        if isinstance(expr, ListLengthExpr):
            target_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            if _element_type_of(target_t) is None:
                raise StaticVerificationError(
                    f"`list_length` requires a List target, got {target_t}", stmt_idx
                )
            return "Int"

        if isinstance(expr, ListIndexExpr):
            target_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            if target_t == "Bytes":
                idx_t = self.infer_expr_type(expr.index, scope, stmt_idx)
                if idx_t != "Int":
                    raise StaticVerificationError(
                        f"Bytes index must be Int, got {idx_t}", stmt_idx
                    )
                neg_idx = _extract_negative_int_literal(expr.index)
                if neg_idx is not None:
                    raise StaticVerificationError(
                        f"Negative bytes index ({neg_idx}) is not allowed",
                        stmt_idx,
                    )
                return "Int"
            if target_t == "FloatBuffer":
                idx_t = self.infer_expr_type(expr.index, scope, stmt_idx)
                if idx_t != "Int":
                    raise StaticVerificationError(
                        f"FloatBuffer index must be Int, got {idx_t}", stmt_idx
                    )
                neg_idx = _extract_negative_int_literal(expr.index)
                if neg_idx is not None:
                    raise StaticVerificationError(
                        f"Negative float buffer index ({neg_idx}) is not allowed",
                        stmt_idx,
                    )
                return "Float"
            map_t = _map_types_of(target_t)
            if map_t is not None:
                k_t, v_t = map_t
                idx_t = self.infer_expr_type(expr.index, scope, stmt_idx)
                if idx_t != k_t:
                    raise StaticVerificationError(
                        f"Map key lookup expected {k_t}, got {idx_t}", stmt_idx
                    )
                return v_t
            elem_t = _element_type_of(target_t)
            if elem_t is None:
                raise StaticVerificationError(
                    f"`list_index` requires a List target, got {target_t}", stmt_idx
                )
            if isinstance(expr.target, VarRefExpr) and scope.is_unpopulated_empty_list(
                expr.target.name
            ):
                raise StaticVerificationError(
                    f"Indexing into list `{expr.target.name}` which was initialized empty and never populated",
                    stmt_idx,
                )
            idx_t = self.infer_expr_type(expr.index, scope, stmt_idx)
            if idx_t != "Int":
                raise StaticVerificationError(
                    f"List index must be Int, got {idx_t}", stmt_idx
                )
            neg_idx = _extract_negative_int_literal(expr.index)
            if neg_idx is not None:
                tgt_str = format_expr(expr.target)
                offset = -neg_idx
                raise StaticVerificationError(
                    f"Negative list index ({neg_idx}) is not allowed; use positive index `{tgt_str}[length of {tgt_str} - {offset}]` instead",
                    stmt_idx,
                )
            return elem_t

        if isinstance(expr, CallExpr):
            if expr.func_name not in self.functions:
                raise StaticVerificationError(
                    f"Call to undeclared function `{expr.func_name}`", stmt_idx
                )
            param_types, ret_type = self.functions[expr.func_name]
            if len(expr.args) != len(param_types):
                raise StaticVerificationError(
                    f"Function `{expr.func_name}` expects {len(param_types)} args, got {len(expr.args)}",
                    stmt_idx,
                )
            for arg_e, expected_t in zip(expr.args, param_types, strict=True):
                actual_t = self.infer_expr_type(arg_e, scope, stmt_idx)
                if actual_t != expected_t:
                    if actual_t == "Optional<Void>" and expected_t.startswith("Optional<"):
                        pass
                    else:
                        raise StaticVerificationError(
                            f"Argument to `{expr.func_name}` expected {expected_t}, got {actual_t}",
                            stmt_idx,
                        )
            if ret_type == "Void":
                raise StaticVerificationError(
                    f"Void function `{expr.func_name}` cannot be used as an expression value",
                    stmt_idx,
                )
            return ret_type

        if isinstance(expr, ReadInputExpr):
            return expr.target_type

        if isinstance(expr, StrEndsWithExpr):
            t_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            s_t = self.infer_expr_type(expr.suffix, scope, stmt_idx)
            if t_t != "String" or s_t != "String":
                raise StaticVerificationError(
                    f"`str_ends_with` requires String operands, got ({t_t}, {s_t})", stmt_idx
                )
            return "Bool"

        if isinstance(expr, StrStartsWithExpr):
            t_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            p_t = self.infer_expr_type(expr.prefix, scope, stmt_idx)
            if t_t != "String" or p_t != "String":
                raise StaticVerificationError(
                    f"`str_starts_with` requires String operands, got ({t_t}, {p_t})", stmt_idx
                )
            return "Bool"

        if isinstance(expr, StrContainsExpr):
            t_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            sub_t = self.infer_expr_type(expr.substring, scope, stmt_idx)
            if t_t != "String" or sub_t != "String":
                raise StaticVerificationError(
                    f"`str_contains` requires String operands, got ({t_t}, {sub_t})", stmt_idx
                )
            return "Bool"

        if isinstance(expr, StringReplaceExpr):
            t_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            o_t = self.infer_expr_type(expr.old, scope, stmt_idx)
            n_t = self.infer_expr_type(expr.new, scope, stmt_idx)
            if t_t != "String" or o_t != "String" or n_t != "String":
                raise StaticVerificationError(
                    f"`string_replace` requires String operands, got ({t_t}, {o_t}, {n_t})",
                    stmt_idx,
                )
            return "String"

        if isinstance(expr, (StringUpperExpr, StringLowerExpr, StringTrimExpr)):
            self._expect_type(
                expr.target, "String", scope, stmt_idx, f"`{expr.expr_type}` requires a String target"
            )
            return "String"

        if isinstance(expr, Sha256Expr):
            tgt_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            if tgt_t not in ("String", "Bytes"):
                raise StaticVerificationError(
                    f"`sha256` requires a String or Bytes target, got {tgt_t}", stmt_idx
                )
            return "String"

        if isinstance(expr, StringSplitExpr):
            target_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            sep_t = self.infer_expr_type(expr.separator, scope, stmt_idx)
            if target_t != "String" or sep_t != "String":
                raise StaticVerificationError(
                    f"`string_split` requires String operands, got ({target_t}, {sep_t})",
                    stmt_idx,
                )
            if (
                isinstance(expr.separator, LiteralExpr)
                and isinstance(expr.separator.value, str)
                and expr.separator.value == ""
            ):
                raise StaticVerificationError(
                    "`string_split` separator cannot be empty", stmt_idx
                )
            return "List<String>"

        if isinstance(expr, StringJoinExpr):
            items_t = self.infer_expr_type(expr.items, scope, stmt_idx)
            sep_t = self.infer_expr_type(expr.separator, scope, stmt_idx)
            if items_t != "List<String>" or sep_t != "String":
                raise StaticVerificationError(
                    f"`string_join` requires List<String> and String separator, got ({items_t}, {sep_t})",
                    stmt_idx,
                )
            return "String"

        if isinstance(expr, StringIndexOfExpr):
            target_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            sub_t = self.infer_expr_type(expr.substring, scope, stmt_idx)
            if target_t != "String" or sub_t != "String":
                raise StaticVerificationError(
                    f"`string_index_of` requires String operands, got ({target_t}, {sub_t})",
                    stmt_idx,
                )
            return "Int"

        if isinstance(expr, StringCharAtExpr):
            self._expect_type(
                expr.target, "String", scope, stmt_idx, "`string_char_at` requires a String target"
            )
            self._expect_type(
                expr.index, "Int", scope, stmt_idx, "`string_char_at` index must be Int"
            )
            neg_idx = _extract_negative_int_literal(expr.index)
            if neg_idx is not None:
                tgt_str = format_expr(expr.target)
                offset = -neg_idx
                raise StaticVerificationError(
                    f"Negative string index ({neg_idx}) is not allowed; use positive index `char at (length of string {tgt_str} - {offset}) of {tgt_str}` instead",
                    stmt_idx,
                )
            return "String"

        if isinstance(expr, FileExistsExpr):
            self._expect_type(
                expr.filepath, "String", scope, stmt_idx, "`file_exists` requires String filepath"
            )
            return "Bool"

        if isinstance(expr, FileStatExpr):
            self._expect_type(
                expr.filepath, "String", scope, stmt_idx, "`file_stat` requires String filepath"
            )
            return "Optional<FileStat>"

        if isinstance(expr, RealpathExpr):
            self._expect_type(
                expr.filepath, "String", scope, stmt_idx, "`realpath` requires String filepath"
            )
            return "Optional<String>"

        if isinstance(expr, PathWithinExpr):
            fp_t = self.infer_expr_type(expr.filepath, scope, stmt_idx)
            rt_t = self.infer_expr_type(expr.root, scope, stmt_idx)
            if fp_t != "String" or rt_t != "String":
                raise StaticVerificationError(
                    f"`path_within` requires String operands, got ({fp_t}, {rt_t})", stmt_idx
                )
            return "Bool"

        if isinstance(expr, MonotonicMsExpr):
            return "Int"

        if isinstance(expr, (ReadFileStringExpr, ReadFileLinesExpr)):
            self._expect_type(
                expr.filepath,
                "String",
                scope,
                stmt_idx,
                f"`{expr.expr_type}` requires String filepath",
            )
            base_t: MemeType = "String" if isinstance(expr, ReadFileStringExpr) else "List<String>"
            return self._infer_opt_with_fallback(
                expr.default_val,
                base_t,
                expr.expr_type,
                scope,
                stmt_idx,
                none_is_optional=False,
            )

        if isinstance(expr, ListFilesExpr):
            self._expect_type(
                expr.path, "String", scope, stmt_idx, "`list_files` requires String path"
            )
            return "List<String>"

        if isinstance(expr, ArgCountExpr):
            return "Int"

        if isinstance(expr, ArgAtExpr):
            self._expect_type(expr.index, "Int", scope, stmt_idx, "`arg_at` index must be Int")
            if (
                isinstance(expr.index, LiteralExpr)
                and isinstance(expr.index.value, int)
                and not isinstance(expr.index.value, bool)
                and expr.index.value < 0
            ):
                raise StaticVerificationError(
                    f"Negative argument index ({expr.index.value}) is not allowed", stmt_idx
                )
            return "String"

        if isinstance(expr, ReadJsonListExpr):
            self._expect_type(
                expr.filepath, "String", scope, stmt_idx, "`read_json_list` requires String filepath"
            )
            if expr.element_type not in ("Int", "Float", "String", "Bool"):
                raise StaticVerificationError(
                    f"`read_json_list` element_type must be Int, Float, String, or Bool, got {expr.element_type}",
                    stmt_idx,
                )
            target_list_t = cast(MemeType, f"List<{expr.element_type}>")
            return self._infer_opt_with_fallback(
                expr.default_val,
                target_list_t,
                "read_json_list",
                scope,
                stmt_idx,
                none_is_optional=False,
            )

        if isinstance(expr, StringLengthExpr):
            self._expect_type(
                expr.target, "String", scope, stmt_idx, "`string_length` requires a String target"
            )
            return "Int"

        if isinstance(expr, StringSliceExpr):
            target_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            if target_t != "String":
                raise StaticVerificationError(
                    f"`string_slice` requires a String target, got {target_t}", stmt_idx
                )
            start_t = self.infer_expr_type(expr.start, scope, stmt_idx)
            end_t = self.infer_expr_type(expr.end, scope, stmt_idx)
            if start_t != "Int" or end_t != "Int":
                raise StaticVerificationError(
                    f"`string_slice` indices must be Int, got ({start_t}, {end_t})", stmt_idx
                )
            neg_start = _extract_negative_int_literal(expr.start)
            neg_end = _extract_negative_int_literal(expr.end)
            if neg_start is not None or neg_end is not None:
                tgt_str = format_expr(expr.target)
                bad = neg_start if neg_start is not None else neg_end
                assert bad is not None
                raise StaticVerificationError(
                    f"Negative string slice index ({bad}) is not allowed; use positive index `length of string {tgt_str} - {-bad}` instead",
                    stmt_idx,
                )
            _check_literal_bounds(expr.start, expr.end, stmt_idx)
            return "String"

        if isinstance(expr, ParseIntExpr):
            self._expect_type(
                expr.target, "String", scope, stmt_idx, "`parse_int` requires String target"
            )
            return "Int"

        if isinstance(expr, ParseIntOrDefaultExpr):
            self._expect_type(
                expr.target, "String", scope, stmt_idx, "`parse_int_or_default` requires String target"
            )
            self._expect_type(
                expr.default_val,
                "Int",
                scope,
                stmt_idx,
                "`parse_int_or_default` default value must be Int",
            )
            return "Int"

        if isinstance(expr, (IsDigitExpr, IsLetterExpr, IsUpperExpr, IsLowerExpr)):
            self._expect_type(
                expr.target, "String", scope, stmt_idx, f"`{expr.expr_type}` requires String target"
            )
            return "Bool"

        if isinstance(expr, FloatOfExpr):
            self._expect_type(
                expr.target, "Int", scope, stmt_idx, "`float of` requires Int target"
            )
            return "Float"

        if isinstance(expr, IntOfExpr):
            self._expect_type(
                expr.target, "Float", scope, stmt_idx, "`int of` requires Float target"
            )
            return "Int"

        if isinstance(expr, MathConstExpr):
            return "Float"

        if isinstance(expr, MathFuncExpr):
            fn = expr.func
            argc = len(expr.args)
            if fn in ("abs", "min", "max", "clamp"):
                expected_argc = 1 if fn == "abs" else (2 if fn in ("min", "max") else 3)
                if argc != expected_argc:
                    raise StaticVerificationError(
                        f"`{fn}` expects {expected_argc} argument(s), got {argc}",
                        stmt_idx,
                    )
                arg_types = [self.infer_expr_type(a, scope, stmt_idx) for a in expr.args]
                first_t = arg_types[0]
                if first_t not in ("Int", "Float"):
                    raise StaticVerificationError(
                        f"`{fn}` requires Int or Float arguments, got {first_t}",
                        stmt_idx,
                    )
                for idx_a, at in enumerate(arg_types[1:], start=2):
                    if at != first_t:
                        raise StaticVerificationError(
                            f"`{fn}` argument {idx_a} must match type {first_t}, got {at}",
                            stmt_idx,
                        )
                return first_t
            if fn in ("floor", "ceil", "round", "sqrt", "exp", "log", "tanh", "sin", "cos"):
                if argc != 1:
                    raise StaticVerificationError(
                        f"`{fn}` expects 1 argument(s), got {argc}", stmt_idx
                    )
                self._expect_type(
                    expr.args[0], "Float", scope, stmt_idx, f"`{fn}` requires Float argument"
                )
                return "Int" if fn in ("floor", "ceil", "round") else "Float"
            if fn in ("pow", "atan2", "hypot"):
                if argc != 2:
                    raise StaticVerificationError(
                        f"`{fn}` expects 2 argument(s), got {argc}", stmt_idx
                    )
                self._expect_type(
                    expr.args[0], "Float", scope, stmt_idx, f"`{fn}` argument 1 requires Float"
                )
                self._expect_type(
                    expr.args[1], "Float", scope, stmt_idx, f"`{fn}` argument 2 requires Float"
                )
                return "Float"
            raise StaticVerificationError(f"unknown math function `{fn}`", stmt_idx)

        if isinstance(expr, NumberOfExpr):
            self._expect_type(
                expr.target, "String", scope, stmt_idx, "`number of` requires String target"
            )
            if isinstance(expr.target, LiteralExpr) and expr.target.data_type == "String":
                if not isinstance(expr.target.value, str) or len(expr.target.value) != 1:
                    raise StaticVerificationError(
                        f"`number of` requires a single-character string literal, got {expr.target.value!r}",
                        stmt_idx,
                    )
            return "Int"

        if isinstance(expr, CharacterOfExpr):
            self._expect_type(
                expr.target, "Int", scope, stmt_idx, "`character of` requires Int target"
            )
            if isinstance(expr.target, LiteralExpr) and expr.target.data_type == "Int":
                val = expr.target.value
                if isinstance(val, int) and (val < 0 or val > 0x10FFFF or (0xD800 <= val <= 0xDFFF)):
                    raise StaticVerificationError(
                        f"`character of` codepoint out of range: {val}", stmt_idx
                    )
            return "String"

        if isinstance(expr, FormatIntExpr):
            self._expect_type(
                expr.target, "Int", scope, stmt_idx, "`format_int` requires Int target"
            )
            return "String"

        if isinstance(expr, FormatFloatExpr):
            self._expect_type(
                expr.target, "Float", scope, stmt_idx, "`format_float` requires Float target"
            )
            if (
                not isinstance(expr.decimals, LiteralExpr)
                or expr.decimals.data_type != "Int"
                or not isinstance(expr.decimals.value, int)
            ):
                raise StaticVerificationError(
                    "`format_float` decimals must be a literal Int in range 0..10", stmt_idx
                )
            if not (0 <= expr.decimals.value <= 10):
                raise StaticVerificationError(
                    f"`format_float` decimals must be between 0 and 10, got {expr.decimals.value}", stmt_idx
                )
            return "String"

        if isinstance(expr, CurrentEpochExpr):
            return "Int"

        if isinstance(expr, EnvVarExpr):
            self._expect_type(
                expr.var_name,
                "String",
                scope,
                stmt_idx,
                f"`{expr.expr_type}` var_name must be String",
            )
            return self._infer_opt_with_fallback(
                expr.default_val, "String", expr.expr_type, scope, stmt_idx
            )

        if isinstance(expr, (RunCommandExpr, RunInteractiveExpr)):
            self._expect_type(
                expr.argv,
                "List<String>",
                scope,
                stmt_idx,
                f"`{expr.expr_type}` requires List<String> argv",
            )
            return "Optional<ProcessResult>" if isinstance(expr, RunCommandExpr) else "Optional<Int>"

        if isinstance(expr, CurrentDirExpr):
            return "String"

        if isinstance(expr, TryChangeDirExpr):
            self._expect_type(
                expr.path,
                "String",
                scope,
                stmt_idx,
                f"`{expr.expr_type}` requires String path",
            )
            return "Bool"

        if isinstance(expr, ReadLineOptExpr):
            return self._infer_opt_with_fallback(
                expr.default_val, "String", expr.expr_type, scope, stmt_idx
            )

        if isinstance(expr, IsTerminalExpr):
            return "Bool"

        if isinstance(expr, TerminalSizeExpr):
            return "Optional<TerminalSize>"

        if isinstance(expr, ReadKeyExpr):
            if expr.timeout_ms is not None:
                self._expect_type(
                    expr.timeout_ms,
                    "Int",
                    scope,
                    stmt_idx,
                    "`read_key` timeout must be Int",
                )
            return "Optional<String>"

        if isinstance(expr, RandomFloatExpr):
            if expr.min_val is not None or expr.max_val is not None:
                if expr.min_val is None or expr.max_val is None:
                    raise StaticVerificationError(
                        "`random_float` requires both bounds or neither", stmt_idx
                    )
                self._expect_type(
                    expr.min_val, "Float", scope, stmt_idx, "`random_float` lower bound must be Float"
                )
                self._expect_type(
                    expr.max_val, "Float", scope, stmt_idx, "`random_float` upper bound must be Float"
                )
                _check_literal_bounds(expr.min_val, expr.max_val, stmt_idx)
            return "Float"

        if isinstance(expr, SecureRandomHexExpr):
            self._expect_type(
                expr.num_bytes,
                "Int",
                scope,
                stmt_idx,
                "`secure_random_hex` byte count must be Int",
            )
            if _extract_negative_int_literal(expr.num_bytes) is not None:
                raise StaticVerificationError(
                    "secure random byte count cannot be negative", stmt_idx
                )
            return "String"

        if isinstance(expr, SecureRandomIntExpr):
            self._expect_type(
                expr.min_val, "Int", scope, stmt_idx, "`secure_random_int` lower bound must be Int"
            )
            self._expect_type(
                expr.max_val, "Int", scope, stmt_idx, "`secure_random_int` upper bound must be Int"
            )
            _check_literal_bounds(expr.min_val, expr.max_val, stmt_idx)
            return "Int"

        if isinstance(expr, RandomUuidExpr):
            return "String"

        if isinstance(expr, EmptyBytesExpr):
            return "Bytes"

        if isinstance(expr, BytesOfSizeExpr):
            self._expect_type(expr.size, "Int", scope, stmt_idx, "`bytes_of_size` size must be Int")
            if _extract_negative_int_literal(expr.size) is not None:
                raise StaticVerificationError("bytes size cannot be negative", stmt_idx)
            return "Bytes"

        if isinstance(expr, BytesFromStringExpr):
            self._expect_type(expr.target, "String", scope, stmt_idx, "`bytes_from_string` requires String")
            return "Bytes"

        if isinstance(expr, BytesFromListExpr):
            self._expect_type(expr.target, "List<Int>", scope, stmt_idx, "`bytes_from_list` requires List<Int>")
            return "Bytes"

        if isinstance(expr, StringFromBytesExpr):
            self._expect_type(expr.target, "Bytes", scope, stmt_idx, "`string_from_bytes` requires Bytes")
            return "Optional<String>"

        if isinstance(expr, BytesToHexExpr):
            self._expect_type(expr.target, "Bytes", scope, stmt_idx, "`bytes_to_hex` requires Bytes")
            return "String"

        if isinstance(expr, BytesLengthExpr):
            self._expect_type(expr.target, "Bytes", scope, stmt_idx, "`bytes_length` requires Bytes")
            return "Int"

        if isinstance(expr, BytesSliceExpr):
            self._expect_type(expr.target, "Bytes", scope, stmt_idx, "`bytes_slice` requires Bytes target")
            self._expect_type(expr.start, "Int", scope, stmt_idx, "`bytes_slice` start must be Int")
            self._expect_type(expr.end, "Int", scope, stmt_idx, "`bytes_slice` end must be Int")
            if _extract_negative_int_literal(expr.start) is not None:
                raise StaticVerificationError("bytes slice start cannot be negative", stmt_idx)
            if _extract_negative_int_literal(expr.end) is not None:
                raise StaticVerificationError("bytes slice end cannot be negative", stmt_idx)
            return "Bytes"

        if isinstance(expr, Sha256FileExpr):
            self._expect_type(expr.filepath, "String", scope, stmt_idx, "`sha256_file` requires String filepath")
            return "Optional<String>"

        if isinstance(expr, ReadFileBytesExpr):
            self._expect_type(expr.filepath, "String", scope, stmt_idx, "`read_file_bytes` requires String filepath")
            return "Optional<Bytes>"

        if isinstance(expr, ReadFileBytesChunkExpr):
            self._expect_type(expr.count, "Int", scope, stmt_idx, "`read_file_bytes_chunk` byte count must be Int")
            self._expect_type(expr.filepath, "String", scope, stmt_idx, "`read_file_bytes_chunk` requires String filepath")
            self._expect_type(expr.offset, "Int", scope, stmt_idx, "`read_file_bytes_chunk` offset must be Int")
            if _extract_negative_int_literal(expr.count) is not None:
                raise StaticVerificationError("byte count cannot be negative", stmt_idx)
            if _extract_negative_int_literal(expr.offset) is not None:
                raise StaticVerificationError("byte offset cannot be negative", stmt_idx)
            return "Optional<Bytes>"

        if isinstance(expr, Base64EncodeExpr):
            self._expect_type(expr.target, "Bytes", scope, stmt_idx, "`base64_encode` requires Bytes")
            return "String"

        if isinstance(expr, Base64DecodeExpr):
            self._expect_type(expr.target, "String", scope, stmt_idx, "`base64_decode` requires String")
            return "Optional<Bytes>"

        if isinstance(expr, EmptyFloatBufferExpr):
            return "FloatBuffer"

        if isinstance(expr, FloatBufferOfSizeExpr):
            self._expect_type(expr.size, "Int", scope, stmt_idx, "`float_buffer_of_size` size must be Int")
            if _extract_negative_int_literal(expr.size) is not None:
                raise StaticVerificationError("float buffer size cannot be negative", stmt_idx)
            return "FloatBuffer"

        if isinstance(expr, FloatBufferFromListExpr):
            self._expect_type(expr.target, "List<Float>", scope, stmt_idx, "`float_buffer_from_list` requires List<Float>")
            return "FloatBuffer"

        if isinstance(expr, ListFromFloatBufferExpr):
            self._expect_type(expr.target, "FloatBuffer", scope, stmt_idx, "`list_from_float_buffer` requires FloatBuffer")
            return "List<Float>"

        if isinstance(expr, BytesFromFloatBufferExpr):
            self._expect_type(expr.target, "FloatBuffer", scope, stmt_idx, "`bytes_from_float_buffer` requires FloatBuffer")
            return "Bytes"

        if isinstance(expr, FloatBufferFromBytesExpr):
            self._expect_type(expr.target, "Bytes", scope, stmt_idx, "`float_buffer_from_bytes` requires Bytes")
            return "Optional<FloatBuffer>"

        if isinstance(expr, FloatBufferLengthExpr):
            self._expect_type(expr.target, "FloatBuffer", scope, stmt_idx, "`float_buffer_length` requires FloatBuffer")
            return "Int"

        if isinstance(expr, FloatBufferSliceExpr):
            self._expect_type(expr.target, "FloatBuffer", scope, stmt_idx, "`float_buffer_slice` requires FloatBuffer target")
            self._expect_type(expr.start, "Int", scope, stmt_idx, "`float_buffer_slice` start must be Int")
            self._expect_type(expr.end, "Int", scope, stmt_idx, "`float_buffer_slice` end must be Int")
            if _extract_negative_int_literal(expr.start) is not None:
                raise StaticVerificationError("float buffer slice start cannot be negative", stmt_idx)
            if _extract_negative_int_literal(expr.end) is not None:
                raise StaticVerificationError("float buffer slice end cannot be negative", stmt_idx)
            return "FloatBuffer"

        if isinstance(expr, FloatBufferDotExpr):
            self._expect_type(expr.left, "FloatBuffer", scope, stmt_idx, "`float_buffer_dot` left must be FloatBuffer")
            self._expect_type(expr.right, "FloatBuffer", scope, stmt_idx, "`float_buffer_dot` right must be FloatBuffer")
            return "Float"

        if isinstance(expr, FloatBufferSumExpr):
            self._expect_type(expr.target, "FloatBuffer", scope, stmt_idx, "`float_buffer_sum` requires FloatBuffer")
            return "Float"

        if isinstance(expr, (ReadJsonRecordExpr, ReadJsonRecordsExpr)):
            self._expect_type(
                expr.filepath,
                "String",
                scope,
                stmt_idx,
                f"`{expr.expr_type}` filepath must be String",
            )
            if expr.record_name not in self.records:
                raise StaticVerificationError(
                    f"Unknown record `{expr.record_name}` in `{expr.expr_type}`", stmt_idx
                )
            rec_fields = self.records[expr.record_name]
            for fname, ftype in rec_fields.items():
                self._validate_json_field_type(
                    ftype, fname, expr.record_name, expr.expr_type, stmt_idx, allow_records=True
                )
            base_ret = cast(
                MemeType,
                expr.record_name
                if isinstance(expr, ReadJsonRecordExpr)
                else f"List<{expr.record_name}>",
            )
            return self._infer_opt_with_fallback(
                expr.default_val, base_ret, expr.expr_type, scope, stmt_idx
            )

        if isinstance(expr, RecordLiteralExpr):
            if expr.record_name not in self.records:
                raise StaticVerificationError(
                    f"Instantiation of unknown record `{expr.record_name}`", stmt_idx
                )
            expected_fields = self.records[expr.record_name]
            seen_fields: set[str] = set()
            for f in expr.fields:
                if f.name in seen_fields:
                    raise StaticVerificationError(
                        f"Duplicate field `{f.name}` in instantiation of `{expr.record_name}`", stmt_idx
                    )
                seen_fields.add(f.name)
                if f.name not in expected_fields:
                    raise StaticVerificationError(
                        f"Unknown field `{f.name}` for record `{expr.record_name}`", stmt_idx
                    )
                val_t = self.infer_expr_type(f.value, scope, stmt_idx)
                if val_t != expected_fields[f.name]:
                    if val_t == "Optional<Void>" and expected_fields[f.name].startswith("Optional<"):
                        pass
                    else:
                        raise StaticVerificationError(
                            f"Field `{f.name}` of `{expr.record_name}` expects {expected_fields[f.name]}, got {val_t}",
                            stmt_idx,
                        )
            missing = set(expected_fields.keys()) - seen_fields
            if missing:
                raise StaticVerificationError(
                    f"Missing required fields for record `{expr.record_name}`: {sorted(missing)}",
                    stmt_idx,
                )
            return expr.record_name

        if isinstance(expr, RecordFieldExpr):
            target_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            if target_t not in self.records:
                raise StaticVerificationError(
                    f"Field access `{expr.field_name}` on non-record type `{target_t}`", stmt_idx
                )
            rec_fields = self.records[target_t]
            if expr.field_name not in rec_fields:
                raise StaticVerificationError(
                    f"Record `{target_t}` has no field `{expr.field_name}`", stmt_idx
                )
            return rec_fields[expr.field_name]

        if isinstance(expr, MapLiteralExpr):
            map_type_str = f"Map<{expr.key_type}, {expr.value_type}>"
            self._validate_type(map_type_str, stmt_idx, allow_void=False)
            for e in expr.entries:
                k_t = self.infer_expr_type(e.key, scope, stmt_idx)
                v_t = self.infer_expr_type(e.value, scope, stmt_idx)
                if k_t != expr.key_type:
                    raise StaticVerificationError(
                        f"Map literal key expected {expr.key_type}, got {k_t}", stmt_idx
                    )
                if v_t != expr.value_type:
                    raise StaticVerificationError(
                        f"Map literal value expected {expr.value_type}, got {v_t}", stmt_idx
                    )
            return map_type_str

        if isinstance(expr, MapGetExpr):
            target_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            map_t = _map_types_of(target_t)
            if map_t is None:
                raise StaticVerificationError(
                    f"`map_get` requires a Map target, got {target_t}", stmt_idx
                )
            k_type, v_type = map_t
            key_t = self.infer_expr_type(expr.key, scope, stmt_idx)
            if key_t != k_type:
                raise StaticVerificationError(
                    f"Map key lookup expected {k_type}, got {key_t}", stmt_idx
                )
            if expr.default_val is not None:
                def_t = self.infer_expr_type(expr.default_val, scope, stmt_idx)
                if def_t != v_type:
                    raise StaticVerificationError(
                        f"Map default value expected {v_type}, got {def_t}", stmt_idx
                    )
            return v_type

        if isinstance(expr, MapHasKeyExpr):
            target_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            map_t = _map_types_of(target_t)
            if map_t is None:
                raise StaticVerificationError(
                    f"`map_has_key` requires a Map target, got {target_t}", stmt_idx
                )
            k_type, _ = map_t
            key_t = self.infer_expr_type(expr.key, scope, stmt_idx)
            if key_t != k_type:
                raise StaticVerificationError(
                    f"Map key check expected {k_type}, got {key_t}", stmt_idx
                )
            return "Bool"

        if isinstance(expr, OptionalNoneExpr):
            return "Optional<Void>"

        if isinstance(expr, OptionalWrapExpr):
            inner_t = self.infer_expr_type(expr.value, scope, stmt_idx)
            if inner_t.startswith("Optional<"):
                raise StaticVerificationError(
                    f"Cannot wrap an Optional type in another Optional: `{inner_t}`", stmt_idx
                )
            if inner_t == "Void":
                raise StaticVerificationError("Cannot create Optional<Void>", stmt_idx)
            return cast(MemeType, f"Optional<{inner_t}>")

        if isinstance(expr, OptionalIsNothingExpr):
            tgt_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            if not tgt_t.startswith("Optional<"):
                raise StaticVerificationError(
                    f"`is nothing` check requires an Optional operand, got `{tgt_t}`", stmt_idx
                )
            return "Bool"

        if isinstance(expr, OptionalUnwrapExpr):
            tgt_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            opt_inner = _optional_type_of(tgt_t)
            if opt_inner is None:
                raise StaticVerificationError(
                    f"Strict unwrap (`value of`) requires an Optional operand, got `{tgt_t}`", stmt_idx
                )
            return opt_inner

        if isinstance(expr, OptionalUnwrapOrDefaultExpr):
            tgt_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            opt_inner = _optional_type_of(tgt_t)
            if opt_inner is None:
                raise StaticVerificationError(
                    f"Safe unwrap (`or else`) requires an Optional operand, got `{tgt_t}`", stmt_idx
                )
            def_t = self.infer_expr_type(expr.default_val, scope, stmt_idx)
            if def_t != opt_inner:
                raise StaticVerificationError(
                    f"`or else` default expression type `{def_t}` does not match Optional payload type `{opt_inner}`",
                    stmt_idx,
                )
            return opt_inner

        if isinstance(expr, EmptySetExpr):
            self._validate_type(expr.element_type, stmt_idx, allow_void=False)
            if expr.element_type not in ("Int", "Float", "Bool", "String") and expr.element_type not in self.records:
                raise StaticVerificationError(
                    f"Set element type must be Int, Float, Bool, String, or record, got `{expr.element_type}`",
                    stmt_idx,
                )
            if self._type_contains_bytes(expr.element_type):
                raise StaticVerificationError(
                    f"Set element type cannot contain Bytes or FloatBuffer: `{expr.element_type}`",
                    stmt_idx,
                )
            return cast(MemeType, f"Set<{expr.element_type}>")

        if isinstance(expr, SetLiteralExpr):
            self._validate_type(expr.element_type, stmt_idx, allow_void=False)
            if expr.element_type not in ("Int", "Float", "Bool", "String") and expr.element_type not in self.records:
                raise StaticVerificationError(
                    f"Set element type must be Int, Float, Bool, String, or record, got `{expr.element_type}`",
                    stmt_idx,
                )
            if self._type_contains_bytes(expr.element_type):
                raise StaticVerificationError(
                    f"Set element type cannot contain Bytes or FloatBuffer: `{expr.element_type}`",
                    stmt_idx,
                )
            for el in expr.elements:
                el_t = self.infer_expr_type(el, scope, stmt_idx)
                if el_t != expr.element_type:
                    raise StaticVerificationError(
                        f"Set literal element type mismatch: expected `{expr.element_type}`, got `{el_t}`",
                        stmt_idx,
                    )
            return cast(MemeType, f"Set<{expr.element_type}>")

        if isinstance(expr, SetContainsExpr):
            target_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            set_t = _set_type_of(target_t)
            if set_t is None:
                raise StaticVerificationError(
                    f"`set_contains` requires a Set target, got {target_t}", stmt_idx
                )
            val_t = self.infer_expr_type(expr.value, scope, stmt_idx)
            if val_t != set_t:
                raise StaticVerificationError(
                    f"Set contains expected element of type `{set_t}`, got `{val_t}`", stmt_idx
                )
            return "Bool"

        if isinstance(expr, SetLengthExpr):
            target_t = self.infer_expr_type(expr.target, scope, stmt_idx)
            set_t = _set_type_of(target_t)
            if set_t is None:
                raise StaticVerificationError(
                    f"`set_length` requires a Set target, got {target_t}", stmt_idx
                )
            return "Int"

        raise StaticVerificationError(f"Unsupported expression node: {type(expr)!r}", stmt_idx)

    def check_stmt(
        self,
        stmt: IRStatement,
        scope: _Scope,
        stmt_idx: int | None,
        expected_return: MemeType | None = None,
        in_loop: bool = False,
        is_top_level: bool = True,
    ) -> bool:
        """Validates `stmt`; returns True iff statement guarantees a return on all paths."""
        if isinstance(stmt, VarDeclStmt):
            _validate_identifier(stmt.name, "variable", stmt_idx)
            if stmt.var_type == "Void":
                raise StaticVerificationError(
                    f"Variable `{stmt.name}` cannot have type Void", stmt_idx
                )
            self._validate_type(stmt.var_type, stmt_idx, allow_void=False)
            if stmt.name in scope.symbols:
                raise StaticVerificationError(
                    f"Variable `{stmt.name}` is already declared in this scope", stmt_idx
                )
            val_t = self.infer_expr_type(stmt.value, scope, stmt_idx)
            if val_t != stmt.var_type:
                if val_t == "Optional<Void>" and stmt.var_type.startswith("Optional<"):
                    pass
                else:
                    raise StaticVerificationError(
                        f"Variable `{stmt.name}` declared as {stmt.var_type} but initialized with {val_t}",
                        stmt_idx,
                    )
            is_empty = isinstance(stmt.value, ListLiteralExpr) and len(stmt.value.elements) == 0
            scope.define(stmt.name, stmt.var_type, is_empty_list=is_empty)
            return False

        if isinstance(stmt, AssignStmt):
            existing = scope.lookup(stmt.name)
            if existing is None:
                raise StaticVerificationError(
                    f"Assignment to undeclared variable `{stmt.name}`", stmt_idx
                )
            val_t = self.infer_expr_type(stmt.value, scope, stmt_idx)
            if val_t != existing:
                if val_t == "Optional<Void>" and existing.startswith("Optional<"):
                    pass
                else:
                    raise StaticVerificationError(
                        f"Cannot assign {val_t} to variable `{stmt.name}` of type {existing}",
                        stmt_idx,
                    )
            if not (isinstance(stmt.value, ListLiteralExpr) and len(stmt.value.elements) == 0):
                scope.mark_populated(stmt.name)
            return False

        if isinstance(stmt, CompoundAssignStmt):
            existing = scope.lookup(stmt.target)
            if existing is None:
                raise StaticVerificationError(
                    f"Compound assignment to undeclared variable `{stmt.target}`", stmt_idx
                )
            if existing not in ("Int", "Float"):
                raise StaticVerificationError(
                    f"Compound assignment (`{stmt.operator}`) requires Int or Float variable, but `{stmt.target}` has type {existing}",
                    stmt_idx,
                )
            val_t = self.infer_expr_type(stmt.value, scope, stmt_idx)
            if val_t != existing:
                raise StaticVerificationError(
                    f"Compound assignment (`{stmt.operator}`) on `{stmt.target}` ({existing}) requires {existing} operand, got {val_t}",
                    stmt_idx,
                )
            if stmt.operator == "/" and isinstance(stmt.value, LiteralExpr):
                if stmt.value.value in (0, 0.0) and not isinstance(stmt.value.value, bool):
                    raise StaticVerificationError(
                        "Division or modulo by literal zero (`/ 0`)", stmt_idx
                    )
            return False

        if isinstance(stmt, SortCollectionStmt):
            target_t = scope.lookup(stmt.target)
            if target_t is None:
                raise StaticVerificationError(
                    f"Cannot sort undeclared variable `{stmt.target}`", stmt_idx
                )
            elem_t = _element_type_of(target_t)
            if elem_t is None:
                raise StaticVerificationError(
                    f"`sort` requires a List variable, but `{stmt.target}` has type {target_t}",
                    stmt_idx,
                )
            if elem_t not in ("Int", "Float", "String", "Bool"):
                raise StaticVerificationError(
                    f"`sort` requires List<Int|Float|String|Bool>, got {target_t}",
                    stmt_idx,
                )
            return False

        if isinstance(stmt, ClampCollectionStmt):
            target_t = scope.lookup(stmt.target)
            if target_t is None:
                raise StaticVerificationError(
                    f"Cannot clamp undeclared variable `{stmt.target}`", stmt_idx
                )
            elem_t = _element_type_of(target_t)
            if elem_t not in ("Int", "Float"):
                raise StaticVerificationError(
                    f"`clamp` requires List<Int> or List<Float>, got {target_t}", stmt_idx
                )
            lo_t = self.infer_expr_type(stmt.min_val, scope, stmt_idx)
            hi_t = self.infer_expr_type(stmt.max_val, scope, stmt_idx)
            if lo_t != elem_t or hi_t != elem_t:
                raise StaticVerificationError(
                    f"Clamp bounds ({lo_t}, {hi_t}) must match element type {elem_t}", stmt_idx
                )
            _check_literal_bounds(stmt.min_val, stmt.max_val, stmt_idx)
            return False

        if isinstance(stmt, FilterCollectionStmt):
            target_t = scope.lookup(stmt.target)
            if target_t is None:
                raise StaticVerificationError(
                    f"Cannot filter undeclared variable `{stmt.target}`", stmt_idx
                )
            elem_t = _element_type_of(target_t)
            if elem_t is None:
                raise StaticVerificationError(
                    f"`filter` requires a List variable, got {target_t}", stmt_idx
                )
            pred_scope = _Scope(parent=scope)
            _validate_identifier(stmt.item_var, "filter item", stmt_idx)
            pred_scope.define(stmt.item_var, elem_t)
            pred_t = self.infer_expr_type(stmt.predicate, pred_scope, stmt_idx)
            if pred_t != "Bool":
                raise StaticVerificationError(
                    f"Filter predicate must evaluate to Bool, got {pred_t}", stmt_idx
                )
            return False

        if isinstance(stmt, ListAppendStmt):
            target_t = scope.lookup(stmt.target)
            if target_t is None:
                raise StaticVerificationError(
                    f"Cannot append to undeclared variable `{stmt.target}`", stmt_idx
                )
            elem_t = _element_type_of(target_t)
            if elem_t is None:
                raise StaticVerificationError(
                    f"`append` requires a List variable, got {target_t}", stmt_idx
                )
            val_t = self.infer_expr_type(stmt.value, scope, stmt_idx)
            if val_t != elem_t:
                raise StaticVerificationError(
                    f"Cannot append {val_t} to `{stmt.target}` of type {target_t}", stmt_idx
                )
            scope.mark_populated(stmt.target)
            return False

        if isinstance(stmt, ListInsertStmt):
            target_t = scope.lookup(stmt.target)
            if target_t is None:
                raise StaticVerificationError(
                    f"Cannot insert into undeclared variable `{stmt.target}`", stmt_idx
                )
            elem_t = _element_type_of(target_t)
            if elem_t is None:
                raise StaticVerificationError(
                    f"`list_insert` requires a List variable, got {target_t}", stmt_idx
                )
            idx_t = self.infer_expr_type(stmt.index, scope, stmt_idx)
            if idx_t != "Int":
                raise StaticVerificationError(
                    f"`list_insert` index must be Int, got {idx_t}", stmt_idx
                )
            neg_idx = _extract_negative_int_literal(stmt.index)
            if neg_idx is not None:
                raise StaticVerificationError(
                    f"Negative list insert index ({neg_idx}) is not allowed; use positive index `length of {stmt.target} - {-neg_idx}` instead",
                    stmt_idx,
                )
            val_t = self.infer_expr_type(stmt.value, scope, stmt_idx)
            if val_t != elem_t:
                raise StaticVerificationError(
                    f"Cannot insert {val_t} into `{stmt.target}` of type {target_t}", stmt_idx
                )
            scope.mark_populated(stmt.target)
            return False

        if isinstance(stmt, ListSetIndexStmt):
            target_t = scope.lookup(stmt.target)
            if target_t is None:
                raise StaticVerificationError(
                    f"Cannot set index of undeclared variable `{stmt.target}`", stmt_idx
                )
            if target_t == "Bytes":
                if stmt.nested_index is not None:
                    raise StaticVerificationError(
                        "Cannot nested-index into Bytes", stmt_idx
                    )
                idx_t = self.infer_expr_type(stmt.index, scope, stmt_idx)
                if idx_t != "Int":
                    raise StaticVerificationError(
                        f"`bytes` set index must be Int, got {idx_t}", stmt_idx
                    )
                neg_idx = _extract_negative_int_literal(stmt.index)
                if neg_idx is not None:
                    raise StaticVerificationError(
                        f"Negative bytes index ({neg_idx}) is not allowed",
                        stmt_idx,
                    )
                val_t = self.infer_expr_type(stmt.value, scope, stmt_idx)
                if val_t != "Int":
                    raise StaticVerificationError(
                        f"Cannot assign {val_t} to byte element of Bytes", stmt_idx
                    )
                return False
            if target_t == "FloatBuffer":
                if stmt.nested_index is not None:
                    raise StaticVerificationError(
                        "Cannot nested-index into FloatBuffer", stmt_idx
                    )
                idx_t = self.infer_expr_type(stmt.index, scope, stmt_idx)
                if idx_t != "Int":
                    raise StaticVerificationError(
                        f"`float buffer` set index must be Int, got {idx_t}", stmt_idx
                    )
                neg_idx = _extract_negative_int_literal(stmt.index)
                if neg_idx is not None:
                    raise StaticVerificationError(
                        f"Negative float buffer index ({neg_idx}) is not allowed",
                        stmt_idx,
                    )
                val_t = self.infer_expr_type(stmt.value, scope, stmt_idx)
                if val_t != "Float":
                    raise StaticVerificationError(
                        f"Cannot assign {val_t} to element of FloatBuffer", stmt_idx
                    )
                return False
            elem_t = _element_type_of(target_t)
            if elem_t is None:
                raise StaticVerificationError(
                    f"`list_set_index` requires a List variable, got {target_t}", stmt_idx
                )
            idx_t = self.infer_expr_type(stmt.index, scope, stmt_idx)
            if idx_t != "Int":
                raise StaticVerificationError(
                    f"`list_set_index` index must be Int, got {idx_t}", stmt_idx
                )
            if stmt.nested_index is not None:
                inner_elem_t = elem_t
                nested_elem_t = _element_type_of(inner_elem_t)
                if nested_elem_t is None:
                    raise StaticVerificationError(
                        f"Cannot nested-index into element of {target_t}", stmt_idx
                    )
                nidx_t = self.infer_expr_type(stmt.nested_index, scope, stmt_idx)
                if nidx_t != "Int":
                    raise StaticVerificationError(
                        f"`list_set_index` nested index must be Int, got {nidx_t}",
                        stmt_idx,
                    )
                elem_t = nested_elem_t
            neg_idx = _extract_negative_int_literal(stmt.index)
            if neg_idx is not None:
                raise StaticVerificationError(
                    f"Negative list set index ({neg_idx}) is not allowed; use positive index `set {stmt.target}[length of {stmt.target} - {-neg_idx}] to ...` instead",
                    stmt_idx,
                )
            val_t = self.infer_expr_type(stmt.value, scope, stmt_idx)
            if val_t != elem_t:
                raise StaticVerificationError(
                    f"Cannot assign {val_t} to element of {target_t}", stmt_idx
                )
            scope.mark_populated(stmt.target)
            return False

        if isinstance(stmt, ListRemoveStmt):
            target_t = scope.lookup(stmt.target)
            if target_t is None:
                raise StaticVerificationError(
                    f"Cannot remove item from undeclared variable `{stmt.target}`", stmt_idx
                )
            elem_t = _element_type_of(target_t)
            if elem_t is None:
                raise StaticVerificationError(
                    f"`list_remove` requires a List variable, got {target_t}", stmt_idx
                )
            if stmt.index is not None:
                idx_t = self.infer_expr_type(stmt.index, scope, stmt_idx)
                if idx_t != "Int":
                    raise StaticVerificationError(
                        f"`list_remove` index must be Int, got {idx_t}", stmt_idx
                    )
                neg_idx = _extract_negative_int_literal(stmt.index)
                if neg_idx is not None:
                    raise StaticVerificationError(
                        f"Negative list remove index ({neg_idx}) is not allowed; use `remove last item from {stmt.target}` or positive index `remove item (length of {stmt.target} - {-neg_idx}) from {stmt.target}` instead",
                        stmt_idx,
                    )
            return False

        if isinstance(stmt, FailStmt):
            self._expect_type(
                stmt.message, "String", scope, stmt_idx, "`fail_stmt` requires String message"
            )
            return True

        if isinstance(stmt, ExitStmt):
            self._expect_type(
                stmt.code, "Int", scope, stmt_idx, "`exit_stmt` requires Int code"
            )
            return True

        if isinstance(stmt, AssertStmt):
            self._expect_type(
                stmt.condition,
                "Bool",
                scope,
                stmt_idx,
                "`assert_stmt` condition must evaluate to Bool",
            )
            return False

        if isinstance(stmt, TestBlockStmt):
            if not is_top_level:
                raise StaticVerificationError(
                    "`test` block is only allowed at the top level", stmt_idx
                )
            if _has_exit_stmt(stmt.body):
                raise StaticVerificationError(
                    f"`exit with code` is not allowed inside test block `{stmt.name}`; use `assert` instead",
                    stmt_idx,
                )
            block_scope = _Scope(parent=scope)
            for s in stmt.body:
                self.check_stmt(
                    s,
                    block_scope,
                    stmt_idx,
                    expected_return=expected_return,
                    in_loop=in_loop,
                    is_top_level=False,
                )
            return False

        if isinstance(stmt, (PrintStmt, PrintErrorStmt, PrintRawStmt)):
            if isinstance(stmt, PrintErrorStmt):
                kw = "print error"
            elif isinstance(stmt, PrintRawStmt):
                kw = "print without newline"
            else:
                kw = "print"
            if not stmt.expressions:
                raise StaticVerificationError(f"`{kw}` requires at least one expression", stmt_idx)
            for e in stmt.expressions:
                self.infer_expr_type(e, scope, stmt_idx)
            return False

        if isinstance(stmt, IfStmt):
            self._expect_type(
                stmt.condition, "Bool", scope, stmt_idx, "`if` condition must evaluate to Bool"
            )
            then_scope = _Scope(parent=scope)
            then_ret = False
            for child in stmt.then_body:
                then_ret = (
                    self.check_stmt(
                        child,
                        then_scope,
                        stmt_idx,
                        expected_return,
                        in_loop=in_loop,
                        is_top_level=False,
                    )
                    or then_ret
                )
            else_ret = False
            if stmt.else_body:
                else_scope = _Scope(parent=scope)
                for child in stmt.else_body:
                    else_ret = (
                        self.check_stmt(
                            child,
                            else_scope,
                            stmt_idx,
                            expected_return,
                            in_loop=in_loop,
                            is_top_level=False,
                        )
                        or else_ret
                    )
            return then_ret and bool(stmt.else_body) and else_ret

        if isinstance(stmt, SwitchStmt):
            target_t = self.infer_expr_type(stmt.target, scope, stmt_idx)
            if target_t not in ("Int", "String", "Bool"):
                raise StaticVerificationError(
                    f"`match` expression must evaluate to Int, String, or Bool, got {target_t}",
                    stmt_idx,
                )
            if not stmt.cases and not stmt.default_body:
                raise StaticVerificationError(
                    "`match` statement must contain at least one `when` or `otherwise` clause",
                    stmt_idx,
                )
            seen_labels: set[tuple[type, Any]] = set()
            case_rets: list[bool] = []
            for case in stmt.cases:
                if not isinstance(case.value, LiteralExpr):
                    raise StaticVerificationError(
                        "Match `when` case label must be a literal", stmt_idx
                    )
                case_t = self.infer_expr_type(case.value, scope, stmt_idx)
                if case_t != target_t:
                    raise StaticVerificationError(
                        f"Match case label type `{case_t}` does not match expression type `{target_t}`",
                        stmt_idx,
                    )
                key = (type(case.value.value), case.value.value)
                if key in seen_labels:
                    raise StaticVerificationError(
                        f"Duplicate match case label `{case.value.value}`", stmt_idx
                    )
                seen_labels.add(key)
                case_scope = _Scope(parent=scope)
                c_ret = False
                for child in case.body:
                    c_ret = (
                        self.check_stmt(
                            child,
                            case_scope,
                            stmt_idx,
                            expected_return,
                            in_loop=in_loop,
                            is_top_level=False,
                        )
                        or c_ret
                    )
                case_rets.append(c_ret)

            default_ret = False
            if stmt.default_body:
                def_scope = _Scope(parent=scope)
                for child in stmt.default_body:
                    default_ret = (
                        self.check_stmt(
                            child,
                            def_scope,
                            stmt_idx,
                            expected_return,
                            in_loop=in_loop,
                            is_top_level=False,
                        )
                        or default_ret
                    )

            all_cases_ret = all(case_rets) if stmt.cases else False
            return all_cases_ret and bool(stmt.default_body) and default_ret

        if isinstance(stmt, ForEachStmt):
            if stmt.collection_expr is None:
                _validate_identifier(stmt.collection, "collection", stmt_idx)
            col_expr = (
                stmt.collection_expr
                if stmt.collection_expr is not None
                else VarRefExpr(name=stmt.collection)
            )
            col_t = self.infer_expr_type(col_expr, scope, stmt_idx)
            elem_t = _element_type_of(col_t)
            map_t = _map_types_of(col_t)
            set_t = _set_type_of(col_t)
            if elem_t is not None:
                item_t = elem_t
            elif map_t is not None:
                item_t = map_t[0]
            elif set_t is not None:
                item_t = set_t
            else:
                raise StaticVerificationError(
                    f"`for each` requires a List, Map, or Set collection, got {col_t}", stmt_idx
                )
            loop_scope = _Scope(parent=scope)
            _validate_identifier(stmt.item_var, "loop item", stmt_idx)
            if stmt.index_var is not None:
                _validate_identifier(stmt.index_var, "loop index", stmt_idx)
                if stmt.index_var == stmt.item_var:
                    raise StaticVerificationError(
                        f"`for each` index variable `{stmt.index_var}` cannot have the same name as item variable `{stmt.item_var}`",
                        stmt_idx,
                    )
                loop_scope.define(stmt.index_var, "Int")
            loop_scope.define(stmt.item_var, item_t)
            for child in stmt.body:
                self.check_stmt(
                    child,
                    loop_scope,
                    stmt_idx,
                    expected_return,
                    in_loop=True,
                    is_top_level=False,
                )
            return False

        if isinstance(stmt, ForRangeStmt):
            s_t = self.infer_expr_type(stmt.start, scope, stmt_idx)
            e_t = self.infer_expr_type(stmt.end, scope, stmt_idx)
            if s_t != "Int" or e_t != "Int":
                raise StaticVerificationError(
                    f"`for_range` bounds must be Int, got ({s_t}, {e_t})", stmt_idx
                )
            loop_scope = _Scope(parent=scope)
            _validate_identifier(stmt.loop_var, "loop", stmt_idx)
            loop_scope.define(stmt.loop_var, "Int")
            for child in stmt.body:
                self.check_stmt(
                    child,
                    loop_scope,
                    stmt_idx,
                    expected_return,
                    in_loop=True,
                    is_top_level=False,
                )
            return False

        if isinstance(stmt, WhileStmt):
            self._expect_type(
                stmt.condition, "Bool", scope, stmt_idx, "`while` condition must evaluate to Bool"
            )
            loop_scope = _Scope(parent=scope)
            for child in stmt.body:
                self.check_stmt(
                    child,
                    loop_scope,
                    stmt_idx,
                    expected_return,
                    in_loop=True,
                    is_top_level=False,
                )
            return False

        # Loop-control Scope Policy (Phase 2 Task 11):
        # `break` (`loop_break`) and `continue` (`loop_continue`) are legal ONLY inside
        # `for_each`, `for_range`, or `while_loop` bodies (`in_loop=True`). A `func_def`
        # introduces its own fresh scope and resets `in_loop=False`, so a `break` or
        # `continue` inside a function body (even if the function is defined inside a
        # loop body) is rejected unless enclosed by an inner loop inside that function.
        if isinstance(stmt, BreakStmt):
            if not in_loop:
                raise StaticVerificationError(
                    "`break` statement outside of a loop", stmt_idx
                )
            return False

        if isinstance(stmt, ContinueStmt):
            if not in_loop:
                raise StaticVerificationError(
                    "`continue` statement outside of a loop", stmt_idx
                )
            return False

        if isinstance(stmt, FuncDefStmt):
            if expected_return is not None:
                raise StaticVerificationError(
                    "Nested function definitions are not supported", stmt_idx
                )
            if stmt.name not in self.functions:
                self.register_func_signature(stmt, stmt_idx)

            param_types, ret_t = self.functions[stmt.name]
            fn_scope = _Scope(parent=None)
            for p in stmt.params:
                fn_scope.define(p.name, p.param_type)

            saw_return = False
            for child in stmt.body:
                saw_return = (
                    self.check_stmt(
                        child,
                        fn_scope,
                        stmt_idx,
                        stmt.return_type,
                        in_loop=False,
                        is_top_level=False,
                    )
                    or saw_return
                )
            if stmt.return_type != "Void" and not saw_return:
                raise StaticVerificationError(
                    f"Function `{stmt.name}` has return type {stmt.return_type} but does not return on all control paths",
                    stmt_idx,
                )
            return False

        if isinstance(stmt, ReturnStmt):
            if expected_return is None:
                raise StaticVerificationError("`return` statement outside of a function", stmt_idx)
            if expected_return == "Void":
                if stmt.value is not None:
                    raise StaticVerificationError(
                        "Void function cannot return a value", stmt_idx
                    )
                return True
            if stmt.value is None:
                raise StaticVerificationError(
                    f"Function expects return value of type {expected_return}", stmt_idx
                )
            ret_t = self.infer_expr_type(stmt.value, scope, stmt_idx)
            if ret_t != expected_return:
                if ret_t == "Optional<Void>" and expected_return.startswith("Optional<"):
                    pass
                else:
                    raise StaticVerificationError(
                        f"Return value has type {ret_t}, expected {expected_return}", stmt_idx
                    )
            return True

        if isinstance(stmt, RecordDefStmt):
            _validate_identifier(stmt.name, "record", stmt_idx)
            _reject_builtin_record(stmt.name, stmt_idx)
            if expected_return is not None:
                raise StaticVerificationError(
                    "Nested record definitions inside functions are not supported",
                    stmt_idx,
                )
            _register_record_slot(self.records, stmt.name, stmt_idx)
            fields: dict[str, MemeType] = {}
            for f in stmt.fields:
                _validate_identifier(f.name, "record field", stmt_idx)
                if f.field_type == "Void":
                    raise StaticVerificationError(
                        f"Record field `{f.name}` cannot have type Void", stmt_idx
                    )
                if f.field_type == stmt.name:
                    raise StaticVerificationError(
                        f"Record `{stmt.name}` cannot contain itself directly by value (use List<{stmt.name}> or Optional<{stmt.name}>)",
                        stmt_idx,
                    )
                self._validate_type(f.field_type, stmt_idx, allow_void=False)
                if f.name in fields:
                    raise StaticVerificationError(
                        f"Duplicate field name `{f.name}` in record `{stmt.name}`", stmt_idx
                    )
                fields[f.name] = f.field_type
            self.records[stmt.name] = fields
            return False

        if isinstance(stmt, RecordSetFieldStmt):
            target_t = scope.lookup(stmt.target)
            if target_t is None:
                raise StaticVerificationError(
                    f"Cannot set field on undeclared variable `{stmt.target}`", stmt_idx
                )
            if target_t not in self.records:
                raise StaticVerificationError(
                    f"Variable `{stmt.target}` of type `{target_t}` is not a record", stmt_idx
                )
            rec_fields = self.records[target_t]
            if stmt.field_name not in rec_fields:
                raise StaticVerificationError(
                    f"Record `{target_t}` has no field `{stmt.field_name}`", stmt_idx
                )
            val_t = self.infer_expr_type(stmt.value, scope, stmt_idx)
            if val_t != rec_fields[stmt.field_name]:
                raise StaticVerificationError(
                    f"Cannot assign {val_t} to field `{stmt.field_name}` of type {rec_fields[stmt.field_name]}",
                    stmt_idx,
                )
            return False

        if isinstance(stmt, MapSetStmt):
            target_t = scope.lookup(stmt.target)
            if target_t is None:
                raise StaticVerificationError(
                    f"Cannot set map entry on undeclared variable `{stmt.target}`", stmt_idx
                )
            map_t = _map_types_of(target_t)
            if map_t is None:
                raise StaticVerificationError(
                    f"`map_set` requires a Map variable, got {target_t}", stmt_idx
                )
            k_type, v_type = map_t
            key_t = self.infer_expr_type(stmt.key, scope, stmt_idx)
            if key_t != k_type:
                raise StaticVerificationError(
                    f"Map set key expected {k_type}, got {key_t}", stmt_idx
                )
            val_t = self.infer_expr_type(stmt.value, scope, stmt_idx)
            if val_t != v_type:
                raise StaticVerificationError(
                    f"Map set value expected {v_type}, got {val_t}", stmt_idx
                )
            return False

        if isinstance(stmt, SetAddStmt):
            target_t = scope.lookup(stmt.target)
            if target_t is None:
                raise StaticVerificationError(
                    f"Cannot add to undeclared variable `{stmt.target}`", stmt_idx
                )
            set_t = _set_type_of(target_t)
            if set_t is None:
                raise StaticVerificationError(
                    f"`set_add` requires a Set variable, got {target_t}", stmt_idx
                )
            val_t = self.infer_expr_type(stmt.value, scope, stmt_idx)
            if val_t != set_t:
                raise StaticVerificationError(
                    f"Set add expected element of type `{set_t}`, got `{val_t}`", stmt_idx
                )
            return False

        if isinstance(stmt, SetRemoveStmt):
            target_t = scope.lookup(stmt.target)
            if target_t is None:
                raise StaticVerificationError(
                    f"Cannot remove from undeclared variable `{stmt.target}`", stmt_idx
                )
            set_t = _set_type_of(target_t)
            if set_t is None:
                raise StaticVerificationError(
                    f"`set_remove` requires a Set variable, got {target_t}", stmt_idx
                )
            val_t = self.infer_expr_type(stmt.value, scope, stmt_idx)
            if val_t != set_t:
                raise StaticVerificationError(
                    f"Set remove expected element of type `{set_t}`, got `{val_t}`", stmt_idx
                )
            return False

        if isinstance(stmt, (WriteFileStmt, AppendFileStmt)):
            self._expect_type(
                stmt.filepath, "String", scope, stmt_idx, f"`{stmt.op}` requires String filepath"
            )
            self._expect_type(
                stmt.content, "String", scope, stmt_idx, f"`{stmt.op}` requires String content"
            )
            return False

        if isinstance(stmt, WriteFileBytesStmt):
            self._expect_type(
                stmt.data, "Bytes", scope, stmt_idx, "`write_file_bytes` requires Bytes data"
            )
            self._expect_type(
                stmt.filepath, "String", scope, stmt_idx, "`write_file_bytes` requires String filepath"
            )
            return False

        if isinstance(stmt, FillFloatBufferStmt):
            target_t = scope.lookup(stmt.target)
            if target_t is None:
                raise StaticVerificationError(
                    f"Cannot fill undeclared variable `{stmt.target}`", stmt_idx
                )
            if target_t != "FloatBuffer":
                raise StaticVerificationError(
                    f"`fill float buffer` requires FloatBuffer variable, got {target_t}", stmt_idx
                )
            val_t = self.infer_expr_type(stmt.value, scope, stmt_idx)
            if val_t != "Float":
                raise StaticVerificationError(
                    f"`fill float buffer` value must be Float, got {val_t}", stmt_idx
                )
            return False

        if isinstance(stmt, WriteJsonStmt):
            self._expect_type(
                stmt.filepath, "String", scope, stmt_idx, "`write_json` filepath must be String"
            )
            target_t = self.infer_expr_type(stmt.target, scope, stmt_idx)
            rec_name: str | None = None
            if target_t in self.records:
                rec_name = target_t
            elif target_t.startswith("List<") and target_t.endswith(">") and target_t[5:-1] in self.records:
                rec_name = target_t[5:-1]
            else:
                raise StaticVerificationError(
                    f"`write_json` target must be a Record or List<Record>, got {target_t}", stmt_idx
                )
            rec_fields = self.records[rec_name]
            for fname, ftype in rec_fields.items():
                self._validate_json_field_type(
                    ftype, fname, rec_name, "write_json", stmt_idx, allow_records=True
                )
            return False

        if isinstance(stmt, (CopyFileStmt, MoveFileStmt)):
            self._expect_type(
                stmt.src, "String", scope, stmt_idx, f"`{stmt.op}` requires String src"
            )
            self._expect_type(
                stmt.dst, "String", scope, stmt_idx, f"`{stmt.op}` requires String dst"
            )
            return False

        if isinstance(stmt, RenameFileStmt):
            self._expect_type(
                stmt.path, "String", scope, stmt_idx, "`rename_file` requires String path"
            )
            self._expect_type(
                stmt.new_name, "String", scope, stmt_idx, "`rename_file` requires String new_name"
            )
            return False

        if isinstance(stmt, (DeleteFileStmt, CreateDirectoryStmt, ChangeDirStmt)):
            self._expect_type(
                stmt.path, "String", scope, stmt_idx, f"`{stmt.op}` requires String path"
            )
            return False

        if isinstance(stmt, SetEnvVarStmt):
            self._expect_type(
                stmt.var_name, "String", scope, stmt_idx, f"`{stmt.op}` var_name must be String"
            )
            self._expect_type(
                stmt.value, "String", scope, stmt_idx, f"`{stmt.op}` value must be String"
            )
            return False

        if isinstance(stmt, (EnterRawModeStmt, ExitRawModeStmt)):
            return False

        if isinstance(stmt, SleepMsStmt):
            self._expect_type(
                stmt.duration_ms,
                "Int",
                scope,
                stmt_idx,
                "`sleep_ms` duration must be Int",
            )
            return False

        if isinstance(stmt, SeedRandomStmt):
            self._expect_type(
                stmt.seed,
                "Int",
                scope,
                stmt_idx,
                "`seed_random` seed must be Int",
            )
            return False

        if isinstance(stmt, ImportStmt):
            if not is_top_level:
                raise StaticVerificationError(
                    "`use` statement is only allowed at the top level", stmt_idx
                )
            return False

        if isinstance(stmt, CallStmt):
            if stmt.func_name not in self.functions:
                raise StaticVerificationError(
                    f"Call to undeclared function `{stmt.func_name}`", stmt_idx
                )
            param_types, _ = self.functions[stmt.func_name]
            if len(stmt.args) != len(param_types):
                raise StaticVerificationError(
                    f"Function `{stmt.func_name}` expects {len(param_types)} args, got {len(stmt.args)}",
                    stmt_idx,
                )
            for arg_e, expected_t in zip(stmt.args, param_types, strict=True):
                actual_t = self.infer_expr_type(arg_e, scope, stmt_idx)
                if actual_t != expected_t:
                    if actual_t == "Optional<Void>" and expected_t.startswith("Optional<"):
                        pass
                    else:
                        raise StaticVerificationError(
                            f"Argument to `{stmt.func_name}` expected {expected_t}, got {actual_t}",
                            stmt_idx,
                        )
            return False

        raise StaticVerificationError(f"Unsupported statement node: {type(stmt)!r}", stmt_idx)


def _expr_references_var(expr: IRExpr, name: str) -> bool:
    if isinstance(expr, VarRefExpr):
        return expr.name == name
    return any(_expr_references_var(child, name) for child in iter_child_exprs(expr))


_REFERENCE_DEST_STMTS = (
    CompoundAssignStmt,
    ListAppendStmt,
    ListInsertStmt,
    ListSetIndexStmt,
    ListRemoveStmt,
    FillFloatBufferStmt,
    RecordSetFieldStmt,
    MapSetStmt,
    SetAddStmt,
    SetRemoveStmt,
    Sha256Expr,
    SortCollectionStmt,
    ClampCollectionStmt,
    FilterCollectionStmt,
)


def _stmts_reference_var(stmts: list[IRStatement], name: str) -> bool:
    for s in stmts:
        if isinstance(s, AssignStmt) and s.name == name:
            return True
        if isinstance(s, _REFERENCE_DEST_STMTS) and s.target == name:
            return True
        if isinstance(s, ForEachStmt) and s.collection_expr is None and s.collection == name:
            return True
        if any(_expr_references_var(child, name) for child in iter_child_exprs(s)):
            return True
        if any(_stmts_reference_var(body, name) for body in iter_stmt_bodies(s)):
            return True
    return False


_MUTATE_DEST_STMTS = (
    CompoundAssignStmt,
    ListAppendStmt,
    ListInsertStmt,
    ListSetIndexStmt,
    ListRemoveStmt,
    FillFloatBufferStmt,
    SortCollectionStmt,
    ClampCollectionStmt,
    FilterCollectionStmt,
    RecordSetFieldStmt,
    MapSetStmt,
    SetAddStmt,
    SetRemoveStmt,
)


def _stmts_mutate_var(stmts: list[IRStatement], name: str) -> bool:
    for s in stmts:
        if isinstance(s, AssignStmt) and s.name == name:
            return True
        if isinstance(s, _MUTATE_DEST_STMTS) and s.target == name:
            return True
        if any(_stmts_mutate_var(body, name) for body in iter_stmt_bodies(s)):
            return True
    return False


# ---------------------------------------------------------------------------
# Sort-Into-Empty Normalization Policy (Phase 0 Task 6)
# ---------------------------------------------------------------------------
# Design decision: KEEP `_normalize_sort_into_empty` as an explicit, deterministic
# language-contract feature (documented in `docs/WRITING_GUIDE.md` Section 5).
# When an LLM or user declares an empty destination list `B`, sorts `A`, and
# subsequently reads only `B` (never mutating `B` or reading `A` again), the
# verifier rewrites `sort A` into `set B to A` + `sort B` so `B` receives the
# sorted elements.
def _normalize_sort_into_empty(stmts: list[IRStatement]) -> list[IRStatement]:
    unmutated_empty: list[str] = [
        s.name
        for s in stmts
        if isinstance(s, VarDeclStmt)
        and isinstance(s.value, ListLiteralExpr)
        and len(s.value.elements) == 0
        and not _stmts_mutate_var(stmts, s.name)
    ]
    out: list[IRStatement] = []
    for idx, s in enumerate(stmts):
        if isinstance(s, FuncDefStmt):
            out.append(
                FuncDefStmt(
                    name=s.name,
                    params=s.params,
                    return_type=s.return_type,
                    body=_normalize_sort_into_empty(s.body),
                    source_line=s.source_line,
                )
            )
            continue
        if isinstance(s, SortCollectionStmt) and unmutated_empty:
            rest = stmts[idx + 1 :]
            declared_before = {
                prev.name for prev in stmts[:idx] if isinstance(prev, VarDeclStmt)
            }
            matched_dst: str | None = None
            for cand in unmutated_empty:
                if (
                    cand != s.target
                    and cand in declared_before
                    and _stmts_reference_var(rest, cand)
                    and not _stmts_reference_var(rest, s.target)
                ):
                    matched_dst = cand
                    break
            if matched_dst is not None:
                unmutated_empty.remove(matched_dst)
                out.append(
                    AssignStmt(
                        name=matched_dst,
                        value=VarRefExpr(name=s.target),
                        source_line=s.source_line,
                    )
                )
                out.append(
                    SortCollectionStmt(
                        target=matched_dst,
                        direction=s.direction,
                        source_line=s.source_line,
                    )
                )
                continue
        out.append(s)
    return out


@dataclass
class _ModuleData:
    name: str
    path: Path
    rel_path: str
    sha256: str
    imports: list[str]
    records: list[RecordDefStmt]
    functions: list[FuncDefStmt]
    record_defs: dict[str, dict[str, MemeType]] = field(default_factory=dict)
    func_defs: dict[str, tuple[list[MemeType], MemeType]] = field(default_factory=dict)


def _resolve_and_verify_modules(
    root_statements: list[IRStatement],
    source_path: Path | str | None = None,
) -> tuple[
    list[IRStatement],
    dict[str, str],
    dict[str, tuple[list[MemeType], MemeType]],
    dict[str, dict[str, MemeType]],
]:
    root_imports: list[str] = [
        s.module for s in root_statements if isinstance(s, ImportStmt)
    ]
    if not root_imports:
        return [], {}, {}, {}

    root_path = Path(source_path).resolve() if source_path else Path.cwd().resolve()
    root_dir = root_path.parent if (root_path.is_file() or root_path.suffix == ".meme") else root_path
    root_name = root_path.stem if (root_path.is_file() or root_path.suffix == ".meme") else "main"

    module_map: dict[str, _ModuleData] = {}
    visited: set[str] = set()
    topo_order: list[str] = []

    def _load_and_traverse(mod_name: str, importing_dir: Path, stack: list[str], stack_names: list[str]) -> None:
        if not re.fullmatch(r"(?:\.\./)*(?:[A-Za-z0-9_][A-Za-z0-9_-]*/)*[A-Za-z_]\w*", mod_name):
            raise StaticVerificationError(f"Invalid module name: {mod_name!r}")
        rel_mod = f"{mod_name}.meme"
        cur = importing_dir
        for part in Path(rel_mod).parts:
            cur = cur / part
            if cur.is_symlink():
                raise StaticVerificationError(f"Refusing to import symlinked module: {mod_name}")
        raw_target = importing_dir / rel_mod
        if not raw_target.is_file():
            raise StaticVerificationError(f"Module file not found: {raw_target}")
        target_path = raw_target.resolve()

        canon_key = str(target_path)
        if canon_key in stack:
            cycle_start = stack.index(canon_key)
            cycle = [*stack_names[cycle_start:], mod_name]
            raise StaticVerificationError(f"Circular import detected: {' -> '.join(cycle)}")
        if canon_key in visited:
            module_map[mod_name] = module_map[canon_key]
            return

        text = target_path.read_text(encoding="utf-8")
        normalized = text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")
        sha256 = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        try:
            rel_path = target_path.relative_to(root_dir).as_posix()
        except ValueError:
            try:
                rel_path = target_path.relative_to(Path.cwd().resolve()).as_posix()
            except ValueError:
                import os
                rel_path = os.path.relpath(target_path, root_dir).replace("\\", "/")

        from memelang.llm.heuristic import HeuristicProvider

        syn = HeuristicProvider().synthesize(text, source_path=target_path)
        mod_imports: list[str] = []
        mod_records: list[RecordDefStmt] = []
        mod_funcs: list[FuncDefStmt] = []
        for it in syn.items:
            if isinstance(it, ImportStmt):
                mod_imports.append(it.module)
            elif isinstance(it, RecordDefStmt):
                mod_records.append(it)
            elif isinstance(it, FuncDefStmt):
                mod_funcs.append(it)
            elif isinstance(it, AmbiguityDiagnostic):
                raise StaticVerificationError(f"Ambiguity in module `{mod_name}`: {it.reason}")
            else:
                op_name = getattr(it, "op", type(it).__name__)
                raise StaticVerificationError(
                    f"Module `{mod_name}` may only contain functions, records, and `use` statements, found `{op_name}`"
                )

        mod_data = _ModuleData(
            name=mod_name,
            path=target_path,
            rel_path=rel_path,
            sha256=sha256,
            imports=mod_imports,
            records=mod_records,
            functions=mod_funcs,
        )
        module_map[mod_name] = mod_data
        module_map[canon_key] = mod_data

        stack.append(canon_key)
        stack_names.append(mod_name)
        mod_dir = target_path.parent
        for dep in mod_imports:
            _load_and_traverse(dep, mod_dir, stack, stack_names)
        stack.pop()
        stack_names.pop()

        visited.add(canon_key)
        topo_order.append(canon_key)

    initial_stack = [root_name]
    initial_names = [root_name]
    for mod in root_imports:
        _load_and_traverse(mod, root_dir, initial_stack, initial_names)

    # Global collision check across modules in topological order
    all_def_origins: dict[str, str] = {}
    for mod_name in topo_order:
        m = module_map[mod_name]
        for r in m.records:
            _reject_builtin_record(r.name)
            if r.name in all_def_origins:
                prev_mod = all_def_origins[r.name]
                if prev_mod != mod_name:
                    raise StaticVerificationError(
                        f"Collision: `{r.name}` is defined in both module `{m.name}` and module `{module_map[prev_mod].name}`"
                    )
            all_def_origins[r.name] = mod_name
        for f in m.functions:
            if f.name in all_def_origins:
                prev_mod = all_def_origins[f.name]
                if prev_mod != mod_name:
                    raise StaticVerificationError(
                        f"Collision: `{f.name}` is defined in both module `{m.name}` and module `{module_map[prev_mod].name}`"
                    )
            all_def_origins[f.name] = mod_name

    # Collision check with root definitions
    for s in root_statements:
        if isinstance(s, (RecordDefStmt, FuncDefStmt)) and s.name in all_def_origins:
            raise StaticVerificationError(
                f"Collision: imported `{s.name}` from module `{module_map[all_def_origins[s.name]].name}` collides with local definition"
            )
        if isinstance(s, VarDeclStmt) and s.name in all_def_origins:
            raise StaticVerificationError(
                f"Collision: local variable `{s.name}` collides with imported definition from module `{module_map[all_def_origins[s.name]].name}`"
            )

    # Verify each module in topological order (deps verified before dependents)
    for mod_name in topo_order:
        m = module_map[mod_name]
        mod_checker = _StaticChecker()
        # Direct imports only (no transitive re-export!)
        for dep_name in m.imports:
            dep_mod = module_map[dep_name]
            for r in dep_mod.records:
                mod_checker.records[r.name] = {f.name: f.field_type for f in r.fields}
            for f in dep_mod.functions:
                mod_checker.functions[f.name] = ([p.param_type for p in f.params], f.return_type)

        # Check records
        for r in m.records:
            _register_record_slot(mod_checker.records, r.name)
        for r in m.records:
            mod_checker.check_stmt(r, _Scope(), stmt_idx=None, is_top_level=True)
            m.record_defs[r.name] = mod_checker.records[r.name]

        # Register function signatures for mutual recursion
        for f in m.functions:
            mod_checker.register_func_signature(f, stmt_idx=None)
            m.func_defs[f.name] = mod_checker.functions[f.name]

        # Check functions
        for f in m.functions:
            mod_checker.check_stmt(f, _Scope(), stmt_idx=None, is_top_level=True)

    # Collect symbols visible to root (from root's direct imports only!)
    root_imported_funcs: dict[str, tuple[list[MemeType], MemeType]] = {}
    root_imported_records: dict[str, dict[str, MemeType]] = {}
    for mod_name in root_imports:
        m = module_map[mod_name]
        for r_name, r_fields in m.record_defs.items():
            root_imported_records[r_name] = r_fields
        for f_name, f_sig in m.func_defs.items():
            root_imported_funcs[f_name] = f_sig

    imported_definitions: list[IRStatement] = []
    module_files: dict[str, str] = {}
    for mod_name in topo_order:
        m = module_map[mod_name]
        imported_definitions.extend(m.records)
        imported_definitions.extend(m.functions)
        module_files[m.rel_path] = m.sha256

    return imported_definitions, module_files, root_imported_funcs, root_imported_records


def verify_program(program: ProgramIR, source_path: Path | str | None = None) -> ProgramIR:
    has_imports = any(isinstance(s, ImportStmt) for s in program.statements)
    checker = _StaticChecker()
    root_scope = _Scope()

    if has_imports:
        root_path = Path(source_path).resolve() if source_path else Path.cwd().resolve()
        root_dir = root_path.parent if (root_path.is_file() or root_path.suffix == ".meme") else root_path
        first_mod = next(s.module for s in program.statements if isinstance(s, ImportStmt))
        first_mod_path = (root_dir / f"{first_mod}.meme").resolve()

        if source_path is not None or first_mod_path.is_file() or not program.imported_definitions:
            imported_defs, mod_files, imp_funcs, imp_recs = _resolve_and_verify_modules(
                program.statements, source_path=source_path
            )
            program.imported_definitions = imported_defs
            program.module_files = mod_files
            checker.functions.update(imp_funcs)
            checker.records.update(imp_recs)
        else:
            imported_records: list[RecordDefStmt] = []
            imported_funcs: list[FuncDefStmt] = []
            imported_names: set[str] = set()
            for d in program.imported_definitions:
                if isinstance(d, RecordDefStmt):
                    _reject_builtin_record(d.name)
                    if d.name in imported_names:
                        raise StaticVerificationError(f"Duplicate imported definition `{d.name}`")
                    imported_names.add(d.name)
                    imported_records.append(d)
                elif isinstance(d, FuncDefStmt):
                    if d.name in imported_names:
                        raise StaticVerificationError(f"Duplicate imported definition `{d.name}`")
                    imported_names.add(d.name)
                    imported_funcs.append(d)
                else:
                    op_name = getattr(d, "op", type(d).__name__)
                    raise StaticVerificationError(
                        f"Imported definitions may only contain records and functions, found `{op_name}`"
                    )
            for s in program.statements:
                if isinstance(s, (RecordDefStmt, FuncDefStmt, VarDeclStmt)) and s.name in imported_names:
                    raise StaticVerificationError(
                        f"Collision: `{s.name}` collides with imported definition"
                    )
            for r in imported_records:
                _register_record_slot(checker.records, r.name)
            for r in imported_records:
                checker.check_stmt(r, _Scope(), stmt_idx=None, is_top_level=True)
            for f in imported_funcs:
                checker.register_func_signature(f, stmt_idx=None)
            for f in imported_funcs:
                checker.check_stmt(f, _Scope(), stmt_idx=None, is_top_level=True)
    elif program.imported_definitions:
        raise StaticVerificationError(
            "Program contains `imported_definitions` without any `use` import statements"
        )

    # Pass 1: register all records
    for idx, stmt in enumerate(program.statements, start=1):
        if isinstance(stmt, RecordDefStmt):
            _register_record_slot(checker.records, stmt.name, idx)
    for idx, stmt in enumerate(program.statements, start=1):
        if isinstance(stmt, RecordDefStmt):
            checker.check_stmt(stmt, root_scope, stmt_idx=idx, is_top_level=True)

    # Pass 1: register all top-level function signatures for mutual recursion
    for idx, stmt in enumerate(program.statements, start=1):
        if isinstance(stmt, FuncDefStmt):
            checker.register_func_signature(stmt, stmt_idx=idx)

    # Pass 2: check all statements in sequence
    for idx, stmt in enumerate(program.statements, start=1):
        if isinstance(stmt, RecordDefStmt):
            continue
        checker.check_stmt(stmt, root_scope, stmt_idx=idx, is_top_level=True)
    return program


def verify_synthesis(
    result: SynthesisResult | ProgramIR,
    detect_implicit_ambiguities: bool = True,
    source_path: Path | str | None = None,
) -> VerificationOutcome:
    if isinstance(result, ProgramIR):
        result = SynthesisResult(items=cast(list[SynthesisItem], result.statements))

    # Unwrap `FuncDefStmt(name="main", params=[], return_type="Void")` if no top-level main statements exist
    has_top_exec = any(
        not isinstance(it, (FuncDefStmt, RecordDefStmt, AmbiguityDiagnostic, ImportStmt, TestBlockStmt))
        for it in result.items
    )
    items_in: list[SynthesisItem] = []
    for it in result.items:
        if (
            not has_top_exec
            and isinstance(it, FuncDefStmt)
            and it.name == "main"
            and len(it.params) == 0
            and it.return_type == "Void"
        ):
            items_in.extend(it.body)
        else:
            items_in.append(it)

    normalized: list[SynthesisItem] = []
    ambiguities: list[AmbiguityDiagnostic] = []

    # Pass 1: Structural collision safety net on top-level statements
    concrete_prefix: list[IRStatement] = []
    for idx, item in enumerate(items_in):
        stmt_id = idx + 1
        if isinstance(item, AmbiguityDiagnostic):
            normalized.append(item)
            ambiguities.append(item)
            continue

        if detect_implicit_ambiguities:
            if (
                isinstance(item, ForEachStmt)
                and (item.collection_expr is None or isinstance(item.collection_expr, VarRefExpr))
                and _find_collection_mutations(item.body, item.collection)
            ):
                following = [
                    x for x in items_in[idx + 1 :] if not isinstance(x, AmbiguityDiagnostic)
                ]
                upgraded = _build_loop_collision_ambiguity(
                    statement_id=stmt_id,
                    loop_stmt=item,
                    preceding_stmts=list(concrete_prefix),
                    following_stmts=following,
                )
                normalized.append(upgraded)
                ambiguities.append(upgraded)
                continue

            if isinstance(item, FuncDefStmt):
                lossy_diag = _build_lossy_partial_sort_ambiguity(stmt_id, item)
                if lossy_diag is not None:
                    normalized.append(lossy_diag)
                    ambiguities.append(lossy_diag)
                    continue

        normalized.append(item)
        concrete_prefix.append(item)

    if ambiguities:
        return VerificationOutcome(
            program=None,
            ambiguities=ambiguities,
            normalized_items=normalized,
        )

    # Pass 2: Normalize `sort A into B` when `B` is an unmutated empty list, then verify
    concrete_stmts = _normalize_sort_into_empty([cast(IRStatement, x) for x in normalized])
    prog = verify_program(ProgramIR(statements=concrete_stmts), source_path=source_path)
    return VerificationOutcome(
        program=prog,
        ambiguities=[],
        normalized_items=[*concrete_stmts],
    )
