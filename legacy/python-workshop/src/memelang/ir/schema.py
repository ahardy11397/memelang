"""Pydantic v2 Intermediate Representation (IR) schema for Memelang."""

from __future__ import annotations

import re
from typing import Annotated, Literal, get_args
from pydantic import BaseModel, ConfigDict, Field, model_validator

MemeType = str
SetType = str
_IDENT_PATTERN = r"^[A-Za-z_][A-Za-z0-9_]*$"
Identifier = Annotated[str, Field(pattern=_IDENT_PATTERN)]

BUILTIN_RECORDS: dict[str, tuple[tuple[str, str], ...]] = {
    "ProcessResult": (
        ("exit_code", "Int"),
        ("stdout", "String"),
        ("stderr", "String"),
    ),
    "TerminalSize": (
        ("rows", "Int"),
        ("cols", "Int"),
    ),
    "FileStat": (
        ("size", "Int"),
        ("mtime", "Int"),
        ("ctime", "Int"),
        ("is_file", "Bool"),
        ("is_dir", "Bool"),
        ("is_symlink", "Bool"),
    ),
}

# Scope guard (Phase 2 Task 16): Bitwise and shift operators (`&`, `|`, `^`, `<<`, `>>`)
# are intentionally deferred because Python's unbounded arbitrary-precision ints vs
# 64-bit signed ints (`i64` / `long long`) in Rust and C++ make bitwise parity a trap.
BinaryOperator = Literal[
    "+",
    "-",
    "*",
    "/",
    "//",
    "%",
    "==",
    "!=",
    "<",
    "<=",
    ">",
    ">=",
    "and",
    "or",
]

CompoundOperator = Literal["+", "-", "*", "/"]
UnaryOperator = Literal["-", "not"]
SortDirection = Literal["ascending", "descending"]


class IRNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @classmethod
    def model_json_schema(cls, *args, **kwargs) -> dict:  # type: ignore[override]
        schema = super().model_json_schema(*args, **kwargs)

        def _enforce_discriminators(obj: object) -> None:
            if isinstance(obj, dict):
                props = obj.get("properties")
                if isinstance(props, dict):
                    req = list(obj.get("required") or [])
                    for tag in ("op", "expr_type"):
                        if tag in props and tag not in req:
                            req.append(tag)
                    if req:
                        obj["required"] = req
                for val in obj.values():
                    _enforce_discriminators(val)
            elif isinstance(obj, list):
                for el in obj:
                    _enforce_discriminators(el)

        _enforce_discriminators(schema)
        return schema


# --- Expressions ---


class LiteralExpr(IRNode):
    expr_type: Literal["literal"] = "literal"
    value: bool | int | float | str
    data_type: MemeType

    @model_validator(mode="after")
    def _validate_literal_type(self) -> LiteralExpr:
        if self.data_type == "Bool":
            if not isinstance(self.value, bool):
                raise ValueError(f"Expected Bool literal, got {type(self.value).__name__}")
        elif self.data_type == "Int":
            if isinstance(self.value, bool) or not isinstance(self.value, int):
                raise ValueError(f"Expected Int literal, got {type(self.value).__name__}")
        elif self.data_type == "Float":
            if isinstance(self.value, bool) or not isinstance(self.value, (int, float)):
                raise ValueError(f"Expected Float literal, got {type(self.value).__name__}")
            self.value = float(self.value)
        elif self.data_type == "String":
            if not isinstance(self.value, str):
                raise ValueError(f"Expected String literal, got {type(self.value).__name__}")
        else:
            raise ValueError(f"Unsupported scalar literal data_type: {self.data_type}")
        return self


class ListLiteralExpr(IRNode):
    expr_type: Literal["list_literal"] = "list_literal"
    elements: list[IRExpr]
    element_type: MemeType


class SetLiteralExpr(IRNode):
    expr_type: Literal["set_literal"] = "set_literal"
    elements: list[IRExpr]
    element_type: MemeType


class VarRefExpr(IRNode):
    expr_type: Literal["var_ref"] = "var_ref"
    name: Identifier


class RandomIntExpr(IRNode):
    expr_type: Literal["random_int"] = "random_int"
    min_val: IRExpr
    max_val: IRExpr


class RandomListExpr(IRNode):
    expr_type: Literal["random_list"] = "random_list"
    count: IRExpr
    min_val: IRExpr
    max_val: IRExpr
    implicit_bounds: bool = False


class BinaryOpExpr(IRNode):
    expr_type: Literal["binary_op"] = "binary_op"
    op: BinaryOperator
    left: IRExpr
    right: IRExpr


class UnaryOpExpr(IRNode):
    expr_type: Literal["unary_op"] = "unary_op"
    op: UnaryOperator
    operand: IRExpr


class ListLengthExpr(IRNode):
    expr_type: Literal["list_length"] = "list_length"
    target: IRExpr


class ListIndexExpr(IRNode):
    expr_type: Literal["list_index"] = "list_index"
    target: IRExpr
    index: IRExpr


class CallExpr(IRNode):
    expr_type: Literal["call"] = "call"
    func_name: Identifier
    args: list[IRExpr] = Field(default_factory=list)


class ReadInputExpr(IRNode):
    expr_type: Literal["read_input"] = "read_input"
    prompt: str = ""
    target_type: Literal["Int", "Float", "Bool", "String"] = "String"


class StrEndsWithExpr(IRNode):
    expr_type: Literal["str_ends_with"] = "str_ends_with"
    target: IRExpr
    suffix: IRExpr


class StrStartsWithExpr(IRNode):
    expr_type: Literal["str_starts_with"] = "str_starts_with"
    target: IRExpr
    prefix: IRExpr


class StrContainsExpr(IRNode):
    expr_type: Literal["str_contains"] = "str_contains"
    target: IRExpr
    substring: IRExpr


class StringReplaceExpr(IRNode):
    expr_type: Literal["string_replace"] = "string_replace"
    target: IRExpr
    old: IRExpr
    new: IRExpr


class StringUpperExpr(IRNode):
    expr_type: Literal["string_upper"] = "string_upper"
    target: IRExpr


class StringLowerExpr(IRNode):
    expr_type: Literal["string_lower"] = "string_lower"
    target: IRExpr


class StringTrimExpr(IRNode):
    expr_type: Literal["string_trim"] = "string_trim"
    target: IRExpr


class StringSplitExpr(IRNode):
    expr_type: Literal["string_split"] = "string_split"
    target: IRExpr
    separator: IRExpr


class StringJoinExpr(IRNode):
    expr_type: Literal["string_join"] = "string_join"
    items: IRExpr
    separator: IRExpr


class StringIndexOfExpr(IRNode):
    expr_type: Literal["string_index_of"] = "string_index_of"
    target: IRExpr
    substring: IRExpr


class StringCharAtExpr(IRNode):
    expr_type: Literal["string_char_at"] = "string_char_at"
    target: IRExpr
    index: IRExpr


class FileExistsExpr(IRNode):
    expr_type: Literal["file_exists"] = "file_exists"
    filepath: IRExpr


class ReadFileStringExpr(IRNode):
    expr_type: Literal["read_file_string"] = "read_file_string"
    filepath: IRExpr
    default_val: IRExpr | None = None


class ReadFileLinesExpr(IRNode):
    expr_type: Literal["read_file_lines"] = "read_file_lines"
    filepath: IRExpr
    default_val: IRExpr | None = None


class ListFilesExpr(IRNode):
    expr_type: Literal["list_files"] = "list_files"
    path: IRExpr


class ArgCountExpr(IRNode):
    expr_type: Literal["arg_count"] = "arg_count"


class ArgAtExpr(IRNode):
    expr_type: Literal["arg_at"] = "arg_at"
    index: IRExpr


class ReadJsonListExpr(IRNode):
    expr_type: Literal["read_json_list"] = "read_json_list"
    filepath: IRExpr
    element_type: Literal["Int", "Float", "String", "Bool"] = "Float"
    explicit_type: bool = False
    default_val: IRExpr | None = None


class ReadJsonRecordExpr(IRNode):
    expr_type: Literal["read_json_record"] = "read_json_record"
    record_name: Identifier
    filepath: IRExpr
    default_val: IRExpr | None = None


class ReadJsonRecordsExpr(IRNode):
    expr_type: Literal["read_json_records"] = "read_json_records"
    record_name: Identifier
    filepath: IRExpr
    default_val: IRExpr | None = None


class StringLengthExpr(IRNode):
    expr_type: Literal["string_length"] = "string_length"
    target: IRExpr


class StringSliceExpr(IRNode):
    expr_type: Literal["string_slice"] = "string_slice"
    target: IRExpr
    start: IRExpr
    end: IRExpr


class ParseIntExpr(IRNode):
    expr_type: Literal["parse_int"] = "parse_int"
    target: IRExpr


class ParseIntOrDefaultExpr(IRNode):
    expr_type: Literal["parse_int_or_default"] = "parse_int_or_default"
    target: IRExpr
    default_val: IRExpr


class IsDigitExpr(IRNode):
    expr_type: Literal["is_digit"] = "is_digit"
    target: IRExpr


class IsLetterExpr(IRNode):
    expr_type: Literal["is_letter"] = "is_letter"
    target: IRExpr


class IsUpperExpr(IRNode):
    expr_type: Literal["is_upper"] = "is_upper"
    target: IRExpr


class IsLowerExpr(IRNode):
    expr_type: Literal["is_lower"] = "is_lower"
    target: IRExpr


class FormatIntExpr(IRNode):
    expr_type: Literal["format_int"] = "format_int"
    target: IRExpr


class FormatFloatExpr(IRNode):
    expr_type: Literal["format_float"] = "format_float"
    target: IRExpr
    decimals: IRExpr


class FloatOfExpr(IRNode):
    expr_type: Literal["float_of"] = "float_of"
    target: IRExpr


class IntOfExpr(IRNode):
    expr_type: Literal["int_of"] = "int_of"
    target: IRExpr


MathConstName = Literal["pi"]

MathFuncName = Literal[
    "abs",
    "min",
    "max",
    "clamp",
    "floor",
    "ceil",
    "round",
    "sqrt",
    "pow",
    "exp",
    "log",
    "tanh",
    "sin",
    "cos",
    "atan2",
    "hypot",
]

MATH_FUNC_NAMES: frozenset[str] = frozenset(get_args(MathFuncName))


class MathConstExpr(IRNode):
    expr_type: Literal["math_const"] = "math_const"
    name: MathConstName = "pi"


class MathFuncExpr(IRNode):
    expr_type: Literal["math_func"] = "math_func"
    func: MathFuncName
    args: list[IRExpr]


class NumberOfExpr(IRNode):
    expr_type: Literal["number_of"] = "number_of"
    target: IRExpr


class CharacterOfExpr(IRNode):
    expr_type: Literal["character_of"] = "character_of"
    target: IRExpr


class Sha256Expr(IRNode):
    expr_type: Literal["sha256"] = "sha256"
    target: IRExpr


class RecordFieldInit(IRNode):
    name: Identifier
    value: IRExpr


class RecordLiteralExpr(IRNode):
    expr_type: Literal["record_literal"] = "record_literal"
    record_name: Identifier
    fields: list[RecordFieldInit] = Field(default_factory=list)


class RecordFieldExpr(IRNode):
    expr_type: Literal["record_field"] = "record_field"
    target: IRExpr
    field_name: Identifier


class MapEntry(IRNode):
    key: IRExpr
    value: IRExpr


class MapLiteralExpr(IRNode):
    expr_type: Literal["map_literal"] = "map_literal"
    key_type: MemeType
    value_type: MemeType
    entries: list[MapEntry] = Field(default_factory=list)


class MapGetExpr(IRNode):
    expr_type: Literal["map_get"] = "map_get"
    target: IRExpr
    key: IRExpr
    default_val: IRExpr | None = None


class MapHasKeyExpr(IRNode):
    expr_type: Literal["map_has_key"] = "map_has_key"
    target: IRExpr
    key: IRExpr


class OptionalNoneExpr(IRNode):
    expr_type: Literal["optional_none"] = "optional_none"


class OptionalWrapExpr(IRNode):
    expr_type: Literal["optional_wrap"] = "optional_wrap"
    value: IRExpr


class OptionalIsNothingExpr(IRNode):
    expr_type: Literal["optional_is_nothing"] = "optional_is_nothing"
    target: IRExpr
    negated: bool = False


class OptionalUnwrapExpr(IRNode):
    expr_type: Literal["optional_unwrap"] = "optional_unwrap"
    target: IRExpr


class OptionalUnwrapOrDefaultExpr(IRNode):
    expr_type: Literal["optional_unwrap_or_default"] = "optional_unwrap_or_default"
    target: IRExpr
    default_val: IRExpr


class CurrentEpochExpr(IRNode):
    expr_type: Literal["current_epoch"] = "current_epoch"


class EnvVarExpr(IRNode):
    expr_type: Literal["env_var"] = "env_var"
    var_name: IRExpr
    default_val: IRExpr | None = None


class EmptySetExpr(IRNode):
    expr_type: Literal["empty_set"] = "empty_set"
    element_type: MemeType


class SetContainsExpr(IRNode):
    expr_type: Literal["set_contains"] = "set_contains"
    target: IRExpr
    value: IRExpr


class SetLengthExpr(IRNode):
    expr_type: Literal["set_length"] = "set_length"
    target: IRExpr


class RunCommandExpr(IRNode):
    expr_type: Literal["run_command"] = "run_command"
    argv: IRExpr


class RunInteractiveExpr(IRNode):
    expr_type: Literal["run_interactive"] = "run_interactive"
    argv: IRExpr


class CurrentDirExpr(IRNode):
    expr_type: Literal["current_dir"] = "current_dir"


class TryChangeDirExpr(IRNode):
    expr_type: Literal["try_change_dir"] = "try_change_dir"
    path: IRExpr


class ReadLineOptExpr(IRNode):
    expr_type: Literal["read_line_opt"] = "read_line_opt"
    prompt: str = ""
    default_val: IRExpr | None = None


class IsTerminalExpr(IRNode):
    expr_type: Literal["is_terminal"] = "is_terminal"


class TerminalSizeExpr(IRNode):
    expr_type: Literal["terminal_size"] = "terminal_size"


class ReadKeyExpr(IRNode):
    expr_type: Literal["read_key"] = "read_key"
    timeout_ms: IRExpr | None = None


class RandomFloatExpr(IRNode):
    expr_type: Literal["random_float"] = "random_float"
    min_val: IRExpr | None = None
    max_val: IRExpr | None = None


class SecureRandomHexExpr(IRNode):
    expr_type: Literal["secure_random_hex"] = "secure_random_hex"
    num_bytes: IRExpr


class SecureRandomIntExpr(IRNode):
    expr_type: Literal["secure_random_int"] = "secure_random_int"
    min_val: IRExpr
    max_val: IRExpr


class RandomUuidExpr(IRNode):
    expr_type: Literal["random_uuid"] = "random_uuid"


class EmptyBytesExpr(IRNode):
    expr_type: Literal["empty_bytes"] = "empty_bytes"


class BytesOfSizeExpr(IRNode):
    expr_type: Literal["bytes_of_size"] = "bytes_of_size"
    size: IRExpr


class BytesFromStringExpr(IRNode):
    expr_type: Literal["bytes_from_string"] = "bytes_from_string"
    target: IRExpr


class BytesFromListExpr(IRNode):
    expr_type: Literal["bytes_from_list"] = "bytes_from_list"
    target: IRExpr


class StringFromBytesExpr(IRNode):
    expr_type: Literal["string_from_bytes"] = "string_from_bytes"
    target: IRExpr


class BytesToHexExpr(IRNode):
    expr_type: Literal["bytes_to_hex"] = "bytes_to_hex"
    target: IRExpr


class BytesLengthExpr(IRNode):
    expr_type: Literal["bytes_length"] = "bytes_length"
    target: IRExpr


class BytesSliceExpr(IRNode):
    expr_type: Literal["bytes_slice"] = "bytes_slice"
    target: IRExpr
    start: IRExpr
    end: IRExpr


class Sha256FileExpr(IRNode):
    expr_type: Literal["sha256_file"] = "sha256_file"
    filepath: IRExpr


class ReadFileBytesExpr(IRNode):
    expr_type: Literal["read_file_bytes"] = "read_file_bytes"
    filepath: IRExpr


class ReadFileBytesChunkExpr(IRNode):
    expr_type: Literal["read_file_bytes_chunk"] = "read_file_bytes_chunk"
    count: IRExpr
    filepath: IRExpr
    offset: IRExpr


class Base64EncodeExpr(IRNode):
    expr_type: Literal["base64_encode"] = "base64_encode"
    target: IRExpr


class Base64DecodeExpr(IRNode):
    expr_type: Literal["base64_decode"] = "base64_decode"
    target: IRExpr


class EmptyFloatBufferExpr(IRNode):
    expr_type: Literal["empty_float_buffer"] = "empty_float_buffer"


class FloatBufferOfSizeExpr(IRNode):
    expr_type: Literal["float_buffer_of_size"] = "float_buffer_of_size"
    size: IRExpr


class FloatBufferFromListExpr(IRNode):
    expr_type: Literal["float_buffer_from_list"] = "float_buffer_from_list"
    target: IRExpr


class ListFromFloatBufferExpr(IRNode):
    expr_type: Literal["list_from_float_buffer"] = "list_from_float_buffer"
    target: IRExpr


class BytesFromFloatBufferExpr(IRNode):
    expr_type: Literal["bytes_from_float_buffer"] = "bytes_from_float_buffer"
    target: IRExpr


class FloatBufferFromBytesExpr(IRNode):
    expr_type: Literal["float_buffer_from_bytes"] = "float_buffer_from_bytes"
    target: IRExpr


class FloatBufferLengthExpr(IRNode):
    expr_type: Literal["float_buffer_length"] = "float_buffer_length"
    target: IRExpr


class FloatBufferSliceExpr(IRNode):
    expr_type: Literal["float_buffer_slice"] = "float_buffer_slice"
    target: IRExpr
    start: IRExpr
    end: IRExpr


class FloatBufferDotExpr(IRNode):
    expr_type: Literal["float_buffer_dot"] = "float_buffer_dot"
    left: IRExpr
    right: IRExpr


class FloatBufferSumExpr(IRNode):
    expr_type: Literal["float_buffer_sum"] = "float_buffer_sum"
    target: IRExpr


class FileStatExpr(IRNode):
    expr_type: Literal["file_stat"] = "file_stat"
    filepath: IRExpr


class RealpathExpr(IRNode):
    expr_type: Literal["realpath"] = "realpath"
    filepath: IRExpr


class PathWithinExpr(IRNode):
    expr_type: Literal["path_within"] = "path_within"
    filepath: IRExpr
    root: IRExpr


class MonotonicMsExpr(IRNode):
    expr_type: Literal["monotonic_ms"] = "monotonic_ms"


type IRExpr = Annotated[
    LiteralExpr
    | ListLiteralExpr
    | VarRefExpr
    | RandomIntExpr
    | RandomListExpr
    | BinaryOpExpr
    | UnaryOpExpr
    | ListLengthExpr
    | ListIndexExpr
    | CallExpr
    | ReadInputExpr
    | StrEndsWithExpr
    | StrStartsWithExpr
    | StrContainsExpr
    | StringReplaceExpr
    | StringUpperExpr
    | StringLowerExpr
    | StringTrimExpr
    | StringSplitExpr
    | StringJoinExpr
    | StringIndexOfExpr
    | StringCharAtExpr
    | FileExistsExpr
    | ReadFileStringExpr
    | ReadFileLinesExpr
    | ListFilesExpr
    | ArgCountExpr
    | ArgAtExpr
    | ReadJsonListExpr
    | ReadJsonRecordExpr
    | ReadJsonRecordsExpr
    | StringLengthExpr
    | StringSliceExpr
    | ParseIntExpr
    | ParseIntOrDefaultExpr
    | FormatIntExpr
    | FormatFloatExpr
    | FloatOfExpr
    | IntOfExpr
    | MathConstExpr
    | MathFuncExpr
    | NumberOfExpr
    | CharacterOfExpr
    | Sha256Expr
    | IsDigitExpr
    | IsLetterExpr
    | IsUpperExpr
    | IsLowerExpr
    | CurrentEpochExpr
    | EnvVarExpr
    | RecordLiteralExpr
    | RecordFieldExpr
    | MapLiteralExpr
    | MapGetExpr
    | MapHasKeyExpr
    | OptionalNoneExpr
    | OptionalWrapExpr
    | OptionalIsNothingExpr
    | OptionalUnwrapExpr
    | OptionalUnwrapOrDefaultExpr
    | EmptySetExpr
    | SetLiteralExpr
    | SetContainsExpr
    | SetLengthExpr
    | RunCommandExpr
    | RunInteractiveExpr
    | CurrentDirExpr
    | TryChangeDirExpr
    | ReadLineOptExpr
    | IsTerminalExpr
    | TerminalSizeExpr
    | ReadKeyExpr
    | RandomFloatExpr
    | SecureRandomHexExpr
    | SecureRandomIntExpr
    | RandomUuidExpr
    | EmptyBytesExpr
    | BytesOfSizeExpr
    | BytesFromStringExpr
    | BytesFromListExpr
    | StringFromBytesExpr
    | BytesToHexExpr
    | BytesLengthExpr
    | BytesSliceExpr
    | Sha256FileExpr
    | ReadFileBytesExpr
    | ReadFileBytesChunkExpr
    | Base64EncodeExpr
    | Base64DecodeExpr
    | EmptyFloatBufferExpr
    | FloatBufferOfSizeExpr
    | FloatBufferFromListExpr
    | ListFromFloatBufferExpr
    | BytesFromFloatBufferExpr
    | FloatBufferFromBytesExpr
    | FloatBufferLengthExpr
    | FloatBufferSliceExpr
    | FloatBufferDotExpr
    | FloatBufferSumExpr
    | FileStatExpr
    | RealpathExpr
    | PathWithinExpr
    | MonotonicMsExpr,
    Field(discriminator="expr_type"),
]


# --- Statements ---


class FuncParam(IRNode):
    name: Identifier
    param_type: MemeType


class VarDeclStmt(IRNode):
    op: Literal["var_decl"] = "var_decl"
    name: Identifier
    var_type: MemeType
    value: IRExpr
    source_line: int | None = None


class AssignStmt(IRNode):
    op: Literal["assign"] = "assign"
    name: Identifier
    value: IRExpr
    source_line: int | None = None


class CompoundAssignStmt(IRNode):
    op: Literal["compound_assign"] = "compound_assign"
    target: Identifier
    operator: CompoundOperator
    value: IRExpr
    source_line: int | None = None


class SortCollectionStmt(IRNode):
    op: Literal["sort_collection"] = "sort_collection"
    target: Identifier
    direction: SortDirection = "ascending"
    source_line: int | None = None


class ClampCollectionStmt(IRNode):
    op: Literal["clamp_collection"] = "clamp_collection"
    target: Identifier
    min_val: IRExpr
    max_val: IRExpr
    source_line: int | None = None


class FilterCollectionStmt(IRNode):
    op: Literal["filter_collection"] = "filter_collection"
    target: Identifier
    item_var: Identifier
    predicate: IRExpr
    source_line: int | None = None


class ListAppendStmt(IRNode):
    op: Literal["list_append"] = "list_append"
    target: Identifier
    value: IRExpr
    source_line: int | None = None


class ListInsertStmt(IRNode):
    op: Literal["list_insert"] = "list_insert"
    target: Identifier
    index: IRExpr
    value: IRExpr
    source_line: int | None = None


class ListSetIndexStmt(IRNode):
    op: Literal["list_set_index"] = "list_set_index"
    target: Identifier
    index: IRExpr
    nested_index: IRExpr | None = None
    value: IRExpr
    source_line: int | None = None


class ListRemoveStmt(IRNode):
    op: Literal["list_remove"] = "list_remove"
    target: Identifier
    index: IRExpr | None = None
    source_line: int | None = None


class FailStmt(IRNode):
    op: Literal["fail_stmt"] = "fail_stmt"
    message: IRExpr
    source_line: int | None = None


class ExitStmt(IRNode):
    op: Literal["exit_stmt"] = "exit_stmt"
    code: IRExpr
    source_line: int | None = None


class AssertStmt(IRNode):
    op: Literal["assert_stmt"] = "assert_stmt"
    condition: IRExpr
    source_line: int | None = None
    source_text: str | None = None


class TestBlockStmt(IRNode):
    __test__ = False
    op: Literal["test_block_stmt"] = "test_block_stmt"
    name: str
    body: list[IRStatement] = Field(default_factory=list)
    source_line: int | None = None

    @model_validator(mode="after")
    def _validate_name(self) -> TestBlockStmt:
        import re

        if not re.fullmatch(r"[a-z_][a-z0-9_]*", self.name):
            raise ValueError(
                f"Invalid test block name {self.name!r}; must match [a-z_][a-z0-9_]*"
            )
        return self


class PrintStmt(IRNode):
    op: Literal["print_stmt"] = "print_stmt"
    expressions: list[IRExpr]
    source_line: int | None = None


class PrintErrorStmt(IRNode):
    op: Literal["print_error_stmt"] = "print_error_stmt"
    expressions: list[IRExpr]
    source_line: int | None = None


class IfStmt(IRNode):
    op: Literal["if_stmt"] = "if_stmt"
    condition: IRExpr
    then_body: list[IRStatement]
    else_body: list[IRStatement] = Field(default_factory=list)
    source_line: int | None = None


class SwitchCase(IRNode):
    value: IRExpr
    body: list[IRStatement]


class SwitchStmt(IRNode):
    op: Literal["switch_stmt"] = "switch_stmt"
    target: IRExpr
    cases: list[SwitchCase] = Field(default_factory=list)
    default_body: list[IRStatement] = Field(default_factory=list)
    source_line: int | None = None


class ForEachStmt(IRNode):
    op: Literal["for_each"] = "for_each"
    item_var: Identifier
    index_var: Identifier | None = None
    collection: str = ""
    collection_expr: IRExpr | None = None
    body: list[IRStatement]
    source_line: int | None = None

    @model_validator(mode="after")
    def _validate_collection(self) -> ForEachStmt:
        if self.collection_expr is None and not re.fullmatch(_IDENT_PATTERN, self.collection):
            raise ValueError(
                f"`for_each` collection must be a valid identifier when `collection_expr` is omitted, got {self.collection!r}"
            )
        return self


class ForRangeStmt(IRNode):
    op: Literal["for_range"] = "for_range"
    loop_var: Identifier
    start: IRExpr
    end: IRExpr
    body: list[IRStatement]
    source_line: int | None = None


class WhileStmt(IRNode):
    op: Literal["while_loop"] = "while_loop"
    condition: IRExpr
    body: list[IRStatement]
    source_line: int | None = None


class BreakStmt(IRNode):
    op: Literal["loop_break"] = "loop_break"
    source_line: int | None = None


class ContinueStmt(IRNode):
    op: Literal["loop_continue"] = "loop_continue"
    source_line: int | None = None


class FuncDefStmt(IRNode):
    op: Literal["func_def"] = "func_def"
    name: Identifier
    params: list[FuncParam] = Field(default_factory=list)
    return_type: MemeType = "Void"
    body: list[IRStatement]
    source_line: int | None = None


class ReturnStmt(IRNode):
    op: Literal["return_stmt"] = "return_stmt"
    value: IRExpr | None = None
    source_line: int | None = None


class RecordFieldDef(IRNode):
    name: Identifier
    field_type: MemeType


class RecordDefStmt(IRNode):
    op: Literal["record_def"] = "record_def"
    name: Identifier
    fields: list[RecordFieldDef] = Field(default_factory=list)
    source_line: int | None = None


def builtin_record_stmt(name: str) -> RecordDefStmt:
    """Construct a canonical RecordDefStmt for a built-in record in BUILTIN_RECORDS."""
    return RecordDefStmt(
        name=name,
        fields=[RecordFieldDef(name=fn, field_type=ft) for fn, ft in BUILTIN_RECORDS[name]],
    )


class RecordSetFieldStmt(IRNode):
    op: Literal["record_set_field"] = "record_set_field"
    target: Identifier
    field_name: Identifier
    value: IRExpr
    source_line: int | None = None


class MapSetStmt(IRNode):
    op: Literal["map_set"] = "map_set"
    target: Identifier
    key: IRExpr
    value: IRExpr
    source_line: int | None = None


class SetAddStmt(IRNode):
    op: Literal["set_add"] = "set_add"
    target: Identifier
    value: IRExpr
    source_line: int | None = None


class SetRemoveStmt(IRNode):
    op: Literal["set_remove"] = "set_remove"
    target: Identifier
    value: IRExpr
    source_line: int | None = None


class WriteFileStmt(IRNode):
    op: Literal["write_file"] = "write_file"
    filepath: IRExpr
    content: IRExpr
    source_line: int | None = None


class WriteJsonStmt(IRNode):
    op: Literal["write_json"] = "write_json"
    target: IRExpr
    filepath: IRExpr
    source_line: int | None = None


class AppendFileStmt(IRNode):
    op: Literal["append_file"] = "append_file"
    filepath: IRExpr
    content: IRExpr
    source_line: int | None = None


class CopyFileStmt(IRNode):
    op: Literal["copy_file"] = "copy_file"
    src: IRExpr
    dst: IRExpr
    source_line: int | None = None


class MoveFileStmt(IRNode):
    op: Literal["move_file"] = "move_file"
    src: IRExpr
    dst: IRExpr
    source_line: int | None = None


class RenameFileStmt(IRNode):
    op: Literal["rename_file"] = "rename_file"
    path: IRExpr
    new_name: IRExpr
    source_line: int | None = None


class DeleteFileStmt(IRNode):
    op: Literal["delete_file"] = "delete_file"
    path: IRExpr
    source_line: int | None = None


class CreateDirectoryStmt(IRNode):
    op: Literal["create_directory"] = "create_directory"
    path: IRExpr
    source_line: int | None = None


class ImportStmt(IRNode):
    op: Literal["import_stmt"] = "import_stmt"
    module: str
    source_line: int | None = None

    @model_validator(mode="after")
    def _validate_module(self) -> ImportStmt:
        import re
        if not re.fullmatch(r"(?:\.\./)*(?:[A-Za-z0-9_][A-Za-z0-9_-]*/)*[A-Za-z_]\w*", self.module):
            raise ValueError(f"Module name must be a bare identifier or parent-relative path like '../foo', got {self.module!r}")
        return self


class CallStmt(IRNode):
    op: Literal["call_stmt"] = "call_stmt"
    func_name: Identifier
    args: list[IRExpr] = Field(default_factory=list)
    source_line: int | None = None


class ChangeDirStmt(IRNode):
    op: Literal["change_dir"] = "change_dir"
    path: IRExpr
    source_line: int | None = None


class SetEnvVarStmt(IRNode):
    op: Literal["set_env_var"] = "set_env_var"
    var_name: IRExpr
    value: IRExpr
    source_line: int | None = None


class EnterRawModeStmt(IRNode):
    op: Literal["enter_raw_mode"] = "enter_raw_mode"
    source_line: int | None = None


class ExitRawModeStmt(IRNode):
    op: Literal["exit_raw_mode"] = "exit_raw_mode"
    source_line: int | None = None


class PrintRawStmt(IRNode):
    op: Literal["print_raw"] = "print_raw"
    expressions: list[IRExpr]
    source_line: int | None = None


class SleepMsStmt(IRNode):
    op: Literal["sleep_ms"] = "sleep_ms"
    duration_ms: IRExpr
    source_line: int | None = None


class SeedRandomStmt(IRNode):
    op: Literal["seed_random"] = "seed_random"
    seed: IRExpr
    source_line: int | None = None


class WriteFileBytesStmt(IRNode):
    op: Literal["write_file_bytes"] = "write_file_bytes"
    data: IRExpr
    filepath: IRExpr
    source_line: int | None = None


class FillFloatBufferStmt(IRNode):
    op: Literal["fill_float_buffer"] = "fill_float_buffer"
    target: str
    value: IRExpr
    source_line: int | None = None


type IRStatement = Annotated[
    VarDeclStmt
    | AssignStmt
    | CompoundAssignStmt
    | SortCollectionStmt
    | ClampCollectionStmt
    | FilterCollectionStmt
    | ListAppendStmt
    | ListInsertStmt
    | ListSetIndexStmt
    | ListRemoveStmt
    | FailStmt
    | ExitStmt
    | AssertStmt
    | TestBlockStmt
    | PrintStmt
    | PrintErrorStmt
    | IfStmt
    | SwitchStmt
    | ForEachStmt
    | ForRangeStmt
    | WhileStmt
    | BreakStmt
    | ContinueStmt
    | FuncDefStmt
    | ReturnStmt
    | RecordDefStmt
    | RecordSetFieldStmt
    | MapSetStmt
    | SetAddStmt
    | SetRemoveStmt
    | WriteFileStmt
    | WriteJsonStmt
    | AppendFileStmt
    | CopyFileStmt
    | MoveFileStmt
    | RenameFileStmt
    | DeleteFileStmt
    | CreateDirectoryStmt
    | ImportStmt
    | CallStmt
    | ChangeDirStmt
    | SetEnvVarStmt
    | EnterRawModeStmt
    | ExitRawModeStmt
    | PrintRawStmt
    | SleepMsStmt
    | SeedRandomStmt
    | WriteFileBytesStmt
    | FillFloatBufferStmt,
    Field(discriminator="op"),
]


# --- Ambiguity & Top-Level Synthesis Containers ---


class AmbiguityCandidate(IRNode):
    option: int
    description: str
    canonical_meme: str
    replacement_ir: list[IRStatement]
    replaces_whole_program: bool = False


class AmbiguityDiagnostic(IRNode):
    op: Literal["ambiguity"] = "ambiguity"
    statement_id: int
    source_line: int = 1
    source_text: str
    reason: str
    candidates: list[AmbiguityCandidate]


SynthesisItem = Annotated[
    IRStatement | AmbiguityDiagnostic,
    Field(discriminator="op"),
]


class SynthesisResult(IRNode):
    items: list[SynthesisItem] = Field(default_factory=list)


class ProgramIR(IRNode):
    statements: list[IRStatement] = Field(default_factory=list)
    imported_definitions: list[IRStatement] = Field(default_factory=list)
    module_files: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _accept_items(cls, data: object) -> object:
        if isinstance(data, dict):
            if "items" in data and "statements" not in data:
                data = dict(data)
                data["statements"] = data.pop("items")
        return data

    @property
    def items(self) -> list[IRStatement]:
        return self.statements


# Rebuild recursive models
ListLiteralExpr.model_rebuild()
RandomIntExpr.model_rebuild()
RandomListExpr.model_rebuild()
BinaryOpExpr.model_rebuild()
UnaryOpExpr.model_rebuild()
ListLengthExpr.model_rebuild()
ListIndexExpr.model_rebuild()
CallExpr.model_rebuild()
StrEndsWithExpr.model_rebuild()
StrStartsWithExpr.model_rebuild()
StrContainsExpr.model_rebuild()
StringReplaceExpr.model_rebuild()
StringUpperExpr.model_rebuild()
StringLowerExpr.model_rebuild()
StringTrimExpr.model_rebuild()
StringSplitExpr.model_rebuild()
StringJoinExpr.model_rebuild()
StringIndexOfExpr.model_rebuild()
StringCharAtExpr.model_rebuild()
FileExistsExpr.model_rebuild()
ReadFileStringExpr.model_rebuild()
ReadFileLinesExpr.model_rebuild()
ListFilesExpr.model_rebuild()
ArgCountExpr.model_rebuild()
ArgAtExpr.model_rebuild()
ReadJsonListExpr.model_rebuild()
ReadJsonRecordExpr.model_rebuild()
ReadJsonRecordsExpr.model_rebuild()
StringLengthExpr.model_rebuild()
StringSliceExpr.model_rebuild()
ParseIntExpr.model_rebuild()
ParseIntOrDefaultExpr.model_rebuild()
FormatIntExpr.model_rebuild()
FormatFloatExpr.model_rebuild()
IsDigitExpr.model_rebuild()
IsLetterExpr.model_rebuild()
IsUpperExpr.model_rebuild()
IsLowerExpr.model_rebuild()
CurrentEpochExpr.model_rebuild()
EnvVarExpr.model_rebuild()
RecordLiteralExpr.model_rebuild()
RecordFieldExpr.model_rebuild()
MapLiteralExpr.model_rebuild()
MapGetExpr.model_rebuild()
MapHasKeyExpr.model_rebuild()
OptionalNoneExpr.model_rebuild()
OptionalWrapExpr.model_rebuild()
OptionalIsNothingExpr.model_rebuild()
OptionalUnwrapExpr.model_rebuild()
OptionalUnwrapOrDefaultExpr.model_rebuild()
EmptySetExpr.model_rebuild()
SetLiteralExpr.model_rebuild()
SetContainsExpr.model_rebuild()
SetLengthExpr.model_rebuild()
RunCommandExpr.model_rebuild()
RunInteractiveExpr.model_rebuild()
CurrentDirExpr.model_rebuild()
TryChangeDirExpr.model_rebuild()
ReadLineOptExpr.model_rebuild()
IsTerminalExpr.model_rebuild()
TerminalSizeExpr.model_rebuild()
FloatOfExpr.model_rebuild()
IntOfExpr.model_rebuild()
MathConstExpr.model_rebuild()
MathFuncExpr.model_rebuild()
ReadKeyExpr.model_rebuild()
RandomFloatExpr.model_rebuild()
SecureRandomHexExpr.model_rebuild()
SecureRandomIntExpr.model_rebuild()
RandomUuidExpr.model_rebuild()
VarDeclStmt.model_rebuild()
AssignStmt.model_rebuild()
CompoundAssignStmt.model_rebuild()
ClampCollectionStmt.model_rebuild()
FilterCollectionStmt.model_rebuild()
ListAppendStmt.model_rebuild()
ListInsertStmt.model_rebuild()
ListSetIndexStmt.model_rebuild()
ListRemoveStmt.model_rebuild()
FailStmt.model_rebuild()
ExitStmt.model_rebuild()
AssertStmt.model_rebuild()
TestBlockStmt.model_rebuild()
PrintStmt.model_rebuild()
PrintErrorStmt.model_rebuild()
IfStmt.model_rebuild()
SwitchCase.model_rebuild()
SwitchStmt.model_rebuild()
ForEachStmt.model_rebuild()
ForRangeStmt.model_rebuild()
WhileStmt.model_rebuild()
BreakStmt.model_rebuild()
ContinueStmt.model_rebuild()
FuncDefStmt.model_rebuild()
ReturnStmt.model_rebuild()
RecordDefStmt.model_rebuild()
RecordSetFieldStmt.model_rebuild()
MapSetStmt.model_rebuild()
SetAddStmt.model_rebuild()
SetRemoveStmt.model_rebuild()
WriteFileStmt.model_rebuild()
WriteJsonStmt.model_rebuild()
AppendFileStmt.model_rebuild()
CopyFileStmt.model_rebuild()
MoveFileStmt.model_rebuild()
RenameFileStmt.model_rebuild()
DeleteFileStmt.model_rebuild()
CreateDirectoryStmt.model_rebuild()
ImportStmt.model_rebuild()
CallStmt.model_rebuild()
ChangeDirStmt.model_rebuild()
SetEnvVarStmt.model_rebuild()
EnterRawModeStmt.model_rebuild()
ExitRawModeStmt.model_rebuild()
PrintRawStmt.model_rebuild()
SleepMsStmt.model_rebuild()
SeedRandomStmt.model_rebuild()
EmptyBytesExpr.model_rebuild()
BytesOfSizeExpr.model_rebuild()
BytesFromStringExpr.model_rebuild()
BytesFromListExpr.model_rebuild()
StringFromBytesExpr.model_rebuild()
BytesToHexExpr.model_rebuild()
BytesLengthExpr.model_rebuild()
BytesSliceExpr.model_rebuild()
Sha256FileExpr.model_rebuild()
ReadFileBytesExpr.model_rebuild()
ReadFileBytesChunkExpr.model_rebuild()
Base64EncodeExpr.model_rebuild()
Base64DecodeExpr.model_rebuild()
WriteFileBytesStmt.model_rebuild()
EmptyFloatBufferExpr.model_rebuild()
FloatBufferOfSizeExpr.model_rebuild()
FloatBufferFromListExpr.model_rebuild()
ListFromFloatBufferExpr.model_rebuild()
BytesFromFloatBufferExpr.model_rebuild()
FloatBufferFromBytesExpr.model_rebuild()
FloatBufferLengthExpr.model_rebuild()
FloatBufferSliceExpr.model_rebuild()
FloatBufferDotExpr.model_rebuild()
FloatBufferSumExpr.model_rebuild()
FileStatExpr.model_rebuild()
RealpathExpr.model_rebuild()
PathWithinExpr.model_rebuild()
MonotonicMsExpr.model_rebuild()
FillFloatBufferStmt.model_rebuild()
AmbiguityCandidate.model_rebuild()
AmbiguityDiagnostic.model_rebuild()
SynthesisResult.model_rebuild()
ProgramIR.model_rebuild()
