"""Canonical Structured English decompiler for Memelang ProgramIR."""

from __future__ import annotations

import json
from memelang.ir.schema import (
    AppendFileStmt,
    ArgAtExpr,
    ArgCountExpr,
    AssertStmt,
    AssignStmt,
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
    EnvVarExpr,
    EnterRawModeStmt,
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
    MapGetExpr,
    MapHasKeyExpr,
    MapLiteralExpr,
    MathConstExpr,
    MathFuncExpr,
    MapSetStmt,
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
    RenameFileStmt,
    RecordDefStmt,
    RecordFieldExpr,
    RecordLiteralExpr,
    RecordSetFieldStmt,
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


def format_expr(expr: IRExpr, parent_prec: int = 0) -> str:
    if isinstance(expr, LiteralExpr):
        if expr.data_type == "Bool":
            return "true" if expr.value else "false"
        if expr.data_type == "String":
            return json.dumps(expr.value)
        return str(expr.value)

    if isinstance(expr, ListLiteralExpr):
        if not expr.elements:
            return f"empty List<{expr.element_type}>"
        inner = ", ".join(format_expr(e) for e in expr.elements)
        return f"[{inner}]"

    if isinstance(expr, VarRefExpr):
        return expr.name

    if isinstance(expr, RandomIntExpr):
        res = f"random integer between {format_expr(expr.min_val, 4)} and {format_expr(expr.max_val, 4)}"
        return f"({res})" if parent_prec > 3 else res

    if isinstance(expr, RandomListExpr):
        return (
            f"{format_expr(expr.count)} random integers between "
            f"{format_expr(expr.min_val)} and {format_expr(expr.max_val)}"
        )

    if isinstance(expr, UnaryOpExpr):
        if expr.op == "not":
            res = f"not {format_expr(expr.operand, 5)}"
        else:
            res = f"-{format_expr(expr.operand, 5)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, BinaryOpExpr):
        prec_map = {
            "or": 1,
            "and": 2,
            "==": 3,
            "!=": 3,
            "<": 3,
            "<=": 3,
            ">": 3,
            ">=": 3,
            "+": 4,
            "-": 4,
            "*": 5,
            "/": 5,
            "//": 5,
            "%": 5,
        }
        prec = prec_map[expr.op]
        left_s = format_expr(expr.left, prec)
        right_s = format_expr(expr.right, prec + 1)
        res = f"{left_s} {expr.op} {right_s}"
        return f"({res})" if prec < parent_prec else res

    if isinstance(expr, ListLengthExpr):
        return f"length of {format_expr(expr.target)}"

    if isinstance(expr, ListIndexExpr):
        return f"{format_expr(expr.target)}[{format_expr(expr.index)}]"

    if isinstance(expr, CallExpr):
        args_s = ", ".join(format_expr(a) for a in expr.args)
        return f"{expr.func_name}({args_s})"

    if isinstance(expr, ReadInputExpr):
        return f"read {expr.target_type} with prompt {json.dumps(expr.prompt)}"

    if isinstance(expr, StrEndsWithExpr):
        res = f"{format_expr(expr.target, 3)} ends with {format_expr(expr.suffix, 4)}"
        return f"({res})" if parent_prec > 3 else res

    if isinstance(expr, StrStartsWithExpr):
        res = f"{format_expr(expr.target, 3)} starts with {format_expr(expr.prefix, 4)}"
        return f"({res})" if parent_prec > 3 else res

    if isinstance(expr, StrContainsExpr):
        res = f"{format_expr(expr.target, 3)} contains {format_expr(expr.substring, 4)}"
        return f"({res})" if parent_prec > 3 else res

    if isinstance(expr, StringReplaceExpr):
        res = (
            f"replace {format_expr(expr.old, 6)} with {format_expr(expr.new, 6)} "
            f"in {format_expr(expr.target, 6)}"
        )
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, StringUpperExpr):
        res = f"upper {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, StringLowerExpr):
        res = f"lower {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, StringTrimExpr):
        res = f"trim {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, StringSplitExpr):
        res = f"split {format_expr(expr.target, 6)} by {format_expr(expr.separator, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, StringJoinExpr):
        res = f"join {format_expr(expr.items, 6)} with {format_expr(expr.separator, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, StringIndexOfExpr):
        res = f"index of {format_expr(expr.substring, 6)} in {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, StringCharAtExpr):
        res = f"char at {format_expr(expr.index, 6)} of {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, FileExistsExpr):
        res = f"file exists {format_expr(expr.filepath, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, FileStatExpr):
        res = f"file stat {format_expr(expr.filepath, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, RealpathExpr):
        res = f"realpath of {format_expr(expr.filepath, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, PathWithinExpr):
        res = f"{format_expr(expr.filepath, 3)} is within {format_expr(expr.root, 4)}"
        return f"({res})" if parent_prec > 3 else res

    if isinstance(expr, MonotonicMsExpr):
        return "monotonic ms"

    if isinstance(expr, ReadFileStringExpr):
        if expr.default_val is not None:
            dflt_str = "nothing" if isinstance(expr.default_val, OptionalNoneExpr) else format_expr(expr.default_val, 6)
            res = f"read string from file {format_expr(expr.filepath, 6)} or else {dflt_str}"
        else:
            res = f"read string from file {format_expr(expr.filepath, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, ReadFileLinesExpr):
        if expr.default_val is not None:
            dflt_str = "nothing" if isinstance(expr.default_val, OptionalNoneExpr) else format_expr(expr.default_val, 6)
            res = f"read lines from file {format_expr(expr.filepath, 6)} or else {dflt_str}"
        else:
            res = f"read lines from file {format_expr(expr.filepath, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, ListFilesExpr):
        res = f"list files in {format_expr(expr.path, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, ArgCountExpr):
        return "argument count"

    if isinstance(expr, ArgAtExpr):
        res = f"argument {format_expr(expr.index, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, ReadJsonListExpr):
        if expr.default_val is not None:
            dflt_str = "nothing" if isinstance(expr.default_val, OptionalNoneExpr) else format_expr(expr.default_val, 6)
            if expr.explicit_type or expr.element_type != "Float":
                res = f"read json file {format_expr(expr.filepath, 6)} as List<{expr.element_type}> or else {dflt_str}"
            else:
                res = f"read JSON number list from {format_expr(expr.filepath, 6)} or else {dflt_str}"
            return f"({res})" if parent_prec > 5 else res
        else:
            if expr.explicit_type or expr.element_type != "Float":
                res = f"read json file {format_expr(expr.filepath, 6)} as List<{expr.element_type}>"
                return f"({res})" if parent_prec > 5 else res
            return f"read JSON number list from {format_expr(expr.filepath)}"

    if isinstance(expr, ReadJsonRecordExpr):
        dflt_str = "nothing" if (expr.default_val is None or isinstance(expr.default_val, OptionalNoneExpr)) else format_expr(expr.default_val, 6)
        res = f"read json record {expr.record_name} from file {format_expr(expr.filepath, 6)} or else {dflt_str}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, ReadJsonRecordsExpr):
        dflt_str = "nothing" if (expr.default_val is None or isinstance(expr.default_val, OptionalNoneExpr)) else format_expr(expr.default_val, 6)
        res = f"read json records {expr.record_name} from file {format_expr(expr.filepath, 6)} or else {dflt_str}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, StringLengthExpr):
        return f"length of string {format_expr(expr.target)}"

    if isinstance(expr, StringSliceExpr):
        return f"slice {format_expr(expr.target)} from {format_expr(expr.start)} to {format_expr(expr.end)}"

    if isinstance(expr, ParseIntExpr):
        res = f"integer value of {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, ParseIntOrDefaultExpr):
        res = f"integer value of {format_expr(expr.target, 6)} or else {format_expr(expr.default_val, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, IsDigitExpr):
        res = f"is digit {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, IsLetterExpr):
        res = f"is letter {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, IsUpperExpr):
        res = f"is upper {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, IsLowerExpr):
        res = f"is lower {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, FormatIntExpr):
        res = f"text of {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, FormatFloatExpr):
        res = f"format {format_expr(expr.target, 6)} with {format_expr(expr.decimals, 6)} decimals"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, FloatOfExpr):
        res = f"float of {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, IntOfExpr):
        res = f"int of {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, MathConstExpr):
        return f"math {expr.name}"

    if isinstance(expr, MathFuncExpr):
        args_str = ", ".join(format_expr(a) for a in expr.args)
        return f"{expr.func}({args_str})"

    if isinstance(expr, NumberOfExpr):
        res = f"number of {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, CharacterOfExpr):
        res = f"character of {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, Sha256Expr):
        res = f"sha256 of {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, EmptyBytesExpr):
        return "empty Bytes"

    if isinstance(expr, BytesOfSizeExpr):
        res = f"bytes of size {format_expr(expr.size, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, BytesFromStringExpr):
        res = f"bytes from string {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, BytesFromListExpr):
        res = f"bytes from list {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, StringFromBytesExpr):
        res = f"string from bytes {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, BytesToHexExpr):
        res = f"hex of bytes {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, BytesLengthExpr):
        res = f"length of bytes {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, BytesSliceExpr):
        res = (
            f"slice bytes {format_expr(expr.target, 6)} "
            f"from {format_expr(expr.start, 4)} to {format_expr(expr.end, 4)}"
        )
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, Sha256FileExpr):
        res = f"sha256 of file {format_expr(expr.filepath, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, ReadFileBytesExpr):
        res = f"read bytes from file {format_expr(expr.filepath, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, ReadFileBytesChunkExpr):
        res = (
            f"read {format_expr(expr.count, 5)} bytes from file "
            f"{format_expr(expr.filepath, 6)} at {format_expr(expr.offset, 6)}"
        )
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, Base64EncodeExpr):
        res = f"base64 encode {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, Base64DecodeExpr):
        res = f"base64 decode {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, EmptyFloatBufferExpr):
        return "empty FloatBuffer"

    if isinstance(expr, FloatBufferOfSizeExpr):
        res = f"float buffer of size {format_expr(expr.size, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, FloatBufferFromListExpr):
        res = f"float buffer from list {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, ListFromFloatBufferExpr):
        res = f"list from float buffer {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, BytesFromFloatBufferExpr):
        res = f"bytes from float buffer {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, FloatBufferFromBytesExpr):
        res = f"float buffer from bytes {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, FloatBufferLengthExpr):
        res = f"length of float buffer {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, FloatBufferSliceExpr):
        res = (
            f"slice float buffer {format_expr(expr.target, 6)} "
            f"from {format_expr(expr.start, 4)} to {format_expr(expr.end, 4)}"
        )
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, FloatBufferDotExpr):
        res = f"dot product of {format_expr(expr.left, 4)} and {format_expr(expr.right, 4)}"
        return f"({res})" if parent_prec > 3 else res

    if isinstance(expr, FloatBufferSumExpr):
        res = f"sum of float buffer {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, CurrentEpochExpr):
        return "current epoch seconds"

    if isinstance(expr, EnvVarExpr):
        if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
            res = f"environment variable {format_expr(expr.var_name, 6)} or else {format_expr(expr.default_val, 6)}"
        else:
            res = f"environment variable {format_expr(expr.var_name, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, RecordLiteralExpr):
        fields_str = ", ".join(f"{f.name}={format_expr(f.value)}" for f in expr.fields)
        return f"{expr.record_name}({fields_str})"

    if isinstance(expr, RecordFieldExpr):
        return f"{format_expr(expr.target, 6)}.{expr.field_name}"

    if isinstance(expr, MapLiteralExpr):
        if not expr.entries:
            return f"empty Map<{expr.key_type}, {expr.value_type}>"
        entries_str = ", ".join(f"{format_expr(e.key)}: {format_expr(e.value)}" for e in expr.entries)
        return f"{{{entries_str}}}"

    if isinstance(expr, MapGetExpr):
        base = f"{format_expr(expr.target, 6)}[{format_expr(expr.key)}]"
        if expr.default_val is not None:
            res = f"{base} default {format_expr(expr.default_val, 6)}"
            return f"({res})" if parent_prec > 5 else res
        return base

    if isinstance(expr, MapHasKeyExpr):
        res = f"{format_expr(expr.target, 3)} has key {format_expr(expr.key, 4)}"
        return f"({res})" if parent_prec > 3 else res

    if isinstance(expr, OptionalNoneExpr):
        return "nothing"

    if isinstance(expr, OptionalWrapExpr):
        res = f"optional {format_expr(expr.value, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, OptionalIsNothingExpr):
        kw = "is not nothing" if expr.negated else "is nothing"
        res = f"{format_expr(expr.target, 3)} {kw}"
        return f"({res})" if parent_prec > 3 else res

    if isinstance(expr, OptionalUnwrapExpr):
        res = f"value of {format_expr(expr.target, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, OptionalUnwrapOrDefaultExpr):
        res = f"value of {format_expr(expr.target, 6)} or else {format_expr(expr.default_val, 4)}"
        return f"({res})" if parent_prec > 3 else res

    if isinstance(expr, EmptySetExpr):
        return f"empty set of {expr.element_type}"

    if isinstance(expr, SetLiteralExpr):
        if not expr.elements:
            return f"empty set of {expr.element_type}"
        elems = ", ".join(format_expr(e) for e in expr.elements)
        return f"{{{elems}}}"

    if isinstance(expr, SetContainsExpr):
        res = f"{format_expr(expr.target, 3)} contains {format_expr(expr.value, 4)}"
        return f"({res})" if parent_prec > 3 else res

    if isinstance(expr, SetLengthExpr):
        return f"length of set {format_expr(expr.target, 6)}"

    if isinstance(expr, RunCommandExpr):
        res = f"run command {format_expr(expr.argv, 4)}"
        return f"({res})" if parent_prec > 3 else res

    if isinstance(expr, RunInteractiveExpr):
        res = f"run interactive {format_expr(expr.argv, 4)}"
        return f"({res})" if parent_prec > 3 else res

    if isinstance(expr, CurrentDirExpr):
        return "current directory"

    if isinstance(expr, TryChangeDirExpr):
        res = f"try change directory {format_expr(expr.path, 4)}"
        return f"({res})" if parent_prec > 3 else res

    if isinstance(expr, ReadLineOptExpr):
        if expr.default_val is None or isinstance(expr.default_val, OptionalNoneExpr):
            res = "read line or else nothing"
        else:
            res = f"read line or else {format_expr(expr.default_val, 4)}"
        return f"({res})" if parent_prec > 3 else res

    if isinstance(expr, IsTerminalExpr):
        return "is terminal"

    if isinstance(expr, TerminalSizeExpr):
        return "terminal size"

    if isinstance(expr, ReadKeyExpr):
        if expr.timeout_ms is None:
            return "read key"
        return f"read key within {format_expr(expr.timeout_ms)} milliseconds"

    if isinstance(expr, RandomFloatExpr):
        if expr.min_val is not None and expr.max_val is not None:
            res = f"random float between {format_expr(expr.min_val, 4)} and {format_expr(expr.max_val, 4)}"
            return f"({res})" if parent_prec > 3 else res
        return "random float"

    if isinstance(expr, SecureRandomHexExpr):
        res = f"secure random hex {format_expr(expr.num_bytes, 6)}"
        return f"({res})" if parent_prec > 5 else res

    if isinstance(expr, SecureRandomIntExpr):
        res = f"secure random integer between {format_expr(expr.min_val, 4)} and {format_expr(expr.max_val, 4)}"
        return f"({res})" if parent_prec > 3 else res

    if isinstance(expr, RandomUuidExpr):
        return "random uuid"

    raise TypeError(f"Unsupported expression node: {type(expr)!r}")


def _format_stmt(stmt: IRStatement, indent: int = 0) -> list[str]:
    pad = "    " * indent

    if isinstance(stmt, VarDeclStmt):
        if stmt.var_type.startswith("List<"):
            return [f"{pad}define list {stmt.name} as {format_expr(stmt.value)}"]
        if stmt.var_type.startswith("Set<"):
            return [f"{pad}define {stmt.name} as {format_expr(stmt.value)}"]
        return [f"{pad}define {stmt.name}: {stmt.var_type} as {format_expr(stmt.value)}"]

    if isinstance(stmt, AssignStmt):
        return [f"{pad}set {stmt.name} to {format_expr(stmt.value)}"]

    if isinstance(stmt, CompoundAssignStmt):
        val_s = format_expr(stmt.value)
        if stmt.operator == "+":
            return [f"{pad}add {val_s} to {stmt.target}"]
        if stmt.operator == "-":
            return [f"{pad}subtract {val_s} from {stmt.target}"]
        if stmt.operator == "*":
            return [f"{pad}multiply {stmt.target} by {val_s}"]
        if stmt.operator == "/":
            return [f"{pad}divide {stmt.target} by {val_s}"]

    if isinstance(stmt, SortCollectionStmt):
        return [f"{pad}sort {stmt.target} {stmt.direction}"]

    if isinstance(stmt, ClampCollectionStmt):
        return [
            f"{pad}clamp {stmt.target} between {format_expr(stmt.min_val)} and {format_expr(stmt.max_val)}"
        ]

    if isinstance(stmt, FilterCollectionStmt):
        return [f"{pad}filter {stmt.target} where {format_expr(stmt.predicate)}"]

    if isinstance(stmt, ListAppendStmt):
        return [f"{pad}append {format_expr(stmt.value)} to {stmt.target}"]

    if isinstance(stmt, ListInsertStmt):
        return [
            f"{pad}insert {format_expr(stmt.value)} into {stmt.target} at {format_expr(stmt.index)}"
        ]

    if isinstance(stmt, ListSetIndexStmt):
        if stmt.nested_index is not None:
            return [
                f"{pad}set {stmt.target}[{format_expr(stmt.index)}][{format_expr(stmt.nested_index)}] to {format_expr(stmt.value)}"
            ]
        return [f"{pad}set {stmt.target}[{format_expr(stmt.index)}] to {format_expr(stmt.value)}"]

    if isinstance(stmt, ListRemoveStmt):
        if stmt.index is not None:
            return [f"{pad}remove item {format_expr(stmt.index)} from {stmt.target}"]
        return [f"{pad}remove last item from {stmt.target}"]

    if isinstance(stmt, FailStmt):
        return [f"{pad}fail with {format_expr(stmt.message)}"]

    if isinstance(stmt, ExitStmt):
        return [f"{pad}exit with code {format_expr(stmt.code)}"]

    if isinstance(stmt, AssertStmt):
        return [f"{pad}assert {format_expr(stmt.condition)}"]

    if isinstance(stmt, TestBlockStmt):
        lines = [f"{pad}test {stmt.name}:"]
        for child in stmt.body:
            lines.extend(_format_stmt(child, indent + 1))
        return lines

    if isinstance(stmt, PrintStmt):
        exprs = ", ".join(format_expr(e) for e in stmt.expressions)
        return [f"{pad}print {exprs}"]

    if isinstance(stmt, PrintErrorStmt):
        exprs = ", ".join(format_expr(e) for e in stmt.expressions)
        return [f"{pad}print error {exprs}"]

    if isinstance(stmt, IfStmt):
        lines = [f"{pad}if {format_expr(stmt.condition)}:"]
        for child in stmt.then_body:
            lines.extend(_format_stmt(child, indent + 1))
        if stmt.else_body:
            lines.append(f"{pad}else:")
            for child in stmt.else_body:
                lines.extend(_format_stmt(child, indent + 1))
        return lines

    if isinstance(stmt, SwitchStmt):
        lines = [f"{pad}match {format_expr(stmt.target)}:"]
        for case in stmt.cases:
            lines.append(f"{pad}    when {format_expr(case.value)}:")
            for ch in case.body:
                lines.extend(_format_stmt(ch, indent + 2))
        if stmt.default_body:
            lines.append(f"{pad}    otherwise:")
            for ch in stmt.default_body:
                lines.extend(_format_stmt(ch, indent + 2))
        return lines

    if isinstance(stmt, ForEachStmt):
        col_repr = (
            format_expr(stmt.collection_expr)
            if stmt.collection_expr is not None
            else stmt.collection
        )
        if stmt.index_var is not None:
            lines = [
                f"{pad}for each index {stmt.index_var} item {stmt.item_var} in {col_repr}:"
            ]
        else:
            lines = [f"{pad}for each {stmt.item_var} in {col_repr}:"]
        for child in stmt.body:
            lines.extend(_format_stmt(child, indent + 1))
        return lines

    if isinstance(stmt, ForRangeStmt):
        lines = [
            f"{pad}for {stmt.loop_var} from {format_expr(stmt.start)} to {format_expr(stmt.end)}:"
        ]
        for child in stmt.body:
            lines.extend(_format_stmt(child, indent + 1))
        return lines

    if isinstance(stmt, WhileStmt):
        lines = [f"{pad}while {format_expr(stmt.condition)}:"]
        for child in stmt.body:
            lines.extend(_format_stmt(child, indent + 1))
        return lines

    if isinstance(stmt, BreakStmt):
        return [f"{pad}break"]

    if isinstance(stmt, ContinueStmt):
        return [f"{pad}continue"]

    if isinstance(stmt, FuncDefStmt):
        params = ", ".join(f"{p.name}: {p.param_type}" for p in stmt.params)
        lines = [f"{pad}function {stmt.name}({params}) -> {stmt.return_type}:"]
        for child in stmt.body:
            lines.extend(_format_stmt(child, indent + 1))
        return lines

    if isinstance(stmt, ReturnStmt):
        if stmt.value is None:
            return [f"{pad}return"]
        return [f"{pad}return {format_expr(stmt.value)}"]

    if isinstance(stmt, RecordDefStmt):
        lines = [f"{pad}record {stmt.name}:"]
        if not stmt.fields:
            lines.append(f"{pad}    pass")
        for f in stmt.fields:
            lines.append(f"{pad}    {f.name}: {f.field_type}")
        return lines

    if isinstance(stmt, RecordSetFieldStmt):
        return [f"{pad}set {stmt.target}.{stmt.field_name} to {format_expr(stmt.value)}"]

    if isinstance(stmt, MapSetStmt):
        return [f"{pad}set {stmt.target}[{format_expr(stmt.key)}] to {format_expr(stmt.value)}"]

    if isinstance(stmt, SetAddStmt):
        return [f"{pad}add {format_expr(stmt.value)} to set {stmt.target}"]

    if isinstance(stmt, SetRemoveStmt):
        return [f"{pad}remove {format_expr(stmt.value)} from set {stmt.target}"]

    if isinstance(stmt, WriteFileStmt):
        return [f"{pad}write file {format_expr(stmt.filepath)} with {format_expr(stmt.content)}"]

    if isinstance(stmt, WriteFileBytesStmt):
        return [f"{pad}write bytes {format_expr(stmt.data)} to file {format_expr(stmt.filepath)}"]

    if isinstance(stmt, FillFloatBufferStmt):
        return [f"{pad}fill float buffer {stmt.target} with {format_expr(stmt.value)}"]

    if isinstance(stmt, WriteJsonStmt):
        return [f"{pad}write {format_expr(stmt.target)} as json to file {format_expr(stmt.filepath)}"]

    if isinstance(stmt, AppendFileStmt):
        return [f"{pad}append {format_expr(stmt.content)} to file {format_expr(stmt.filepath)}"]

    if isinstance(stmt, CopyFileStmt):
        return [f"{pad}copy file {format_expr(stmt.src)} to {format_expr(stmt.dst)}"]

    if isinstance(stmt, MoveFileStmt):
        return [f"{pad}move file {format_expr(stmt.src)} to {format_expr(stmt.dst)}"]

    if isinstance(stmt, RenameFileStmt):
        return [f"{pad}rename file {format_expr(stmt.path)} to {format_expr(stmt.new_name)}"]

    if isinstance(stmt, DeleteFileStmt):
        return [f"{pad}delete file {format_expr(stmt.path)}"]

    if isinstance(stmt, CreateDirectoryStmt):
        return [f"{pad}create directory {format_expr(stmt.path)}"]

    if isinstance(stmt, ChangeDirStmt):
        return [f"{pad}change directory {format_expr(stmt.path)}"]

    if isinstance(stmt, SetEnvVarStmt):
        return [f"{pad}set environment variable {format_expr(stmt.var_name)} to {format_expr(stmt.value)}"]

    if isinstance(stmt, EnterRawModeStmt):
        return [f"{pad}enter raw mode"]

    if isinstance(stmt, ExitRawModeStmt):
        return [f"{pad}exit raw mode"]

    if isinstance(stmt, PrintRawStmt):
        exprs = ", ".join(format_expr(e) for e in stmt.expressions)
        return [f"{pad}print without newline {exprs}"]

    if isinstance(stmt, SleepMsStmt):
        return [f"{pad}sleep {format_expr(stmt.duration_ms)} milliseconds"]

    if isinstance(stmt, SeedRandomStmt):
        return [f"{pad}seed random with {format_expr(stmt.seed)}"]

    if isinstance(stmt, ImportStmt):
        return [f"{pad}use {stmt.module}"]

    if isinstance(stmt, CallStmt):
        args_s = ", ".join(format_expr(a) for a in stmt.args)
        return [f"{pad}call {stmt.func_name}({args_s})"]

    raise TypeError(f"Unsupported statement node: {type(stmt)!r}")


def to_canonical_meme(program: ProgramIR) -> str:
    lines: list[str] = []
    for stmt in program.statements:
        lines.extend(_format_stmt(stmt, indent=0))
    return "\n".join(lines)
