"""Deterministic standalone Go (`go build`) code generator for Memelang ProgramIR."""

from __future__ import annotations

import json
import re
import subprocess
from memelang.codegen.base import (
    BaseGen,
    CSI_KEY_TABLE,
    READ_KEY_CSI_MAX_LEN,
    READ_KEY_ESC_TIMEOUT_MS,
    SS3_KEY_TABLE,
    _get_transitive_json_records,
    _map_types_of,
    _set_type_of,
    escape_str,
    used_builtin_records,
    validate_ident,
)
from memelang.ir.canonical import format_expr
from memelang.ir.walk import iter_stmt_bodies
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
    ForEachStmt,
    FormatIntExpr,
    FormatFloatExpr,
    FloatOfExpr,
    IntOfExpr,
    MathConstExpr,
    MathFuncExpr,
    ForRangeStmt,
    FuncDefStmt,
    IRExpr,
    IRStatement,
    IfStmt,
    ImportStmt,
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
    MapSetStmt,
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
    SwitchCase,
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

_GO_KEYWORDS = {
    "break", "default", "func", "interface", "select",
    "case", "defer", "go", "map", "struct",
    "chan", "else", "goto", "package", "switch",
    "const", "fallthrough", "if", "range", "type",
    "continue", "for", "import", "return", "var",
    "nil", "true", "false", "iota",
    "append", "cap", "close", "complex", "copy", "delete", "imag", "len", "make", "new", "panic", "print", "println", "real", "recover",
    "bool", "byte", "complex64", "complex128", "error", "float32", "float64", "int", "int8", "int16", "int32", "int64", "rune", "string", "uint", "uint8", "uint16", "uint32", "uint64", "uintptr",
    "main",
}


def _escape_go_str(val: str) -> str:
    return escape_str(val, "go")


def _go_ident(name: str) -> str:
    cleaned = validate_ident(name)
    if cleaned in _GO_KEYWORDS or cleaned.startswith("_meme_"):
        return f"m_{cleaned}"
    return cleaned


def _go_type(meme_type: str) -> str:
    mapping = {
        "Int": "int64",
        "Float": "float64",
        "Bool": "bool",
        "String": "string",
        "Bytes": "[]byte",
        "FloatBuffer": "_MemeFloatBuffer",
        "Void": "",
    }
    if meme_type in mapping:
        return mapping[meme_type]
    if meme_type.startswith("List<") and meme_type.endswith(">"):
        inner = meme_type[5:-1]
        return f"[]{_go_type(inner)}"
    if meme_type.startswith("Map<") and meme_type.endswith(">"):
        mt = _map_types_of(meme_type)
        if mt is not None:
            return f"map[{_go_type(mt[0])}]{_go_type(mt[1])}"
    set_t = _set_type_of(meme_type)
    if set_t is not None:
        return f"_MemeSet[{_go_type(set_t)}]"
    if meme_type.startswith("Optional<") and meme_type.endswith(">"):
        inner = meme_type[9:-1]
        return f"*{_go_type(inner)}"
    return _go_ident(meme_type)


class _GoGen(BaseGen):
    def __init__(self) -> None:
        self.uses_fmt = False
        self.uses_math = False
        self.uses_os = False
        self.uses_filepath = False
        self.uses_reflect = False
        self.uses_sort = False
        self.uses_strconv = False
        self.uses_strings = False
        self.uses_utf8 = False
        self.uses_syscall = False
        self.uses_runtime = False
        self.uses_unsafe = False
        self.uses_errors = False
        self.uses_bytes = False
        self.uses_crypto_rand = False
        self.uses_encoding_hex = False
        self.uses_exec = False
        self.uses_signal = False
        self.uses_json = False
        self.uses_slices = False
        self.uses_list_remove = False
        self.uses_parse_int_or_else = False
        self.uses_is_digit = False
        self.uses_is_letter = False
        self.uses_is_upper = False
        self.uses_is_lower = False
        self.uses_format_float = False
        self.uses_number_of = False
        self.uses_character_of = False
        self.uses_sha256 = False
        self.uses_time = False
        self.uses_env = False
        self.uses_env_or = False
        self.uses_run_command = False
        self.uses_run_interactive = False
        self.uses_current_dir = False
        self.uses_change_dir = False
        self.uses_set_env_var = False
        self.uses_read_line_opt = False
        self.uses_raw_mode = False
        self.uses_is_terminal = False
        self.uses_terminal_size = False
        self.uses_file_stat = False
        self.uses_realpath = False
        self.uses_path_within = False
        self.uses_monotonic_ms = False
        self.uses_read_key = False
        self.uses_sleep_ms = False
        self.uses_math_helpers = False
        self.uses_bytes_helpers = False
        self.uses_fbuf = False
        self.uses_fbuf_bytes = False
        self.uses_binary = False
        self.uses_string_from_bytes = False
        self.uses_base64 = False
        self.uses_sha256_file = False
        self.uses_io = False
        self.has_raw_mode = False

        self.uses_meme_fmt = False
        self.uses_int_div = False
        self.uses_int_mod = False
        self.uses_random_helpers = False
        self.uses_csprng_helpers = False
        self.uses_argv_helpers = False
        self.uses_input_helpers = False
        self.uses_file_io = False
        self.uses_json_io = False
        self.uses_json_list_opt = False
        self.uses_str_split = False
        self.uses_str_index_of = False
        self.uses_char_at = False
        self.uses_str_slice = False
        self.uses_optional_helpers = False
        self.uses_map_helpers = False
        self.uses_set = False
        self.uses_set_copy = False
        self.uses_map_copy = False
        self.uses_json_records = False
        self.uses_json_write = False
        self.json_records_read: set[str] = set()
        self.json_record_lists_read: set[str] = set()
        self.json_records_write: set[str] = set()

        self.func_returns: dict[str, MemeType] = {}
        self.records: dict[str, dict[str, MemeType]] = {}

    @property
    def exit_fn(self) -> str:
        return "_meme_exit" if self.has_raw_mode else "os.Exit"

    def _copy_bytes_expr(
        self, expr: IRExpr, scope: dict[str, MemeType], expected_type: str | None = None
    ) -> str:
        code = self.gen_expr(expr, scope)
        if (expected_type == "Bytes" or self.infer_type(expr, scope) == "Bytes") and not isinstance(
            expr, (EmptyBytesExpr, BytesOfSizeExpr, BytesFromStringExpr, BytesFromListExpr, BytesSliceExpr, BytesFromFloatBufferExpr)
        ):
            return f"append([]byte(nil), {code}...)"
        if (expected_type == "FloatBuffer" or self.infer_type(expr, scope) == "FloatBuffer") and not isinstance(
            expr, (EmptyFloatBufferExpr, FloatBufferOfSizeExpr, FloatBufferFromListExpr, FloatBufferSliceExpr)
        ):
            self.uses_fbuf = True
            return f"_meme_fbuf_copy({code})"
        return code

    def gen_expr(self, expr: IRExpr, scope: dict[str, MemeType]) -> str:
        if isinstance(expr, LiteralExpr):
            if expr.data_type == "Bool":
                return "true" if expr.value else "false"
            if expr.data_type == "Int":
                return f"int64({expr.value})"
            if expr.data_type == "Float":
                s = repr(float(expr.value))  # type: ignore[arg-type]
                if s == "-0.0":
                    self.uses_math = True
                    return "_meme_math.Copysign(0, -1)"
                if "." not in s and "e" not in s and "E" not in s:
                    s += ".0"
                return f"float64({s})"
            if expr.data_type == "String":
                return _escape_go_str(str(expr.value))

        if isinstance(expr, ListLiteralExpr):
            el_go = _go_type(expr.element_type)
            if not expr.elements:
                return f"[]{el_go}{{}}"
            inner = ", ".join(self._copy_bytes_expr(e, scope, expr.element_type) for e in expr.elements)
            return f"[]{el_go}{{{inner}}}"

        if isinstance(expr, VarRefExpr):
            return _go_ident(expr.name)

        if isinstance(expr, RandomIntExpr):
            self.uses_random_helpers = True
            return f"_meme_rand_int({self.gen_expr(expr.min_val, scope)}, {self.gen_expr(expr.max_val, scope)})"

        if isinstance(expr, RandomListExpr):
            self.uses_random_helpers = True
            return (
                f"_meme_rand_list({self.gen_expr(expr.count, scope)}, "
                f"{self.gen_expr(expr.min_val, scope)}, {self.gen_expr(expr.max_val, scope)})"
            )

        if isinstance(expr, UnaryOpExpr):
            if expr.op == "not":
                return f"(!{self.gen_expr(expr.operand, scope)})"
            return f"(-{self.gen_expr(expr.operand, scope)})"

        if isinstance(expr, BinaryOpExpr):
            left = self.gen_expr(expr.left, scope)
            right = self.gen_expr(expr.right, scope)
            left_t = self.infer_type(expr.left, scope)
            if expr.op == "+" and left_t == "String":
                return f"({left} + {right})"
            if expr.op in ("/", "//"):
                if expr.op == "//" or left_t == "Int":
                    self.uses_int_div = True
                    return f"_meme_int_div({left}, {right})"
                return f"({left} / {right})"
            if expr.op == "%":
                if left_t == "Int":
                    self.uses_int_mod = True
                    return f"_meme_int_mod({left}, {right})"
                self.uses_math = True
                return f"_meme_math.Mod({left}, {right})"
            if expr.op in ("==", "!="):
                right_t = self.infer_type(expr.right, scope)
                if left_t == "Bytes" and right_t == "Bytes":
                    self.uses_bytes = True
                    if expr.op == "==":
                        return f"bytes.Equal({left}, {right})"
                    return f"(!bytes.Equal({left}, {right}))"
                if left_t == "FloatBuffer" and right_t == "FloatBuffer":
                    self.uses_fbuf = True
                    if expr.op == "==":
                        return f"_meme_fbuf_eq({left}, {right})"
                    return f"(!_meme_fbuf_eq({left}, {right}))"
                has_none = isinstance(expr.left, OptionalNoneExpr) or isinstance(expr.right, OptionalNoneExpr)
                if (
                    left_t.startswith("List<")
                    or left_t.startswith("Map<")
                    or left_t.startswith("Set<")
                    or left_t in self.records
                    or ((left_t.startswith("Optional<") or right_t.startswith("Optional<")) and not has_none)
                ):
                    self.uses_reflect = True
                    if expr.op == "==":
                        return f"reflect.DeepEqual({left}, {right})"
                    return f"(!reflect.DeepEqual({left}, {right}))"
            op_map = {"and": "&&", "or": "||"}
            go_op = op_map.get(expr.op, expr.op)
            return f"({left} {go_op} {right})"

        if isinstance(expr, ListLengthExpr):
            return f"int64(len({self.gen_expr(expr.target, scope)}))"

        if isinstance(expr, ListIndexExpr):
            tgt = self.gen_expr(expr.target, scope)
            idx = self.gen_expr(expr.index, scope)
            if self.infer_type(expr.target, scope) == "Bytes":
                self.uses_bytes_helpers = True
                self.uses_fmt = True
                self.uses_os = True
                return f"_meme_bytes_get({tgt}, {idx})"
            if self.infer_type(expr.target, scope) == "FloatBuffer":
                self.uses_fbuf = True
                self.uses_fmt = True
                self.uses_os = True
                return f"_meme_fbuf_get({tgt}, {idx})"
            return f"{tgt}[{idx}]"

        if isinstance(expr, CallExpr):
            args = ", ".join(self._copy_bytes_expr(a, scope) for a in expr.args)
            return f"{_go_ident(expr.func_name)}({args})"

        if isinstance(expr, ReadInputExpr):
            self.uses_input_helpers = True
            raw = f"_meme_read_line({_escape_go_str(expr.prompt)})"
            if expr.target_type == "Int":
                return f"_meme_parse_int({raw})"
            if expr.target_type == "Float":
                return f"_meme_parse_float({raw})"
            if expr.target_type == "Bool":
                self.uses_strings = True
                return f"func(s string) bool {{ s = strings.TrimSpace(strings.ToLower(s)); return s == \"true\" || s == \"1\" || s == \"yes\" }}({raw})"
            return raw

        if isinstance(expr, StrEndsWithExpr):
            self.uses_strings = True
            tgt = self.gen_expr(expr.target, scope)
            suf = self.gen_expr(expr.suffix, scope)
            return f"strings.HasSuffix(strings.ToLower(strings.TrimSpace({tgt})), strings.ToLower({suf}))"

        if isinstance(expr, StrStartsWithExpr):
            self.uses_strings = True
            tgt = self.gen_expr(expr.target, scope)
            pre = self.gen_expr(expr.prefix, scope)
            return f"strings.HasPrefix({tgt}, {pre})"

        if isinstance(expr, StrContainsExpr):
            self.uses_strings = True
            tgt = self.gen_expr(expr.target, scope)
            sub = self.gen_expr(expr.substring, scope)
            return f"strings.Contains({tgt}, {sub})"

        if isinstance(expr, StringReplaceExpr):
            self.uses_strings = True
            tgt = self.gen_expr(expr.target, scope)
            old_s = self.gen_expr(expr.old, scope)
            new_s = self.gen_expr(expr.new, scope)
            return f"strings.ReplaceAll({tgt}, {old_s}, {new_s})"

        if isinstance(expr, StringUpperExpr):
            self.uses_strings = True
            return f"strings.ToUpper({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, StringLowerExpr):
            self.uses_strings = True
            return f"strings.ToLower({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, StringTrimExpr):
            self.uses_strings = True
            return f"strings.TrimSpace({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, StringSplitExpr):
            self.uses_str_split = True
            return f"_meme_str_split({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.separator, scope)})"

        if isinstance(expr, StringJoinExpr):
            self.uses_strings = True
            return f"strings.Join({self.gen_expr(expr.items, scope)}, {self.gen_expr(expr.separator, scope)})"

        if isinstance(expr, StringIndexOfExpr):
            self.uses_str_index_of = True
            self.uses_strings = True
            tgt = self.gen_expr(expr.target, scope)
            sub = self.gen_expr(expr.substring, scope)
            return f"_meme_str_index_of({tgt}, {sub})"

        if isinstance(expr, StringCharAtExpr):
            self.uses_char_at = True
            return f"_meme_char_at({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.index, scope)})"

        if isinstance(expr, StringLengthExpr):
            self.uses_utf8 = True
            tgt = self.gen_expr(expr.target, scope)
            return f"int64(utf8.RuneCountInString({tgt}))"

        if isinstance(expr, StringSliceExpr):
            self.uses_str_slice = True
            tgt = self.gen_expr(expr.target, scope)
            start = self.gen_expr(expr.start, scope)
            end = self.gen_expr(expr.end, scope)
            return f"_meme_str_slice({tgt}, {start}, {end})"

        if isinstance(expr, ParseIntExpr):
            self.uses_input_helpers = True
            self.uses_strconv = True
            self.uses_strings = True
            self.uses_os = True
            self.uses_fmt = True
            return f"_meme_parse_int({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, ParseIntOrDefaultExpr):
            self.uses_parse_int_or_else = True
            self.uses_strconv = True
            self.uses_strings = True
            tgt = self.gen_expr(expr.target, scope)
            dflt = self.gen_expr(expr.default_val, scope)
            return f"_meme_parse_int_or_else({tgt}, func() int64 {{ return {dflt} }})"

        if isinstance(expr, IsDigitExpr):
            self.uses_is_digit = True
            return f"_meme_is_digit({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, IsLetterExpr):
            self.uses_is_letter = True
            return f"_meme_is_letter({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, IsUpperExpr):
            self.uses_is_upper = True
            return f"_meme_is_upper({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, IsLowerExpr):
            self.uses_is_lower = True
            return f"_meme_is_lower({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, FormatIntExpr):
            self.uses_strconv = True
            return f"strconv.FormatInt({self.gen_expr(expr.target, scope)}, 10)"

        if isinstance(expr, FormatFloatExpr):
            self.uses_format_float = True
            self.uses_fmt = True
            self.uses_math = True
            tgt = self.gen_expr(expr.target, scope)
            dec = self.gen_expr(expr.decimals, scope)
            return f"_meme_format_float({tgt}, {dec})"

        if isinstance(expr, FloatOfExpr):
            return f"float64({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, IntOfExpr):
            self.uses_math = True
            self.uses_math_helpers = True
            return f"_meme_int_of({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, MathConstExpr):
            self.uses_math = True
            return "_meme_math.Pi"

        if isinstance(expr, MathFuncExpr):
            self.uses_math = True
            fn = expr.func
            arg_codes = [self.gen_expr(a, scope) for a in expr.args]
            if fn == "abs":
                at = self.infer_type(expr.args[0], scope)
                if at == "Int":
                    self.uses_math_helpers = True
                    return f"_meme_abs_int({arg_codes[0]})"
                return f"_meme_math.Abs({arg_codes[0]})"
            if fn in ("min", "max"):
                self.uses_math_helpers = True
                at = self.infer_type(expr.args[0], scope)
                suffix = "int" if at == "Int" else "float"
                return f"_meme_{fn}_{suffix}({arg_codes[0]}, {arg_codes[1]})"
            if fn == "clamp":
                self.uses_math_helpers = True
                at = self.infer_type(expr.args[0], scope)
                suffix = "int" if at == "Int" else "float"
                return f"_meme_clamp_{suffix}({arg_codes[0]}, {arg_codes[1]}, {arg_codes[2]})"
            if fn in ("floor", "ceil", "round", "sqrt", "log", "exp"):
                self.uses_math_helpers = True
                return f"_meme_{fn}({arg_codes[0]})"
            if fn == "pow":
                self.uses_math_helpers = True
                return f"_meme_pow({arg_codes[0]}, {arg_codes[1]})"
            if fn == "hypot":
                self.uses_math_helpers = True
                return f"_meme_hypot({arg_codes[0]}, {arg_codes[1]})"
            if fn == "tanh":
                return f"_meme_math.Tanh({arg_codes[0]})"
            if fn == "sin":
                return f"_meme_math.Sin({arg_codes[0]})"
            if fn == "cos":
                return f"_meme_math.Cos({arg_codes[0]})"
            if fn == "atan2":
                return f"_meme_math.Atan2({arg_codes[0]}, {arg_codes[1]})"
            raise ValueError(f"Unsupported math function: {fn}")

        if isinstance(expr, NumberOfExpr):
            self.uses_number_of = True
            tgt = self.gen_expr(expr.target, scope)
            return f"_meme_number_of({tgt})"

        if isinstance(expr, CharacterOfExpr):
            self.uses_character_of = True
            tgt = self.gen_expr(expr.target, scope)
            return f"_meme_character_of({tgt})"

        if isinstance(expr, Sha256Expr):
            self.uses_sha256 = True
            tgt = self.gen_expr(expr.target, scope)
            if self.infer_type(expr.target, scope) == "Bytes":
                self.uses_bytes_helpers = True
                return f"_meme_sha256_bytes({tgt})"
            return f"_meme_sha256({tgt})"

        if isinstance(expr, CurrentEpochExpr):
            self.uses_time = True
            return "time.Now().Unix()"

        if isinstance(expr, EnvVarExpr):
            self.uses_os = True
            v = self.gen_expr(expr.var_name, scope)
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope)
                self.uses_env_or = True
                return f"_meme_env_var_or({v}, {d})"
            self.uses_env = True
            return f"_meme_env_var({v})"

        if isinstance(expr, ReadJsonListExpr):
            if expr.element_type not in ("Int", "Float", "String", "Bool"):
                raise ValueError(f"Unsupported ReadJsonList element type: {expr.element_type!r}")
            self.uses_json_io = True
            el_lower = expr.element_type.lower()
            if expr.default_val is not None:
                self.uses_json_list_opt = True
                call = f"_meme_read_json_list_{el_lower}_opt({self.gen_expr(expr.filepath, scope)})"
                if not isinstance(expr.default_val, OptionalNoneExpr):
                    go_t = _go_type(expr.element_type)
                    d = self.gen_expr(expr.default_val, scope)
                    return f"(func() []{go_t} {{ if _r := {call}; _r != nil {{ return *_r }}; return {d} }}())"
                return call
            return f"_meme_read_json_list_{el_lower}({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadJsonRecordExpr):
            self.uses_json_records = True
            self.json_records_read.add(expr.record_name)
            p = self.gen_expr(expr.filepath, scope)
            call = f"_meme_read_json_record_{_go_ident(expr.record_name)}({p})"
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope)
                return f"(func() {_go_ident(expr.record_name)} {{ if _r := {call}; _r != nil {{ return *_r }}; return {d} }}())"
            return call

        if isinstance(expr, ReadJsonRecordsExpr):
            self.uses_json_records = True
            self.json_record_lists_read.add(expr.record_name)
            p = self.gen_expr(expr.filepath, scope)
            call = f"_meme_read_json_records_{_go_ident(expr.record_name)}({p})"
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope)
                return f"(func() []{_go_ident(expr.record_name)} {{ if _r := {call}; _r != nil {{ return *_r }}; return {d} }}())"
            return call

        if isinstance(expr, FileExistsExpr):
            self.uses_file_io = True
            return f"_meme_file_exists({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadFileStringExpr):
            self.uses_file_io = True
            if expr.default_val is not None:
                call = f"_meme_read_file_string_opt({self.gen_expr(expr.filepath, scope)})"
                if not isinstance(expr.default_val, OptionalNoneExpr):
                    d = self.gen_expr(expr.default_val, scope)
                    return f"(func() string {{ if _r := {call}; _r != nil {{ return *_r }}; return {d} }}())"
                return call
            return f"_meme_read_file_string({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadFileLinesExpr):
            self.uses_file_io = True
            if expr.default_val is not None:
                call = f"_meme_read_file_lines_opt({self.gen_expr(expr.filepath, scope)})"
                if not isinstance(expr.default_val, OptionalNoneExpr):
                    d = self.gen_expr(expr.default_val, scope)
                    return f"(func() []string {{ if _r := {call}; _r != nil {{ return *_r }}; return {d} }}())"
                return call
            return f"_meme_read_file_lines({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ListFilesExpr):
            self.uses_file_io = True
            return f"_meme_list_files({self.gen_expr(expr.path, scope)})"

        if isinstance(expr, ArgCountExpr):
            self.uses_os = True
            return "int64(len(os.Args))"

        if isinstance(expr, ArgAtExpr):
            self.uses_argv_helpers = True
            return f"_meme_arg_at({self.gen_expr(expr.index, scope)})"

        if isinstance(expr, RecordLiteralExpr):
            r_schema = self.records.get(expr.record_name, {})
            fields = ", ".join(
                f"{_go_ident(f.name)}: {self._copy_bytes_expr(f.value, scope, r_schema.get(f.name))}"
                for f in expr.fields
            )
            return f"{_go_ident(expr.record_name)}{{{fields}}}"

        if isinstance(expr, RecordFieldExpr):
            return f"{self.gen_expr(expr.target, scope)}.{_go_ident(expr.field_name)}"

        if isinstance(expr, MapLiteralExpr):
            k_go = _go_type(expr.key_type)
            v_go = _go_type(expr.value_type)
            if not expr.entries:
                return f"make(map[{k_go}]{v_go})"
            inits = ", ".join(
                f"{self.gen_expr(e.key, scope)}: {self._copy_bytes_expr(e.value, scope, expr.value_type)}"
                for e in expr.entries
            )
            return f"map[{k_go}]{v_go}{{{inits}}}"

        if isinstance(expr, MapGetExpr):
            tgt = self.gen_expr(expr.target, scope)
            k = self.gen_expr(expr.key, scope)
            if expr.default_val is not None:
                self.uses_map_helpers = True
                def_val = self.gen_expr(expr.default_val, scope)
                return f"_meme_map_get({tgt}, {k}, {def_val})"
            return f"({tgt})[{k}]"

        if isinstance(expr, MapHasKeyExpr):
            self.uses_map_helpers = True
            tgt = self.gen_expr(expr.target, scope)
            k = self.gen_expr(expr.key, scope)
            return f"_meme_map_has_key({tgt}, {k})"

        if isinstance(expr, OptionalNoneExpr):
            return "nil"

        if isinstance(expr, OptionalWrapExpr):
            self.uses_optional_helpers = True
            return f"_meme_some({self._copy_bytes_expr(expr.value, scope)})"

        if isinstance(expr, OptionalIsNothingExpr):
            tgt = self.gen_expr(expr.target, scope)
            if expr.negated:
                return f"({tgt} != nil)"
            return f"({tgt} == nil)"

        if isinstance(expr, OptionalUnwrapExpr):
            self.uses_optional_helpers = True
            return f"_meme_unwrap({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, OptionalUnwrapOrDefaultExpr):
            self.uses_optional_helpers = True
            tgt = self.gen_expr(expr.target, scope)
            val_t = self.infer_type(expr, scope)
            dflt_t = _go_type(val_t)
            dflt = self.gen_expr(expr.default_val, scope)
            return f"_meme_unwrap_or_else({tgt}, func() {dflt_t} {{ return {dflt} }})"

        if isinstance(expr, EmptySetExpr):
            self.uses_set = True
            return f"make(_MemeSet[{_go_type(expr.element_type)}])"

        if isinstance(expr, SetLiteralExpr):
            self.uses_set = True
            go_el = _go_type(expr.element_type)
            if not expr.elements:
                return f"make(_MemeSet[{go_el}])"
            inserts = "; ".join(f"_s[{self.gen_expr(e, scope)}] = true" for e in expr.elements)
            return f"func() _MemeSet[{go_el}] {{ _s := make(_MemeSet[{go_el}]); {inserts}; return _s }}()"

        if isinstance(expr, SetContainsExpr):
            self.uses_set = True
            return f"{self.gen_expr(expr.target, scope)}[{self.gen_expr(expr.value, scope)}]"

        if isinstance(expr, SetLengthExpr):
            self.uses_set = True
            return f"int64(len({self.gen_expr(expr.target, scope)}))"

        if isinstance(expr, RunCommandExpr):
            self.uses_run_command = True
            return f"_meme_run_command({self.gen_expr(expr.argv, scope)})"

        if isinstance(expr, RunInteractiveExpr):
            self.uses_run_interactive = True
            return f"_meme_run_interactive({self.gen_expr(expr.argv, scope)})"

        if isinstance(expr, CurrentDirExpr):
            self.uses_current_dir = True
            return "_meme_current_dir()"

        if isinstance(expr, TryChangeDirExpr):
            self.uses_change_dir = True
            return f"_meme_try_change_dir({self.gen_expr(expr.path, scope)})"

        if isinstance(expr, ReadLineOptExpr):
            self.uses_read_line_opt = True
            call = f"_meme_read_line_opt({_escape_go_str(expr.prompt)})"
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                self.uses_optional_helpers = True
                d = self.gen_expr(expr.default_val, scope)
                return f"_meme_unwrap_or_else({call}, func() string {{ return {d} }})"
            return call

        if isinstance(expr, IsTerminalExpr):
            self.uses_is_terminal = True
            return "_meme_is_terminal()"

        if isinstance(expr, TerminalSizeExpr):
            self.uses_terminal_size = True
            return "_meme_terminal_size()"

        if isinstance(expr, FileStatExpr):
            self.uses_file_stat = True
            self.uses_os = True
            self.uses_strings = True
            self.uses_reflect = True
            return f"_meme_file_stat({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, RealpathExpr):
            self.uses_realpath = True
            self.uses_os = True
            self.uses_filepath = True
            self.uses_strings = True
            return f"_meme_realpath({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, PathWithinExpr):
            self.uses_realpath = True
            self.uses_path_within = True
            self.uses_os = True
            self.uses_filepath = True
            self.uses_strings = True
            return f"_meme_path_within({self.gen_expr(expr.filepath, scope)}, {self.gen_expr(expr.root, scope)})"

        if isinstance(expr, MonotonicMsExpr):
            self.uses_monotonic_ms = True
            self.uses_time = True
            return "_meme_monotonic_ms()"

        if isinstance(expr, RandomFloatExpr):
            self.uses_random_helpers = True
            if expr.min_val is not None and expr.max_val is not None:
                return f"_meme_rand_float_range({self.gen_expr(expr.min_val, scope)}, {self.gen_expr(expr.max_val, scope)})"
            return "_meme_rand_float()"

        if isinstance(expr, SecureRandomHexExpr):
            self.uses_csprng_helpers = True
            return f"_meme_secure_random_hex({self.gen_expr(expr.num_bytes, scope)})"

        if isinstance(expr, SecureRandomIntExpr):
            self.uses_csprng_helpers = True
            return f"_meme_secure_random_int({self.gen_expr(expr.min_val, scope)}, {self.gen_expr(expr.max_val, scope)})"

        if isinstance(expr, RandomUuidExpr):
            self.uses_csprng_helpers = True
            return "_meme_random_uuid()"

        if isinstance(expr, EmptyBytesExpr):
            return "[]byte{}"

        if isinstance(expr, BytesOfSizeExpr):
            self.uses_bytes_helpers = True
            self.uses_fmt = True
            self.uses_os = True
            return f"_meme_bytes_of_size({self.gen_expr(expr.size, scope)})"

        if isinstance(expr, BytesFromStringExpr):
            return f"[]byte({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, BytesFromListExpr):
            self.uses_bytes_helpers = True
            self.uses_fmt = True
            self.uses_os = True
            return f"_meme_bytes_from_list({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, StringFromBytesExpr):
            self.uses_string_from_bytes = True
            self.uses_bytes = True
            self.uses_utf8 = True
            return f"_meme_string_from_bytes({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, BytesToHexExpr):
            self.uses_encoding_hex = True
            return f"hex.EncodeToString({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, BytesLengthExpr):
            return f"int64(len({self.gen_expr(expr.target, scope)}))"

        if isinstance(expr, BytesSliceExpr):
            self.uses_bytes_helpers = True
            return (
                f"_meme_bytes_slice({self.gen_expr(expr.target, scope)}, "
                f"{self.gen_expr(expr.start, scope)}, {self.gen_expr(expr.end, scope)})"
            )

        if isinstance(expr, Sha256FileExpr):
            self.uses_file_io = True
            self.uses_sha256 = True
            self.uses_sha256_file = True
            self.uses_io = True
            self.uses_strings = True
            self.uses_os = True
            self.uses_syscall = True
            return f"_meme_sha256_file({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadFileBytesExpr):
            self.uses_file_io = True
            self.uses_bytes_helpers = True
            self.uses_io = True
            self.uses_strings = True
            self.uses_os = True
            self.uses_syscall = True
            return f"_meme_read_file_bytes({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadFileBytesChunkExpr):
            self.uses_file_io = True
            self.uses_bytes_helpers = True
            self.uses_io = True
            self.uses_strings = True
            self.uses_os = True
            self.uses_syscall = True
            return (
                f"_meme_read_file_bytes_chunk({self.gen_expr(expr.count, scope)}, "
                f"{self.gen_expr(expr.filepath, scope)}, {self.gen_expr(expr.offset, scope)})"
            )

        if isinstance(expr, Base64EncodeExpr):
            self.uses_base64 = True
            return f"base64.StdEncoding.EncodeToString({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, Base64DecodeExpr):
            self.uses_base64 = True
            self.uses_strings = True
            return f"_meme_base64_decode({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, EmptyFloatBufferExpr):
            self.uses_fbuf = True
            return "_MemeFloatBuffer{}"

        if isinstance(expr, FloatBufferOfSizeExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_of_size({self.gen_expr(expr.size, scope)})"

        if isinstance(expr, FloatBufferFromListExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_from_list({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, ListFromFloatBufferExpr):
            self.uses_fbuf = True
            return f"_meme_list_from_fbuf({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, BytesFromFloatBufferExpr):
            self.uses_fbuf = True
            self.uses_fbuf_bytes = True
            self.uses_bytes_helpers = True
            self.uses_math = True
            self.uses_binary = True
            return f"_meme_bytes_from_fbuf({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, FloatBufferFromBytesExpr):
            self.uses_fbuf = True
            self.uses_fbuf_bytes = True
            self.uses_bytes_helpers = True
            self.uses_math = True
            self.uses_binary = True
            return f"_meme_fbuf_from_bytes({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, FloatBufferLengthExpr):
            self.uses_fbuf = True
            return f"int64(len({self.gen_expr(expr.target, scope)}))"

        if isinstance(expr, FloatBufferSliceExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_slice({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.start, scope)}, {self.gen_expr(expr.end, scope)})"

        if isinstance(expr, FloatBufferDotExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_dot({self.gen_expr(expr.left, scope)}, {self.gen_expr(expr.right, scope)})"

        if isinstance(expr, FloatBufferSumExpr):
            self.uses_fbuf = True
            return f"_meme_fbuf_sum({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, ReadKeyExpr):
            self.uses_read_key = True
            if expr.timeout_ms is None:
                return "_meme_read_key(false, 0)"
            return f"_meme_read_key(true, {self.gen_expr(expr.timeout_ms, scope)})"

        raise TypeError(f"Unsupported IRExpr: {type(expr)!r}")

    def gen_stmt(
        self, stmt: IRStatement, scope: dict[str, MemeType], indent: int = 1
    ) -> list[str]:
        pad = "    " * indent

        if isinstance(stmt, VarDeclStmt):
            val_code = self.gen_expr(stmt.value, scope)
            if isinstance(stmt.value, VarRefExpr) and stmt.var_type.startswith("List<"):
                go_t = _go_type(stmt.var_type)
                val_code = f"append({go_t}{{}}, {val_code}...)"
            elif stmt.var_type == "Bytes" and not isinstance(stmt.value, (EmptyBytesExpr, BytesOfSizeExpr, BytesFromStringExpr, BytesFromListExpr, BytesSliceExpr, BytesFromFloatBufferExpr)):
                val_code = f"append([]byte(nil), {val_code}...)"
            elif stmt.var_type == "FloatBuffer" and not isinstance(stmt.value, (EmptyFloatBufferExpr, FloatBufferOfSizeExpr, FloatBufferFromListExpr, FloatBufferSliceExpr)):
                self.uses_fbuf = True
                val_code = f"_meme_fbuf_copy({val_code})"
            scope[stmt.name] = stmt.var_type
            ident = _go_ident(stmt.name)
            go_t = _go_type(stmt.var_type)
            return [
                f"{pad}var {ident} {go_t} = {val_code}",
                f"{pad}_ = {ident}",
            ]

        if isinstance(stmt, AssignStmt):
            tgt_t = scope.get(stmt.name, "")
            val_code = self.gen_expr(stmt.value, scope)
            if isinstance(stmt.value, VarRefExpr) and tgt_t.startswith("List<"):
                go_t = _go_type(tgt_t)
                val_code = f"append({go_t}{{}}, {val_code}...)"
            elif tgt_t == "Bytes" and not isinstance(stmt.value, (EmptyBytesExpr, BytesOfSizeExpr, BytesFromStringExpr, BytesFromListExpr, BytesSliceExpr, BytesFromFloatBufferExpr)):
                val_code = f"append([]byte(nil), {val_code}...)"
            elif tgt_t == "FloatBuffer" and not isinstance(stmt.value, (EmptyFloatBufferExpr, FloatBufferOfSizeExpr, FloatBufferFromListExpr, FloatBufferSliceExpr)):
                self.uses_fbuf = True
                val_code = f"_meme_fbuf_copy({val_code})"
            return [f"{pad}{_go_ident(stmt.name)} = {val_code}"]

        if isinstance(stmt, CompoundAssignStmt):
            ident = _go_ident(stmt.target)
            val = self.gen_expr(stmt.value, scope)
            target_t = scope.get(stmt.target, "Int")
            if stmt.operator == "/" and target_t == "Int":
                self.uses_int_div = True
                return [f"{pad}{ident} = _meme_int_div({ident}, {val})"]
            return [f"{pad}{ident} {stmt.operator}= {val}"]

        if isinstance(stmt, SortCollectionStmt):
            self.uses_sort = True
            tgt = _go_ident(stmt.target)
            col_t = scope.get(stmt.target, "List<Int>")
            if col_t == "List<Bool>":
                if stmt.direction == "ascending":
                    return [f"{pad}sort.SliceStable({tgt}, func(i, j int) bool {{ return !{tgt}[i] && {tgt}[j] }})"]
                return [f"{pad}sort.SliceStable({tgt}, func(i, j int) bool {{ return {tgt}[i] && !{tgt}[j] }})"]
            cmp_op = "<" if stmt.direction == "ascending" else ">"
            return [
                f"{pad}sort.SliceStable({tgt}, func(i, j int) bool {{ return {tgt}[i] {cmp_op} {tgt}[j] }})"
            ]

        if isinstance(stmt, ClampCollectionStmt):
            tgt = _go_ident(stmt.target)
            lo = self.gen_expr(stmt.min_val, scope)
            hi = self.gen_expr(stmt.max_val, scope)
            return [
                f"{pad}{{",
                f"{pad}    _lo, _hi := {lo}, {hi}",
                f"{pad}    for _i := range {tgt} {{",
                f"{pad}        if {tgt}[_i] < _lo {{ {tgt}[_i] = _lo }} else if {tgt}[_i] > _hi {{ {tgt}[_i] = _hi }}",
                f"{pad}    }}",
                f"{pad}}}",
            ]

        if isinstance(stmt, FilterCollectionStmt):
            tgt = _go_ident(stmt.target)
            iv = _go_ident(stmt.item_var)
            sub = dict(scope)
            col_t = scope.get(stmt.target, "List<Int>")
            elem_t = col_t[5:-1] if col_t.startswith("List<") else "Int"
            sub[stmt.item_var] = elem_t  # type: ignore[assignment]
            pred = self.gen_expr(stmt.predicate, sub)
            go_elem_t = _go_type(elem_t)
            return [
                f"{pad}{{",
                f"{pad}    _filtered := make([]{go_elem_t}, 0, len({tgt}))",
                f"{pad}    for _, {iv} := range {tgt} {{",
                f"{pad}        _ = {iv}",
                f"{pad}        if {pred} {{",
                f"{pad}            _filtered = append(_filtered, {iv})",
                f"{pad}        }}",
                f"{pad}    }}",
                f"{pad}    {tgt} = _filtered",
                f"{pad}}}",
            ]

        if isinstance(stmt, ListAppendStmt):
            tgt = _go_ident(stmt.target)
            tgt_t = scope.get(stmt.target, "")
            el_t = tgt_t[5:-1] if tgt_t.startswith("List<") else None
            val = self._copy_bytes_expr(stmt.value, scope, el_t)
            return [f"{pad}{tgt} = append({tgt}, {val})"]

        if isinstance(stmt, ListInsertStmt):
            self.uses_slices = True
            tgt = _go_ident(stmt.target)
            idx = self.gen_expr(stmt.index, scope)
            tgt_t = scope.get(stmt.target, "")
            el_t = tgt_t[5:-1] if tgt_t.startswith("List<") else None
            val = self._copy_bytes_expr(stmt.value, scope, el_t)
            return [f"{pad}{tgt} = slices.Insert({tgt}, int({idx}), {val})"]

        if isinstance(stmt, ListSetIndexStmt):
            tgt = _go_ident(stmt.target)
            idx = self.gen_expr(stmt.index, scope)
            tgt_t = scope.get(stmt.target, "")
            if tgt_t == "Bytes":
                val = self.gen_expr(stmt.value, scope)
                self.uses_bytes_helpers = True
                self.uses_fmt = True
                self.uses_os = True
                return [f"{pad}_meme_bytes_set({tgt}, {idx}, {val})"]
            if tgt_t == "FloatBuffer":
                val = self.gen_expr(stmt.value, scope)
                self.uses_fbuf = True
                self.uses_fmt = True
                self.uses_os = True
                return [f"{pad}_meme_fbuf_set({tgt}, {idx}, {val})"]
            el_t = tgt_t[5:-1] if tgt_t.startswith("List<") else None
            val = self._copy_bytes_expr(stmt.value, scope, el_t)
            if stmt.nested_index is not None:
                nidx = self.gen_expr(stmt.nested_index, scope)
                return [f"{pad}{tgt}[{idx}][{nidx}] = {val}"]
            return [f"{pad}{tgt}[{idx}] = {val}"]

        if isinstance(stmt, ListRemoveStmt):
            self.uses_slices = True
            self.uses_list_remove = True
            self.uses_fmt = True
            self.uses_os = True
            tgt = _go_ident(stmt.target)
            if stmt.index is not None:
                idx = self.gen_expr(stmt.index, scope)
                return [f"{pad}{tgt} = _meme_list_remove({tgt}, {idx})"]
            return [f"{pad}{tgt} = _meme_list_remove_last({tgt})"]

        if isinstance(stmt, FailStmt):
            self.uses_fmt = True
            self.uses_os = True
            self.uses_meme_fmt = True
            msg = self.gen_expr(stmt.message, scope)
            return [
                f"{pad}fmt.Println(_meme_fmt({msg}))",
                f"{pad}{self.exit_fn}(1)",
            ]

        if isinstance(stmt, ExitStmt):
            self.uses_os = True
            code = self.gen_expr(stmt.code, scope)
            return [f"{pad}{self.exit_fn}(int(({code}) & 0xFF))"]

        if isinstance(stmt, AssertStmt):
            self.uses_os = True
            self.uses_fmt = True
            cond = self.gen_expr(stmt.condition, scope)
            line = stmt.source_line if stmt.source_line is not None else 1
            src_text = stmt.source_text if getattr(stmt, "source_text", None) else format_expr(stmt.condition)
            escaped_src = _escape_go_str(src_text)
            return [
                f"{pad}if !({cond}) {{",
                f"{pad}    fmt.Fprintf(os.Stderr, \"ASSERT FAILED line %d: %s\\n\", {line}, {escaped_src})",
                f"{pad}    {self.exit_fn}(1)",
                f"{pad}}}",
            ]

        if isinstance(stmt, (PrintStmt, PrintRawStmt, PrintErrorStmt)):
            self.uses_fmt = True
            self.uses_meme_fmt = True
            is_err = isinstance(stmt, PrintErrorStmt)
            is_raw = isinstance(stmt, PrintRawStmt)
            if is_err:
                self.uses_os = True
            call_prefix = "fmt.Fprintln(os.Stderr, " if is_err else ("fmt.Print(" if is_raw else "fmt.Println(")
            if is_raw and not stmt.expressions:
                return []
            if len(stmt.expressions) == 1:
                return [f"{pad}{call_prefix}_meme_fmt({self.gen_expr(stmt.expressions[0], scope)}))"]
            self.uses_strings = True
            args = ", ".join(f"_meme_fmt({self.gen_expr(e, scope)})" for e in stmt.expressions)
            return [f'{pad}{call_prefix}strings.Join([]string{{{args}}}, " "))']

        if isinstance(stmt, EnterRawModeStmt):
            self.uses_raw_mode = True
            return [f"{pad}_meme_enter_raw_mode()"]

        if isinstance(stmt, ExitRawModeStmt):
            self.uses_raw_mode = True
            return [f"{pad}_meme_exit_raw_mode()"]

        if isinstance(stmt, SleepMsStmt):
            self.uses_sleep_ms = True
            return [f"{pad}_meme_sleep_ms({self.gen_expr(stmt.duration_ms, scope)})"]

        if isinstance(stmt, SeedRandomStmt):
            self.uses_random_helpers = True
            return [f"{pad}_meme_seed_random({self.gen_expr(stmt.seed, scope)})"]

        if isinstance(stmt, IfStmt):
            lines = [f"{pad}if {self.gen_expr(stmt.condition, scope)} {{"]
            then_scope = dict(scope)
            for ch in stmt.then_body:
                lines.extend(self.gen_stmt(ch, then_scope, indent + 1))
            if stmt.else_body:
                lines.append(f"{pad}}} else {{")
                else_scope = dict(scope)
                for ch in stmt.else_body:
                    lines.extend(self.gen_stmt(ch, else_scope, indent + 1))
            lines.append(f"{pad}}}")
            return lines

        if isinstance(stmt, SwitchStmt):
            tgt = self.gen_expr(stmt.target, scope)
            lines = [f"{pad}switch {tgt} {{"]
            for case in stmt.cases:
                lines.append(f"{pad}case {self.gen_expr(case.value, scope)}:")
                case_scope = dict(scope)
                if not case.body:
                    lines.append(f"{pad}    // empty")
                else:
                    for ch in case.body:
                        lines.extend(self.gen_stmt(ch, case_scope, indent + 1))
            if stmt.default_body:
                lines.append(f"{pad}default:")
                def_scope = dict(scope)
                for ch in stmt.default_body:
                    lines.extend(self.gen_stmt(ch, def_scope, indent + 1))
            lines.append(f"{pad}}}")
            return lines

        if isinstance(stmt, ForEachStmt):
            col_expr = (
                stmt.collection_expr
                if stmt.collection_expr is not None
                else VarRefExpr(name=stmt.collection)
            )
            sub = dict(scope)
            col_t = self.infer_type(col_expr, scope)
            map_t = _map_types_of(col_t)
            col_ident = (
                _go_ident(stmt.collection)
                if isinstance(col_expr, VarRefExpr)
                else "_meme_col"
            )
            item_ident = _go_ident(stmt.item_var)
            set_t = _set_type_of(col_t)
            if map_t is not None:
                self.uses_sort = True
                sub[stmt.item_var] = map_t[0]  # type: ignore[assignment]
                k_go = _go_type(map_t[0])
                lines = [f"{pad}{{"]
                if not isinstance(col_expr, VarRefExpr):
                    lines.append(f"{pad}    _meme_col := {self.gen_expr(col_expr, scope)}")
                lines.extend([
                    f"{pad}    _meme_keys := make([]{k_go}, 0, len({col_ident}))",
                    f"{pad}    for _k := range {col_ident} {{",
                    f"{pad}        _meme_keys = append(_meme_keys, _k)",
                    f"{pad}    }}",
                ])
                if map_t[0] == "Bool":
                    lines.append(
                        f"{pad}    sort.SliceStable(_meme_keys, func(i, j int) bool {{ return !_meme_keys[i] && _meme_keys[j] }})"
                    )
                else:
                    lines.append(
                        f"{pad}    sort.SliceStable(_meme_keys, func(i, j int) bool {{ return _meme_keys[i] < _meme_keys[j] }})"
                    )
                if stmt.index_var is not None:
                    sub[stmt.index_var] = "Int"
                    idx_ident = _go_ident(stmt.index_var)
                    lines.append(f"{pad}    for _meme_idx, {item_ident} := range _meme_keys {{")
                    lines.append(f"{pad}        _ = {item_ident}")
                    lines.append(f"{pad}        {idx_ident} := int64(_meme_idx)")
                    lines.append(f"{pad}        _ = {idx_ident}")
                else:
                    lines.append(f"{pad}    for _, {item_ident} := range _meme_keys {{")
                    lines.append(f"{pad}        _ = {item_ident}")
                for ch in stmt.body:
                    lines.extend(self.gen_stmt(ch, sub, indent + 2))
                lines.append(f"{pad}    }}")
                lines.append(f"{pad}}}")
                return lines
            elif set_t is not None:
                self.uses_sort = True
                self.uses_set = True
                el_mtype = set_t
                sub[stmt.item_var] = el_mtype  # type: ignore[assignment]
                el_go = _go_type(el_mtype)
                lines = [f"{pad}{{"]
                if not isinstance(col_expr, VarRefExpr):
                    lines.append(f"{pad}    _meme_col := {self.gen_expr(col_expr, scope)}")
                lines.extend([
                    f"{pad}    _meme_items := make([]{el_go}, 0, len({col_ident}))",
                    f"{pad}    for _it := range {col_ident} {{",
                    f"{pad}        _meme_items = append(_meme_items, _it)",
                    f"{pad}    }}",
                ])
                if el_mtype == "Bool":
                    lines.append(
                        f"{pad}    sort.SliceStable(_meme_items, func(i, j int) bool {{ return !_meme_items[i] && _meme_items[j] }})"
                    )
                elif el_mtype in ("Int", "Float", "String"):
                    lines.append(
                        f"{pad}    sort.SliceStable(_meme_items, func(i, j int) bool {{ return _meme_items[i] < _meme_items[j] }})"
                    )
                elif el_mtype in self.records:
                    lines.append(
                        f"{pad}    sort.SliceStable(_meme_items, func(i, j int) bool {{ return _meme_less_{_go_ident(el_mtype)}(_meme_items[i], _meme_items[j]) }})"
                    )
                else:
                    self.uses_meme_fmt = True
                    lines.append(
                        f"{pad}    sort.SliceStable(_meme_items, func(i, j int) bool {{ return _meme_fmt(_meme_items[i]) < _meme_fmt(_meme_items[j]) }})"
                    )
                if stmt.index_var is not None:
                    sub[stmt.index_var] = "Int"
                    idx_ident = _go_ident(stmt.index_var)
                    lines.append(f"{pad}    for _meme_idx, {item_ident} := range _meme_items {{")
                    lines.append(f"{pad}        _ = {item_ident}")
                    lines.append(f"{pad}        {idx_ident} := int64(_meme_idx)")
                    lines.append(f"{pad}        _ = {idx_ident}")
                else:
                    lines.append(f"{pad}    for _, {item_ident} := range _meme_items {{")
                    lines.append(f"{pad}        _ = {item_ident}")
                for ch in stmt.body:
                    lines.extend(self.gen_stmt(ch, sub, indent + 2))
                lines.append(f"{pad}    }}")
                lines.append(f"{pad}}}")
                return lines
            else:
                elem_t = col_t[5:-1] if col_t.startswith("List<") else "Int"
                sub[stmt.item_var] = elem_t  # type: ignore[assignment]
                if isinstance(col_expr, VarRefExpr):
                    if stmt.index_var is not None:
                        sub[stmt.index_var] = "Int"
                        idx_ident = _go_ident(stmt.index_var)
                        lines = [
                            f"{pad}for _meme_idx, {item_ident} := range {col_ident} {{",
                            f"{pad}    _ = {item_ident}",
                            f"{pad}    {idx_ident} := int64(_meme_idx)",
                            f"{pad}    _ = {idx_ident}",
                        ]
                    else:
                        lines = [
                            f"{pad}for _, {item_ident} := range {col_ident} {{",
                            f"{pad}    _ = {item_ident}",
                        ]
                    if elem_t == "FloatBuffer":
                        self.uses_fbuf = True
                        lines.append(f"{pad}    {item_ident} = _meme_fbuf_copy({item_ident})")
                    elif elem_t == "Bytes":
                        lines.append(f"{pad}    {item_ident} = append([]byte(nil), {item_ident}...)")
                    for ch in stmt.body:
                        lines.extend(self.gen_stmt(ch, sub, indent + 1))
                    lines.append(f"{pad}}}")
                    return lines
                else:
                    lines = [
                        f"{pad}{{",
                        f"{pad}    _meme_col := {self.gen_expr(col_expr, scope)}",
                    ]
                    if stmt.index_var is not None:
                        sub[stmt.index_var] = "Int"
                        idx_ident = _go_ident(stmt.index_var)
                        lines.append(
                            f"{pad}    for _meme_idx, {item_ident} := range _meme_col {{"
                        )
                        lines.append(f"{pad}        _ = {item_ident}")
                        lines.append(f"{pad}        {idx_ident} := int64(_meme_idx)")
                        lines.append(f"{pad}        _ = {idx_ident}")
                    else:
                        lines.append(f"{pad}    for _, {item_ident} := range _meme_col {{")
                        lines.append(f"{pad}        _ = {item_ident}")
                    if elem_t == "FloatBuffer":
                        self.uses_fbuf = True
                        lines.append(f"{pad}        {item_ident} = _meme_fbuf_copy({item_ident})")
                    elif elem_t == "Bytes":
                        lines.append(f"{pad}        {item_ident} = append([]byte(nil), {item_ident}...)")
                    for ch in stmt.body:
                        lines.extend(self.gen_stmt(ch, sub, indent + 2))
                    lines.append(f"{pad}    }}")
                    lines.append(f"{pad}}}")
                    return lines
                return lines

        if isinstance(stmt, ForRangeStmt):
            sub = dict(scope)
            sub[stmt.loop_var] = "Int"
            loop_ident = _go_ident(stmt.loop_var)
            s = self.gen_expr(stmt.start, scope)
            e = self.gen_expr(stmt.end, scope)
            lines = [
                f"{pad}for {loop_ident}, _end := {s}, {e}; {loop_ident} <= _end; {loop_ident}++ {{",
                f"{pad}    _ = {loop_ident}",
            ]
            for ch in stmt.body:
                lines.extend(self.gen_stmt(ch, sub, indent + 1))
            lines.append(f"{pad}}}")
            return lines

        if isinstance(stmt, WhileStmt):
            lines = [f"{pad}for {self.gen_expr(stmt.condition, scope)} {{"]
            sub = dict(scope)
            for ch in stmt.body:
                lines.extend(self.gen_stmt(ch, sub, indent + 1))
            lines.append(f"{pad}}}")
            return lines

        if isinstance(stmt, BreakStmt):
            return [f"{pad}break"]

        if isinstance(stmt, ContinueStmt):
            return [f"{pad}continue"]

        if isinstance(stmt, ReturnStmt):
            if stmt.value is None:
                return [f"{pad}return"]
            return [f"{pad}return {self.gen_expr(stmt.value, scope)}"]

        if isinstance(stmt, RecordDefStmt):
            return []

        if isinstance(stmt, RecordSetFieldStmt):
            r_type = scope.get(stmt.target, "")
            f_type = self.records.get(r_type, {}).get(stmt.field_name)
            return [
                f"{pad}{_go_ident(stmt.target)}.{_go_ident(stmt.field_name)} = {self._copy_bytes_expr(stmt.value, scope, f_type)}"
            ]

        if isinstance(stmt, MapSetStmt):
            tgt_t = scope.get(stmt.target, "")
            v_t = tgt_t.split(",", 1)[1].strip()[:-1] if tgt_t.startswith("Map<") and "," in tgt_t else None
            return [
                f"{pad}{_go_ident(stmt.target)}[{self.gen_expr(stmt.key, scope)}] = {self._copy_bytes_expr(stmt.value, scope, v_t)}"
            ]

        if isinstance(stmt, SetAddStmt):
            self.uses_set = True
            return [
                f"{pad}{_go_ident(stmt.target)}[{self.gen_expr(stmt.value, scope)}] = true"
            ]

        if isinstance(stmt, SetRemoveStmt):
            self.uses_set = True
            return [
                f"{pad}delete({_go_ident(stmt.target)}, {self.gen_expr(stmt.value, scope)})"
            ]

        if isinstance(stmt, WriteFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_write_file({self.gen_expr(stmt.filepath, scope)}, {self.gen_expr(stmt.content, scope)})"
            ]

        if isinstance(stmt, WriteFileBytesStmt):
            self.uses_file_io = True
            self.uses_bytes_helpers = True
            self.uses_fmt = True
            self.uses_os = True
            self.uses_strings = True
            self.uses_syscall = True
            return [
                f"{pad}_meme_write_file_bytes({self.gen_expr(stmt.filepath, scope)}, {self.gen_expr(stmt.data, scope)})"
            ]

        if isinstance(stmt, FillFloatBufferStmt):
            self.uses_fbuf = True
            return [
                f"{pad}_meme_fbuf_fill({_go_ident(stmt.target)}, {self.gen_expr(stmt.value, scope)})"
            ]

        if isinstance(stmt, WriteJsonStmt):
            self.uses_file_io = True
            self.uses_json_write = True
            self.uses_format_float = True
            tgt_t = self.infer_type(stmt.target, scope)
            fp = self.gen_expr(stmt.filepath, scope)
            tgt = self.gen_expr(stmt.target, scope)
            if tgt_t in self.records:
                self.json_records_write.add(tgt_t)
                return [f"{pad}_meme_write_file({fp}, _meme_serialize_json_record_{_go_ident(tgt_t)}({tgt}))"]
            elif tgt_t.startswith("List<") and tgt_t.endswith(">"):
                r_name = tgt_t[5:-1]
                self.json_records_write.add(r_name)
                return [f"{pad}_meme_write_file({fp}, _meme_serialize_json_records_{_go_ident(r_name)}({tgt}))"]

        if isinstance(stmt, AppendFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_append_file({self.gen_expr(stmt.filepath, scope)}, {self.gen_expr(stmt.content, scope)})"
            ]

        if isinstance(stmt, CopyFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_copy_file({self.gen_expr(stmt.src, scope)}, {self.gen_expr(stmt.dst, scope)})"
            ]

        if isinstance(stmt, MoveFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_move_file({self.gen_expr(stmt.src, scope)}, {self.gen_expr(stmt.dst, scope)})"
            ]

        if isinstance(stmt, RenameFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_rename_file({self.gen_expr(stmt.path, scope)}, {self.gen_expr(stmt.new_name, scope)})"
            ]

        if isinstance(stmt, DeleteFileStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_delete_file({self.gen_expr(stmt.path, scope)})"
            ]

        if isinstance(stmt, CreateDirectoryStmt):
            self.uses_file_io = True
            return [
                f"{pad}_meme_create_directory({self.gen_expr(stmt.path, scope)})"
            ]

        if isinstance(stmt, ChangeDirStmt):
            self.uses_change_dir = True
            return [
                f"{pad}_meme_change_dir({self.gen_expr(stmt.path, scope)})"
            ]

        if isinstance(stmt, SetEnvVarStmt):
            self.uses_set_env_var = True
            return [
                f"{pad}_meme_set_env_var({self.gen_expr(stmt.var_name, scope)}, {self.gen_expr(stmt.value, scope)})"
            ]

        if isinstance(stmt, ImportStmt):
            return []

        if isinstance(stmt, TestBlockStmt):
            return []

        if isinstance(stmt, CallStmt):
            args = ", ".join(self._copy_bytes_expr(a, scope) for a in stmt.args)
            return [f"{pad}{_go_ident(stmt.func_name)}({args})"]

        raise TypeError(f"Unsupported statement inside block: {type(stmt)!r}")

    def gen_func(self, fn: FuncDefStmt) -> list[str]:
        self.func_returns[fn.name] = fn.return_type
        params_str = ", ".join(f"{_go_ident(p.name)} {_go_type(p.param_type)}" for p in fn.params)
        ret_type_str = f" {_go_type(fn.return_type)}" if fn.return_type != "Void" else ""
        fn_scope = {p.name: p.param_type for p in fn.params}
        lines = [f"func {_go_ident(fn.name)}({params_str}){ret_type_str} {{"]
        for p in fn.params:
            lines.append(f"    _ = {_go_ident(p.name)}")
            p_id = _go_ident(p.name)
            if p.param_type.startswith("List<"):
                lines.append(f"    {p_id} = append({_go_type(p.param_type)}(nil), {p_id}...)")
            elif p.param_type.startswith("Set<"):
                self.uses_set = True
                self.uses_set_copy = True
                lines.append(f"    {p_id} = _meme_copy_set({p_id})")
            elif p.param_type.startswith("Map<"):
                self.uses_map_copy = True
                lines.append(f"    {p_id} = _meme_copy_map({p_id})")
            elif p.param_type == "Bytes":
                lines.append(f"    {p_id} = append([]byte(nil), {p_id}...)")
            elif p.param_type == "FloatBuffer":
                self.uses_fbuf = True
                lines.append(f"    {p_id} = _meme_fbuf_copy({p_id})")
        for ch in fn.body:
            lines.extend(self.gen_stmt(ch, fn_scope, indent=1))
        if fn.return_type != "Void" and not (fn.body and isinstance(fn.body[-1], ReturnStmt)):
            lines.append('    panic("unreachable")')
        lines.append("}")
        return lines


def _go_json_decode_val(raw_var: str, ftype: str, indent: str) -> tuple[str, list[str]]:
    if ftype == "Int":
        temp_val = f"_v_{abs(hash(ftype + raw_var)) % 1000000}"
        code = [
            f"{indent}f_val, ok := {raw_var}.(float64)",
            f"{indent}if !ok || f_val != float64(int64(f_val)) {{ return nil }}",
            f"{indent}{temp_val} := int64(f_val)",
        ]
        return temp_val, code
    if ftype == "Float":
        temp_val = f"_v_{abs(hash(ftype + raw_var)) % 1000000}"
        code = [
            f"{indent}f_val, ok := {raw_var}.(float64)",
            f"{indent}if !ok {{ return nil }}",
            f"{indent}{temp_val} := f_val",
        ]
        return temp_val, code
    if ftype == "String":
        temp_val = f"_v_{abs(hash(ftype + raw_var)) % 1000000}"
        code = [
            f"{indent}s_val, ok := {raw_var}.(string)",
            f"{indent}if !ok {{ return nil }}",
            f"{indent}{temp_val} := s_val",
        ]
        return temp_val, code
    if ftype == "Bool":
        temp_val = f"_v_{abs(hash(ftype + raw_var)) % 1000000}"
        code = [
            f"{indent}b_val, ok := {raw_var}.(bool)",
            f"{indent}if !ok {{ return nil }}",
            f"{indent}{temp_val} := b_val",
        ]
        return temp_val, code
    if ftype.startswith("Optional<") and ftype.endswith(">"):
        inner = ftype[9:-1]
        temp_opt = f"_opt_{abs(hash(ftype + raw_var)) % 1000000}"
        inner_val, inner_code = _go_json_decode_val(raw_var, inner, indent + "    ")
        code = [
            f"{indent}var {temp_opt} *{_go_type(inner)}",
            f"{indent}if {raw_var} != nil {{",
            *inner_code,
            f"{indent}    _tmp := {inner_val}",
            f"{indent}    {temp_opt} = &_tmp",
            f"{indent}}}",
        ]
        return temp_opt, code
    if ftype.startswith("List<") and ftype.endswith(">"):
        el_t = ftype[5:-1]
        temp_list = f"_l_{abs(hash(ftype + raw_var)) % 1000000}"
        temp_it = f"_it_{abs(hash(ftype + raw_var)) % 1000000}"
        el_val, el_code = _go_json_decode_val(temp_it, el_t, indent + "    ")
        code = [
            f"{indent}arr, ok := {raw_var}.([]any)",
            f"{indent}if !ok {{ return nil }}",
            f"{indent}var {temp_list} []{_go_type(el_t)}",
            f"{indent}for _, {temp_it} := range arr {{",
            *el_code,
            f"{indent}    {temp_list} = append({temp_list}, {el_val})",
            f"{indent}}}",
        ]
        return temp_list, code
    if ftype.startswith("Set<") and ftype.endswith(">"):
        el_t = ftype[4:-1]
        temp_set = f"_s_{abs(hash(ftype + raw_var)) % 1000000}"
        temp_it = f"_it_{abs(hash(ftype + raw_var)) % 1000000}"
        el_val, el_code = _go_json_decode_val(temp_it, el_t, indent + "    ")
        code = [
            f"{indent}arr, ok := {raw_var}.([]any)",
            f"{indent}if !ok {{ return nil }}",
            f"{indent}{temp_set} := make(_MemeSet[{_go_type(el_t)}])",
            f"{indent}for _, {temp_it} := range arr {{",
            *el_code,
            f"{indent}    {temp_set}[{el_val}] = true",
            f"{indent}}}",
        ]
        return temp_set, code
    if ftype.startswith("Map<") and ftype.endswith(">"):
        mt = _map_types_of(ftype)
        assert mt is not None
        k_t, v_t = mt
        temp_map = f"_m_{abs(hash(ftype + raw_var)) % 1000000}"
        temp_k = f"_k_{abs(hash(ftype + raw_var)) % 1000000}"
        temp_v = f"_v_{abs(hash(ftype + raw_var)) % 1000000}"
        v_val, v_code = _go_json_decode_val(temp_v, v_t, indent + "    ")
        code = [
            f"{indent}obj, ok := {raw_var}.(map[string]any)",
            f"{indent}if !ok {{ return nil }}",
            f"{indent}{temp_map} := make(map[{_go_type(k_t)}]{_go_type(v_t)})",
            f"{indent}for {temp_k}, {temp_v} := range obj {{",
        ]
        if k_t == "Int":
            temp_pk = f"_pk_{abs(hash(ftype + raw_var)) % 1000000}"
            code.extend([
                f"{indent}    {temp_pk}, err := strconv.ParseInt({temp_k}, 10, 64)",
                f"{indent}    if err != nil {{ return nil }}",
            ])
            key_access = temp_pk
        else:
            key_access = temp_k
        code.extend(v_code)
        code.append(f"{indent}    {temp_map}[{key_access}] = {v_val}")
        code.append(f"{indent}}}")
        return temp_map, code
    r_ident = _go_ident(ftype)
    temp_rec = f"_rec_{abs(hash(ftype + raw_var)) % 1000000}"
    code = [
        f"{indent}{temp_rec}_ptr := _meme_parse_record_{r_ident}({raw_var})",
        f"{indent}if {temp_rec}_ptr == nil {{ return nil }}",
        f"{indent}{temp_rec} := *{temp_rec}_ptr",
    ]
    return temp_rec, code


def _go_json_serialize_val(val_expr: str, ftype: str) -> str:
    if ftype == "Int":
        return f"strconv.FormatInt({val_expr}, 10)"
    if ftype == "Float":
        return f"_meme_format_json_float({val_expr})"
    if ftype == "String":
        return f"_meme_escape_json_str({val_expr})"
    if ftype == "Bool":
        return f"func() string {{ if {val_expr} {{ return \"true\" }}; return \"false\" }}()"
    if ftype.startswith("Optional<") and ftype.endswith(">"):
        inner = ftype[9:-1]
        inner_code = _go_json_serialize_val(f"*{val_expr}", inner)
        return f"func() string {{ if {val_expr} == nil {{ return \"null\" }}; return {inner_code} }}()"
    if ftype.startswith("List<") and ftype.endswith(">"):
        el_t = ftype[5:-1]
        el_code = _go_json_serialize_val("it", el_t)
        return (
            f"func() string {{ var parts []string;"
            f" for _, it := range {val_expr} {{ parts = append(parts, {el_code}) }};"
            f' return "[" + strings.Join(parts, ",") + "]" }}()'
        )
    if ftype.startswith("Set<") and ftype.endswith(">"):
        el_t = ftype[4:-1]
        el_code = _go_json_serialize_val("it", el_t)
        if el_t == "Bool":
            sort_less = "!items[i] && items[j]"
        elif el_t in ("Int", "Float", "String"):
            sort_less = "items[i] < items[j]"
        else:
            sort_less = f"_meme_less_{_go_ident(el_t)}(items[i], items[j])"
        return (
            f"func() string {{ var items []{_go_type(el_t)};"
            f" for it := range {val_expr} {{ items = append(items, it) }};"
            f" sort.SliceStable(items, func(i, j int) bool {{ return {sort_less} }});"
            f" var parts []string;"
            f" for _, it := range items {{ parts = append(parts, {el_code}) }};"
            f' return "[" + strings.Join(parts, ",") + "]" }}()'
        )
    if ftype.startswith("Map<") and ftype.endswith(">"):
        mt = _map_types_of(ftype)
        assert mt is not None
        k_t, v_t = mt
        k_fmt = "strconv.FormatInt(k, 10)" if k_t == "Int" else "k"
        v_code = _go_json_serialize_val(f"({val_expr})[k]", v_t)
        return (
            f"func() string {{ var keys []{_go_type(k_t)};"
            f" for k := range {val_expr} {{ keys = append(keys, k) }};"
            f" sort.SliceStable(keys, func(i, j int) bool {{ return keys[i] < keys[j] }});"
            f" var parts []string;"
            f' for _, k := range keys {{ parts = append(parts, _meme_escape_json_str({k_fmt}) + ":" + {v_code}) }};'
            f' return "{{" + strings.Join(parts, ",") + "}}" }}()'
        )
    r_ident = _go_ident(ftype)
    return f"_meme_serialize_json_record_{r_ident}({val_expr})"


def _emit_go_json_record_reader(r_name: str, fields: dict[str, MemeType]) -> list[str]:
    ident = _go_ident(r_name)
    lines = [
        f"func _meme_parse_record_{ident}(raw any) *{ident} {{",
        "    m, ok := raw.(map[string]any)",
        "    if !ok || m == nil {",
        "        return nil",
        "    }",
        f"    var res {ident}",
    ]
    for fname, ftype in fields.items():
        validate_ident(fname)
        fn_str = json.dumps(fname)
        f_ident = _go_ident(fname)
        if ftype.startswith("Optional<"):
            lines.append(f"    if v_raw, exists := m[{fn_str}]; exists && v_raw != nil {{")
            dec_val, dec_code = _go_json_decode_val("v_raw", ftype[9:-1], "        ")
            lines.extend(dec_code)
            lines.append(f"        _tmp := {dec_val}")
            lines.append(f"        res.{f_ident} = &_tmp")
            lines.append("    }")
        else:
            lines.append(f"    if v_raw, exists := m[{fn_str}]; !exists || v_raw == nil {{")
            lines.append("        return nil")
            lines.append("    } else {")
            dec_val, dec_code = _go_json_decode_val("v_raw", ftype, "        ")
            lines.extend(dec_code)
            lines.append(f"        res.{f_ident} = {dec_val}")
            lines.append("    }")

    lines.append("    return &res")
    lines.append("}")
    lines.append("")
    lines.extend([
        f"func _meme_read_json_record_{ident}(path string) *{ident} {{",
        "    data, err := os.ReadFile(_meme_resolve_path(path))",
        "    if err != nil {",
        "        return nil",
        "    }",
        "    var raw any",
        "    if err := json.Unmarshal(data, &raw); err != nil {",
        "        return nil",
        "    }",
        f"    return _meme_parse_record_{ident}(raw)",
        "}",
        "",
        f"func _meme_read_json_records_{ident}(path string) *[]{ident} {{",
        "    data, err := os.ReadFile(_meme_resolve_path(path))",
        "    if err != nil {",
        "        return nil",
        "    }",
        "    var raw any",
        "    if err := json.Unmarshal(data, &raw); err != nil {",
        "        return nil",
        "    }",
        "    arr, ok := raw.([]any)",
        "    if !ok {",
        "        return nil",
        "    }",
        f"    var list []{ident}",
        "    for _, item := range arr {",
        f"        r := _meme_parse_record_{ident}(item)",
        "        if r == nil {",
        "            return nil",
        "        }",
        "        list = append(list, *r)",
        "    }",
        "    return &list",
        "}",
        "",
    ])
    return lines


def _emit_go_json_record_writer(r_name: str, fields: dict[str, MemeType]) -> list[str]:
    ident = _go_ident(r_name)
    lines = [
        f"func _meme_serialize_json_record_{ident}(rec {ident}) string {{",
        "    var parts []string",
    ]
    for fname, ftype in fields.items():
        k_str = json.dumps(fname) + ":"
        f_ident = _go_ident(fname)
        val_code = _go_json_serialize_val(f"rec.{f_ident}", ftype)
        lines.append(f"    parts = append(parts, {json.dumps(k_str)} + {val_code})")
    lines.extend([
        "    return \"{\" + strings.Join(parts, \",\") + \"}\"",
        "}",
        "",
        f"func _meme_serialize_json_records_{ident}(recs []{ident}) string {{",
        "    var parts []string",
        "    for _, r := range recs {",
        f"        parts = append(parts, _meme_serialize_json_record_{ident}(r))",
        "    }",
        "    return \"[\" + strings.Join(parts, \",\") + \"]\"",
        "}",
        "",
    ])
    return lines


def _stmts_use_raw_mode(stmts: list[IRStatement]) -> bool:
    for s in stmts:
        if isinstance(s, (EnterRawModeStmt, ExitRawModeStmt)):
            return True
        if any(_stmts_use_raw_mode(body) for body in iter_stmt_bodies(s)):
            return True
    return False


def generate_go(ir: ProgramIR) -> str:
    gen = _GoGen()
    gen.has_raw_mode = _stmts_use_raw_mode([*ir.imported_definitions, *ir.statements])
    records: list[RecordDefStmt] = []
    funcs: list[FuncDefStmt] = []
    test_blocks: list[TestBlockStmt] = []
    main_stmts: list[IRStatement] = []

    for stmt in [*used_builtin_records(ir), *ir.imported_definitions, *ir.statements]:
        if isinstance(stmt, RecordDefStmt):
            gen.records[stmt.name] = {f.name: f.field_type for f in stmt.fields}
            records.append(stmt)
        elif isinstance(stmt, FuncDefStmt):
            gen.func_returns[stmt.name] = stmt.return_type
            funcs.append(stmt)
        elif isinstance(stmt, ImportStmt):
            continue
        elif isinstance(stmt, TestBlockStmt):
            test_blocks.append(stmt)
        else:
            main_stmts.append(stmt)

    # Pre-scan records for types and fmt
    if records:
        gen.uses_meme_fmt = True

    record_blocks: list[str] = []
    for r in records:
        r_name = _go_ident(r.name)
        record_blocks.append(f"type {r_name} struct {{")
        for f in r.fields:
            record_blocks.append(f"    {_go_ident(f.name)} {_go_type(f.field_type)}")
        record_blocks.append("}")
        record_blocks.append(f"func (r {r_name}) memeFmt() string {{")
        if not r.fields:
            record_blocks.append(f"    return {_escape_go_str(f'{r.name}()')}")
        else:
            gen.uses_fmt = True
            f_fmts = ", ".join(
                f'{_escape_go_str(f"{f.name}=")} + _meme_fmt(r.{_go_ident(f.name)})' for f in r.fields
            )
            record_blocks.append(f"    _parts := []string{{{f_fmts}}}")
            record_blocks.append(f'    return {_escape_go_str(f"{r.name}(")} + strings.Join(_parts, ", ") + ")"')
            gen.uses_strings = True
        record_blocks.append("}")
        record_blocks.append(f"func _meme_less_{r_name}(a, b {r_name}) bool {{")
        for f in r.fields:
            f_id = _go_ident(f.name)
            if f.field_type == "Bool":
                record_blocks.append(f"    if a.{f_id} != b.{f_id} {{ return !a.{f_id} && b.{f_id} }}")
            elif f.field_type in ("Int", "Float", "String"):
                record_blocks.append(f"    if a.{f_id} != b.{f_id} {{ return a.{f_id} < b.{f_id} }}")
            elif f.field_type in gen.records:
                gen.uses_reflect = True
                record_blocks.append(
                    f"    if !reflect.DeepEqual(a.{f_id}, b.{f_id}) {{ return _meme_less_{_go_ident(f.field_type)}(a.{f_id}, b.{f_id}) }}"
                )
        record_blocks.append("    return false")
        record_blocks.append("}")
        record_blocks.append("")

    fn_blocks: list[str] = []
    for fn in funcs:
        fn_blocks.extend(gen.gen_func(fn))
        fn_blocks.append("")

    main_scope: dict[str, MemeType] = {}
    main_lines: list[str] = []
    if test_blocks:
        gen.uses_os = True
        gen.uses_fmt = True
        main_lines.append("    if len(os.Args) > 2 && os.Args[1] == \"--meme-test\" {")
        main_lines.append("        switch os.Args[2] {")
        for tb in test_blocks:
            main_lines.append(f"        case {_escape_go_str(tb.name)}:")
            tb_scope = dict(main_scope)
            for s in tb.body:
                main_lines.extend(gen.gen_stmt(s, tb_scope, indent=3))
            main_lines.append("            return")
        main_lines.append("        default:")
        main_lines.append("            fmt.Fprintf(os.Stderr, \"Unknown test block: %s\\n\", os.Args[2])")
        main_lines.append(f"            {gen.exit_fn}(1)")
        main_lines.append("        }")
        main_lines.append("    }")
    for stmt in main_stmts:
        main_lines.extend(gen.gen_stmt(stmt, main_scope, indent=1))

    # Determine imports and helpers
    helpers: list[str] = ["type _MemeFloatBuffer []float64"]

    if gen.uses_meme_fmt:
        gen.uses_fmt = True
        gen.uses_math = True
        gen.uses_reflect = True
        gen.uses_sort = True
        gen.uses_strconv = True
        gen.uses_strings = True
        helpers.extend(
            [
                "func _meme_fmt(val any) string {",
                "    if val == nil {",
                '        return "None"',
                "    }",
                "    valVal := reflect.ValueOf(val)",
                "    if valVal.Kind() == reflect.Pointer {",
                "        if valVal.IsNil() {",
                '            return "None"',
                "        }",
                "        return _meme_fmt(valVal.Elem().Interface())",
                "    }",
                "    switch v := val.(type) {",
                "    case bool:",
                "        if v {",
                '            return "true"',
                "        }",
                '        return "false"',
                "    case int64:",
                "        return strconv.FormatInt(v, 10)",
                "    case int:",
                "        return strconv.Itoa(v)",
                "    case float64:",
                "        if _meme_math.IsNaN(v) {",
                '            return "NaN"',
                "        }",
                "        if _meme_math.IsInf(v, 1) {",
                '            return "inf"',
                "        }",
                "        if _meme_math.IsInf(v, -1) {",
                '            return "-inf"',
                "        }",
                "        if _meme_math.Trunc(v) == v && v >= -9007199254740992.0 && v <= 9007199254740992.0 {",
                "            return strconv.FormatInt(int64(v), 10)",
                "        }",
                "        return strconv.FormatFloat(v, 'g', -1, 64)",
                "    case string:",
                "        return v",
                "    case []byte:",
                '        return "Bytes(" + strconv.Itoa(len(v)) + ")"',
                "    case _MemeFloatBuffer:",
                '        return "FloatBuffer(" + strconv.Itoa(len(v)) + ")"',
                "    case interface{ memeFmt() string }:",
                "        return v.memeFmt()",
                "    }",
                "    switch valVal.Kind() {",
                "    case reflect.Slice:",
                "        n := valVal.Len()",
                "        parts := make([]string, n)",
                "        for i := 0; i < n; i++ {",
                "            parts[i] = _meme_fmt(valVal.Index(i).Interface())",
                "        }",
                '        return "[" + strings.Join(parts, ", ") + "]"',
                "    case reflect.Map:",
                "        keys := valVal.MapKeys()",
                "        type entry struct{ kStr, vStr string }",
                "        entries := make([]entry, len(keys))",
                "        for i, k := range keys {",
                "            entries[i] = entry{_meme_fmt(k.Interface()), _meme_fmt(valVal.MapIndex(k).Interface())}",
                "        }",
                "        sort.SliceStable(entries, func(i, j int) bool {",
                "            return entries[i].kStr < entries[j].kStr",
                "        })",
                "        parts := make([]string, len(entries))",
                "        for i, e := range entries {",
                '            parts[i] = e.kStr + ": " + e.vStr',
                "        }",
                '        return "{" + strings.Join(parts, ", ") + "}"',
                "    default:",
                "        return fmt.Sprint(val)",
                "    }",
                "}",
                "",
            ]
        )

    if gen.uses_int_div:
        helpers.extend(
            [
                "func _meme_int_div(a int64, b int64) int64 {",
                "    return a / b",
                "}",
                "",
            ]
        )

    if gen.uses_int_mod:
        helpers.extend(
            [
                "func _meme_int_mod(a int64, b int64) int64 {",
                "    return a % b",
                "}",
                "",
            ]
        )

    if gen.uses_random_helpers:
        gen.uses_fmt = True
        gen.uses_math = True
        gen.uses_os = True
        helpers.extend(
            [
                "var _memeRngState uint64 = 88172645463325252",
                "",
                "func _meme_seed_random(seed int64) {",
                "    _memeRngState = uint64(seed)",
                "}",
                "",
                "func _meme_rand64() uint64 {",
                "    _memeRngState += 0x9E3779B97F4A7C15",
                "    z := _memeRngState",
                "    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9",
                "    z = (z ^ (z >> 27)) * 0x94D049BB133111EB",
                "    return z ^ (z >> 31)",
                "}",
                "",
                "func _meme_rand_float() float64 {",
                "    return float64(_meme_rand64()>>11) * (1.0 / 9007199254740992.0)",
                "}",
                "",
                "func _meme_rand_float_range(lo float64, hi float64) float64 {",
                "    if _meme_math.IsNaN(lo) || _meme_math.IsInf(lo, 0) || _meme_math.IsNaN(hi) || _meme_math.IsInf(hi, 0) || lo > hi || _meme_math.IsNaN(hi-lo) || _meme_math.IsInf(hi-lo, 0) {",
                "        fmt.Fprintln(os.Stderr, \"Error: random float range invalid\")",
                f"        {gen.exit_fn}(1)",
                "    }",
                "    r := _meme_rand_float()",
                "    if lo == hi {",
                "        return lo",
                "    }",
                "    v := lo + r*(hi-lo)",
                "    if v >= hi {",
                "        v = _meme_math.Nextafter(hi, lo)",
                "    }",
                "    return v",
                "}",
                "",
                "func _meme_rand_int(lo int64, hi int64) int64 {",
                "    if hi < lo {",
                "        fmt.Fprintln(os.Stderr, \"Error: random integer range invalid\")",
                f"        {gen.exit_fn}(1)",
                "    }",
                "    if hi == lo {",
                "        return lo",
                "    }",
                "    diff := uint64(hi) - uint64(lo)",
                "    if diff == ^uint64(0) {",
                "        return int64(_meme_rand64())",
                "    }",
                "    rng := diff + 1",
                "    threshold := (0 - rng) % rng",
                "    for {",
                "        r := _meme_rand64()",
                "        if r >= threshold {",
                "            return int64(uint64(lo) + (r % rng))",
                "        }",
                "    }",
                "}",
                "",
                "func _meme_rand_list(count int64, lo int64, hi int64) []int64 {",
                "    if count <= 0 {",
                "        return []int64{}",
                "    }",
                "    out := make([]int64, count)",
                "    for i := int64(0); i < count; i++ {",
                "        out[i] = _meme_rand_int(lo, hi)",
                "    }",
                "    return out",
                "}",
                "",
            ]
        )

    if gen.uses_csprng_helpers:
        gen.uses_crypto_rand = True
        gen.uses_encoding_hex = True
        gen.uses_fmt = True
        gen.uses_os = True
        helpers.extend(
            [
                "func _meme_os_random_bytes(buf []byte) {",
                "    if len(buf) == 0 {",
                "        return",
                "    }",
                "    if _, err := rand.Read(buf); err != nil {",
                "        fmt.Fprintln(os.Stderr, \"Error: failed to read OS random bytes\")",
                f"        {gen.exit_fn}(1)",
                "    }",
                "}",
                "",
                "func _meme_secure_random_hex(nBytes int64) string {",
                "    if nBytes < 0 || nBytes > 1048576 {",
                "        fmt.Fprintln(os.Stderr, \"Error: secure random byte count out of range (0..1048576)\")",
                f"        {gen.exit_fn}(1)",
                "    }",
                "    if nBytes == 0 {",
                "        return \"\"",
                "    }",
                "    buf := make([]byte, nBytes)",
                "    _meme_os_random_bytes(buf)",
                "    return hex.EncodeToString(buf)",
                "}",
                "",
                "func _meme_csprng_u64() uint64 {",
                "    var b [8]byte",
                "    _meme_os_random_bytes(b[:])",
                "    var v uint64",
                "    for i := 0; i < 8; i++ {",
                "        v |= uint64(b[i]) << uint(i*8)",
                "    }",
                "    return v",
                "}",
                "",
                "func _meme_secure_random_int(lo int64, hi int64) int64 {",
                "    if hi < lo {",
                "        fmt.Fprintln(os.Stderr, \"Error: secure random range invalid\")",
                f"        {gen.exit_fn}(1)",
                "    }",
                "    if hi == lo {",
                "        return lo",
                "    }",
                "    diff := uint64(hi) - uint64(lo)",
                "    if diff == ^uint64(0) {",
                "        return int64(_meme_csprng_u64())",
                "    }",
                "    rng := diff + 1",
                "    threshold := (0 - rng) % rng",
                "    for {",
                "        r := _meme_csprng_u64()",
                "        if r >= threshold {",
                "            return int64(uint64(lo) + (r % rng))",
                "        }",
                "    }",
                "}",
                "",
                "func _meme_random_uuid() string {",
                "    var b [16]byte",
                "    _meme_os_random_bytes(b[:])",
                "    b[6] = (b[6] & 0x0f) | 0x40",
                "    b[8] = (b[8] & 0x3f) | 0x80",
                "    return fmt.Sprintf(\"%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x\",",
                "        b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7],",
                "        b[8], b[9], b[10], b[11], b[12], b[13], b[14], b[15])",
                "}",
                "",
            ]
        )

    if gen.uses_argv_helpers:
        gen.uses_fmt = True
        gen.uses_os = True
        helpers.extend(
            [
                "func _meme_arg_at(idx int64) string {",
                "    if idx < 0 || idx >= int64(len(os.Args)) {",
                '        fmt.Printf("Error: argument index %d out of range\\n", idx)',
                "        os.Exit(1)",
                "    }",
                "    return os.Args[idx]",
                "}",
                "",
            ]
        )

    if gen.uses_list_remove:
        gen.uses_fmt = True
        gen.uses_os = True
        gen.uses_slices = True
        helpers.extend(
            [
                "func _meme_list_remove[T any](s []T, idx int64) []T {",
                "    if idx < 0 || int(idx) >= len(s) {",
                '        fmt.Printf("Error: list index out of range\\n")',
                "        os.Exit(1)",
                "    }",
                "    return slices.Delete(s, int(idx), int(idx)+1)",
                "}",
                "",
                "func _meme_list_remove_last[T any](s []T) []T {",
                "    if len(s) == 0 {",
                '        fmt.Printf("Error: list index out of range\\n")',
                "        os.Exit(1)",
                "    }",
                "    return s[:len(s)-1]",
                "}",
                "",
            ]
        )

    if gen.uses_str_split:
        gen.uses_fmt = True
        gen.uses_os = True
        gen.uses_strings = True
        helpers.extend(
            [
                "func _meme_str_split(s string, sep string) []string {",
                '    if sep == "" {',
                '        fmt.Println("Error: empty separator in split")',
                "        os.Exit(1)",
                "    }",
                "    return strings.Split(s, sep)",
                "}",
                "",
            ]
        )

    if gen.uses_str_index_of:
        gen.uses_strings = True
        helpers.extend(
            [
                "func _meme_str_index_of(s string, sub string) int64 {",
                "    b := strings.Index(s, sub)",
                "    if b < 0 {",
                "        return -1",
                "    }",
                "    return int64(len([]rune(s[:b])))",
                "}",
                "",
            ]
        )

    if gen.uses_char_at:
        gen.uses_fmt = True
        gen.uses_os = True
        helpers.extend(
            [
                "func _meme_char_at(s string, idx int64) string {",
                "    runes := []rune(s)",
                "    if idx < 0 || idx >= int64(len(runes)) {",
                '        fmt.Printf("Error: string index %d out of range\\n", idx)',
                "        os.Exit(1)",
                "    }",
                "    return string(runes[idx])",
                "}",
                "",
            ]
        )

    if gen.uses_number_of:
        gen.uses_fmt = True
        gen.uses_os = True
        helpers.extend(
            [
                "func _meme_number_of(s string) int64 {",
                "    if len(s) == 0 {",
                '        fmt.Println("Error: empty string in number of")',
                "        os.Exit(1)",
                "    }",
                "    for _, r := range s {",
                "        return int64(r)",
                "    }",
                "    return 0",
                "}",
                "",
            ]
        )

    if gen.uses_character_of:
        gen.uses_fmt = True
        gen.uses_os = True
        helpers.extend(
            [
                "func _meme_character_of(cp int64) string {",
                "    if cp < 0 || cp > 0x10FFFF || (cp >= 0xD800 && cp <= 0xDFFF) {",
                '        fmt.Printf("Error: invalid codepoint %d\\n", cp)',
                "        os.Exit(1)",
                "    }",
                "    return string(rune(cp))",
                "}",
                "",
            ]
        )

    if gen.uses_str_slice:
        helpers.extend(
            [
                "func _meme_str_slice(s string, start int64, end int64) string {",
                "    if start < 0 {",
                "        start = 0",
                "    }",
                "    runes := []rune(s)",
                "    n := int64(len(runes))",
                "    if end <= start || start >= n {",
                '        return ""',
                "    }",
                "    if end > n {",
                "        end = n",
                "    }",
                "    return string(runes[start:end])",
                "}",
                "",
            ]
        )

    if gen.uses_input_helpers:
        gen.uses_fmt = True
        gen.uses_os = True
        gen.uses_strconv = True
        gen.uses_strings = True
        helpers.extend(
            [
                "func _meme_read_line(prompt string) string {",
                "    res := _meme_read_line_opt(prompt)",
                "    if res == nil {",
                '        return ""',
                "    }",
                "    return *res",
                "}",
                "",
                "func _meme_parse_int(s string) int64 {",
                "    v, err := strconv.ParseInt(strings.TrimSpace(s), 10, 64)",
                "    if err != nil {",
                '        fmt.Printf("Error parsing integer: %s\\n", s)',
                "        os.Exit(1)",
                "    }",
                "    return v",
                "}",
                "",
                "func _meme_parse_float(s string) float64 {",
                "    v, err := strconv.ParseFloat(strings.TrimSpace(s), 64)",
                "    if err != nil {",
                "        return 0.0",
                "    }",
                "    return v",
                "}",
                "",
            ]
        )

    if gen.uses_parse_int_or_else:
        gen.uses_strconv = True
        gen.uses_strings = True
        helpers.extend(
            [
                "func _meme_parse_int_or_else(s string, default_fn func() int64) int64 {",
                "    v, err := strconv.ParseInt(strings.TrimSpace(s), 10, 64)",
                "    if err != nil {",
                "        return default_fn()",
                "    }",
                "    return v",
                "}",
                "",
            ]
        )

    if gen.uses_is_digit:
        helpers.extend(
            [
                "func _meme_is_digit(s string) bool {",
                "    return len(s) == 1 && s[0] >= '0' && s[0] <= '9'",
                "}",
                "",
            ]
        )

    if gen.uses_is_letter:
        helpers.extend(
            [
                "func _meme_is_letter(s string) bool {",
                "    return len(s) == 1 && ((s[0] >= 'A' && s[0] <= 'Z') || (s[0] >= 'a' && s[0] <= 'z'))",
                "}",
                "",
            ]
        )

    if gen.uses_is_upper:
        helpers.extend(
            [
                "func _meme_is_upper(s string) bool {",
                "    return len(s) == 1 && s[0] >= 'A' && s[0] <= 'Z'",
                "}",
                "",
            ]
        )

    if gen.uses_is_lower:
        helpers.extend(
            [
                "func _meme_is_lower(s string) bool {",
                "    return len(s) == 1 && s[0] >= 'a' && s[0] <= 'z'",
                "}",
                "",
            ]
        )

    if gen.uses_format_float:
        helpers.extend(
            [
                "func _meme_format_float(v float64, n int64) string {",
                "    neg := v < 0.0",
                "    mag := _meme_math.Abs(v)",
                "    if n == 0 {",
                "        r := _meme_math.Floor(mag + 0.5)",
                "        if r == 0.0 { neg = false }",
                "        if neg {",
                "            return fmt.Sprintf(\"-%.0f\", r)",
                "        }",
                "        return fmt.Sprintf(\"%.0f\", r)",
                "    }",
                "    factor := _meme_math.Pow(10.0, float64(n))",
                "    roundedTotal := _meme_math.Floor(mag*factor + 0.5)",
                "    intPart := _meme_math.Floor(roundedTotal / factor)",
                "    fracPart := uint64(roundedTotal - intPart*factor + 0.5)",
                "    if intPart == 0.0 && fracPart == 0 {",
                "        neg = false",
                "    }",
                "    formatStr := fmt.Sprintf(\"%%.0f.%%0%dd\", n)",
                "    if neg {",
                "        formatStr = \"-\" + formatStr",
                "    }",
                "    return fmt.Sprintf(formatStr, intPart, fracPart)",
                "}",
                "",
            ]
        )

    if gen.uses_file_io or gen.uses_json_io or gen.uses_json_records:
        gen.uses_filepath = True
        gen.uses_os = True
        gen.uses_strings = True
        helpers.extend(
            [
                "func _meme_resolve_path(path string) string {",
                "    p := strings.TrimSpace(path)",
                "    if _, err := os.Stat(p); err == nil || filepath.IsAbs(p) {",
                "        return p",
                "    }",
                '    if sd := strings.TrimSpace(os.Getenv("MEME_SOURCE_DIR")); sd != "" {',
                "        cand := filepath.Join(sd, p)",
                "        if _, err := os.Stat(cand); err == nil {",
                "            return cand",
                "        }",
                "    }",
                "    return p",
                "}",
                "",
            ]
        )

    if gen.uses_file_io:
        gen.uses_crypto_rand = True
        gen.uses_encoding_hex = True
        gen.uses_errors = True
        gen.uses_fmt = True
        gen.uses_os = True
        gen.uses_sort = True
        gen.uses_strconv = True
        gen.uses_filepath = True
        gen.uses_strings = True
        gen.uses_syscall = True
        helpers.extend(
            [
                "func _meme_has_symlink_ancestor(p string) bool {",
                "    for i := 1; i < len(p); i++ {",
                "        if p[i] == '/' && p[i-1] != '/' {",
                "            if info, err := os.Lstat(p[:i]); err == nil && info.Mode()&os.ModeSymlink != 0 {",
                "                return true",
                "            }",
                "        }",
                "    }",
                "    return false",
                "}",
                "",
                "func _meme_file_exists(path string) bool {",
                "    info, err := os.Stat(_meme_resolve_path(path))",
                "    return err == nil && info.Mode().IsRegular()",
                "}",
                "",
                "func _meme_read_file_string(path string) string {",
                "    rp := _meme_resolve_path(path)",
                "    info, err := os.Stat(rp)",
                "    if err != nil || !info.Mode().IsRegular() {",
                '        fmt.Printf("Error reading file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    bytes, err := os.ReadFile(rp)",
                "    if err != nil {",
                '        fmt.Printf("Error reading file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    return string(bytes)",
                "}",
                "",
                "func _meme_read_file_lines(path string) []string {",
                "    raw := _meme_read_file_string(path)",
                "    if len(raw) == 0 {",
                "        return []string{}",
                "    }",
                '    if strings.HasSuffix(raw, "\\n") {',
                "        raw = raw[:len(raw)-1]",
                "    }",
                '    return strings.Split(raw, "\\n")',
                "}",
                "",
                "func _meme_read_file_string_opt(path string) *string {",
                "    rp := _meme_resolve_path(path)",
                "    info, err := os.Stat(rp)",
                "    if err != nil || !info.Mode().IsRegular() {",
                "        return nil",
                "    }",
                "    bytes, err := os.ReadFile(rp)",
                "    if err != nil {",
                "        return nil",
                "    }",
                "    s := string(bytes)",
                "    return &s",
                "}",
                "",
                "func _meme_read_file_lines_opt(path string) *[]string {",
                "    s := _meme_read_file_string_opt(path)",
                "    if s == nil {",
                "        return nil",
                "    }",
                "    raw := *s",
                "    if len(raw) == 0 {",
                "        res := []string{}",
                "        return &res",
                "    }",
                '    if strings.HasSuffix(raw, "\\n") {',
                "        raw = raw[:len(raw)-1]",
                "    }",
                '    res := strings.Split(raw, "\\n")',
                "    return &res",
                "}",
                "",
                "var _memeTmpSeq uint64",
                "",
                "func _meme_write_temp_and_replace(p string, data []byte) bool {",
                "    if p == \"\" || strings.HasSuffix(p, \"/\") || strings.IndexByte(p, 0) >= 0 || _meme_has_symlink_ancestor(p) {",
                "        return false",
                "    }",
                "    if info, err := os.Lstat(p); err == nil && (info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular()) {",
                "        return false",
                "    }",
                "    dir := filepath.Dir(p)",
                "    if dir == \"\" {",
                "        dir = \".\"",
                "    }",
                "    var f *os.File",
                "    var tmpPath string",
                "    for attempt := 0; attempt < 32; attempt++ {",
                "        var rbuf [8]byte",
                "        var suffix string",
                "        if _, rerr := rand.Read(rbuf[:]); rerr == nil {",
                "            suffix = hex.EncodeToString(rbuf[:])",
                "        } else {",
                "            _memeTmpSeq++",
                "            suffix = strconv.Itoa(os.Getpid()) + \"_\" + strconv.FormatUint(_memeTmpSeq, 10)",
                "        }",
                "        cand := filepath.Join(dir, \".meme_tmp_\"+suffix)",
                "        tf, err := os.OpenFile(cand, os.O_WRONLY|os.O_CREATE|os.O_EXCL|syscall.O_NOFOLLOW, 0644)",
                "        if err == nil {",
                "            f = tf",
                "            tmpPath = cand",
                "            break",
                "        }",
                "        if !os.IsExist(err) {",
                "            break",
                "        }",
                "    }",
                "    if f == nil {",
                "        return false",
                "    }",
                "    if _, err := f.Write(data); err != nil {",
                "        f.Close()",
                "        os.Remove(tmpPath)",
                "        return false",
                "    }",
                "    if err := f.Close(); err != nil {",
                "        os.Remove(tmpPath)",
                "        return false",
                "    }",
                "    if info, err := os.Lstat(p); err == nil && (info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular()) {",
                "        os.Remove(tmpPath)",
                "        return false",
                "    }",
                "    if err := os.Rename(tmpPath, p); err != nil {",
                "        os.Remove(tmpPath)",
                "        return false",
                "    }",
                "    return true",
                "}",
                "",
                "func _meme_write_file(path string, content string) {",
                "    p := strings.TrimSpace(path)",
                "    if !_meme_write_temp_and_replace(p, []byte(content)) {",
                '        fmt.Printf("Error writing file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "}",
                "",
                "func _meme_append_file(path string, content string) {",
                "    p := strings.TrimSpace(path)",
                "    if p == \"\" || strings.HasSuffix(p, \"/\") || strings.IndexByte(p, 0) >= 0 || _meme_has_symlink_ancestor(p) {",
                '        fmt.Printf("Error writing file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    if info, err := os.Lstat(p); err == nil && (info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular()) {",
                '        fmt.Printf("Error writing file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    f, err := os.OpenFile(p, os.O_CREATE|os.O_WRONLY|os.O_APPEND|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0644)",
                "    if err != nil {",
                '        fmt.Printf("Error writing file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    if fi, serr := f.Stat(); serr != nil || !fi.Mode().IsRegular() {",
                "        f.Close()",
                '        fmt.Printf("Error writing file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    _ = syscall.SetNonblock(int(f.Fd()), false)",
                "    if _, err := f.WriteString(content); err != nil {",
                "        f.Close()",
                '        fmt.Printf("Error writing file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    if err := f.Close(); err != nil {",
                '        fmt.Printf("Error writing file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "}",
                "",
                "func _meme_copy_file(src string, dst string) {",
                "    rsrc := _meme_resolve_path(src)",
                "    info, err := os.Lstat(rsrc)",
                "    if err != nil || info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular() {",
                '        fmt.Printf("Error copying file: %s\\n", src)',
                "        os.Exit(1)",
                "    }",
                "    data, err := os.ReadFile(rsrc)",
                "    if err != nil || !_meme_write_temp_and_replace(strings.TrimSpace(dst), data) {",
                '        fmt.Printf("Error copying file: %s\\n", src)',
                "        os.Exit(1)",
                "    }",
                "}",
                "",
                "func _meme_move_file(src string, dst string) {",
                "    rsrc := strings.TrimSpace(src)",
                "    if rsrc == \"\" || strings.HasSuffix(rsrc, \"/\") || strings.IndexByte(rsrc, 0) >= 0 || _meme_has_symlink_ancestor(rsrc) {",
                '        fmt.Printf("Error moving file: %s\\n", src)',
                "        os.Exit(1)",
                "    }",
                "    info, err := os.Lstat(rsrc)",
                "    if err != nil || info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular() {",
                '        fmt.Printf("Error moving file: %s\\n", src)',
                "        os.Exit(1)",
                "    }",
                "    target := strings.TrimSpace(dst)",
                "    if target == \"\" || strings.HasSuffix(target, \"/\") || strings.IndexByte(target, 0) >= 0 || _meme_has_symlink_ancestor(target) {",
                '        fmt.Printf("Error moving file: %s\\n", src)',
                "        os.Exit(1)",
                "    }",
                "    if info, lerr := os.Lstat(target); lerr == nil && (info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular()) {",
                '        fmt.Printf("Error moving file: %s\\n", src)',
                "        os.Exit(1)",
                "    }",
                "    err = os.Rename(rsrc, target)",
                "    if err != nil {",
                "        if !errors.Is(err, syscall.EXDEV) {",
                '            fmt.Printf("Error moving file: %s\\n", src)',
                "            os.Exit(1)",
                "        }",
                "        data, rerr := os.ReadFile(rsrc)",
                "        if rerr != nil || !_meme_write_temp_and_replace(target, data) {",
                '            fmt.Printf("Error moving file: %s\\n", src)',
                "            os.Exit(1)",
                "        }",
                "        if rerr := os.Remove(rsrc); rerr != nil {",
                '            fmt.Printf("Error moving file: %s\\n", src)',
                "            os.Exit(1)",
                "        }",
                "    }",
                "}",
                "",
                "func _meme_rename_file(path string, newName string) {",
                "    p := strings.TrimSpace(path)",
                "    if p == \"\" || strings.HasSuffix(p, \"/\") || strings.IndexByte(p, 0) >= 0 || _meme_has_symlink_ancestor(p) {",
                '        fmt.Printf("Error renaming file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    info, err := os.Lstat(p)",
                "    if err != nil || info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular() {",
                '        fmt.Printf("Error renaming file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    nn := strings.TrimSpace(newName)",
                "    if nn == \"\" || nn == \".\" || nn == \"..\" || strings.ContainsRune(nn, '/') || strings.ContainsRune(nn, '\\\\') || strings.IndexByte(nn, 0) >= 0 {",
                '        fmt.Printf("Error renaming file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    target := nn",
                "    if slash := strings.LastIndexByte(p, '/'); slash >= 0 {",
                "        target = p[:slash+1] + nn",
                "    }",
                "    if target == \"\" {",
                '        fmt.Printf("Error renaming file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    if info, lerr := os.Lstat(target); lerr == nil && (info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular()) {",
                '        fmt.Printf("Error renaming file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    err = os.Rename(p, target)",
                "    if err != nil {",
                "        if !errors.Is(err, syscall.EXDEV) {",
                '            fmt.Printf("Error renaming file: %s\\n", path)',
                "            os.Exit(1)",
                "        }",
                "        data, rerr := os.ReadFile(p)",
                "        if rerr != nil || !_meme_write_temp_and_replace(target, data) {",
                '            fmt.Printf("Error renaming file: %s\\n", path)',
                "            os.Exit(1)",
                "        }",
                "        if rerr := os.Remove(p); rerr != nil {",
                '            fmt.Printf("Error renaming file: %s\\n", path)',
                "            os.Exit(1)",
                "        }",
                "    }",
                "}",
                "",
                "func _meme_delete_file(path string) {",
                "    p := strings.TrimSpace(path)",
                "    if p == \"\" || strings.HasSuffix(p, \"/\") || strings.IndexByte(p, 0) >= 0 || _meme_has_symlink_ancestor(p) {",
                '        fmt.Printf("Error deleting file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    info, err := os.Lstat(p)",
                "    if err != nil || info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular() {",
                '        fmt.Printf("Error deleting file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    err = os.Remove(p)",
                "    if err != nil {",
                '        fmt.Printf("Error deleting file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "}",
                "",
                "func _meme_ensure_dir_seg(seg string) bool {",
                "    err := os.Mkdir(seg, 0755)",
                "    if err == nil {",
                "        return true",
                "    }",
                "    if !os.IsExist(err) {",
                "        return false",
                "    }",
                "    info, lerr := os.Lstat(seg)",
                "    return lerr == nil && info.Mode()&os.ModeSymlink == 0 && info.IsDir()",
                "}",
                "",
                "func _meme_create_directory(path string) {",
                "    p := strings.TrimSpace(path)",
                "    if p == \"\" {",
                "        return",
                "    }",
                "    if strings.IndexByte(p, 0) >= 0 || _meme_has_symlink_ancestor(p) {",
                '        fmt.Printf("Error creating directory: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    target := p",
                "    for len(target) > 1 && target[len(target)-1] == '/' {",
                "        target = target[:len(target)-1]",
                "    }",
                "    for i := 1; i < len(target); i++ {",
                "        if target[i] == '/' && target[i-1] != '/' {",
                "            if !_meme_ensure_dir_seg(target[:i]) {",
                '                fmt.Printf("Error creating directory: %s\\n", path)',
                "                os.Exit(1)",
                "            }",
                "        }",
                "    }",
                "    if !_meme_ensure_dir_seg(target) {",
                '        fmt.Printf("Error creating directory: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "}",
                "",
                "func _meme_list_files(path string) []string {",
                "    rpath := _meme_resolve_path(path)",
                "    info, err := os.Stat(rpath)",
                "    if err != nil || !info.IsDir() {",
                '        fmt.Printf("Error listing directory: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    entries, err := os.ReadDir(rpath)",
                "    if err != nil {",
                '        fmt.Printf("Error listing directory: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    res := make([]string, 0, len(entries))",
                "    for _, e := range entries {",
                "        res = append(res, e.Name())",
                "    }",
                "    sort.Strings(res)",
                "    return res",
                "}",
                "",
            ]
        )

    if gen.uses_json_io:
        gen.uses_bytes = True
        gen.uses_fmt = True
        gen.uses_json = True
        gen.uses_os = True
        gen.uses_strconv = True
        gen.uses_strings = True
        helpers.extend(
            [
                "func _meme_parse_json_raw(path string) []json.RawMessage {",
                "    rp := _meme_resolve_path(path)",
                "    info, err := os.Stat(rp)",
                "    if err != nil || !info.Mode().IsRegular() {",
                '        fmt.Fprintf(os.Stderr, "Error reading JSON file: not a regular file: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "    data, err := os.ReadFile(rp)",
                "    if err != nil {",
                '        fmt.Fprintf(os.Stderr, "Error reading JSON file: %s\\n", err)',
                "        os.Exit(1)",
                "    }",
                "    d := json.NewDecoder(bytes.NewReader(data))",
                "    tok, err := d.Token()",
                "    if err != nil {",
                '        fmt.Fprintf(os.Stderr, "Error reading JSON file: %s\\n", err)',
                "        os.Exit(1)",
                "    }",
                "    if delim, ok := tok.(json.Delim); !ok || delim != '[' {",
                '        fmt.Fprintf(os.Stderr, "Error reading JSON file: expected array start [\\n")',
                "        os.Exit(1)",
                "    }",
                "    var out []json.RawMessage",
                "    for d.More() {",
                "        var raw json.RawMessage",
                "        if err := d.Decode(&raw); err != nil {",
                '            fmt.Fprintf(os.Stderr, "Error reading JSON file: %s\\n", err)',
                "            os.Exit(1)",
                "        }",
                "        rawStr := strings.TrimSpace(string(raw))",
                '        if rawStr == "null" {',
                '            fmt.Fprintf(os.Stderr, "Error reading JSON file: JSON null is not allowed\\n")',
                "            os.Exit(1)",
                "        }",
                "        out = append(out, raw)",
                "    }",
                "    tok, err = d.Token()",
                "    if err != nil || tok != json.Delim(']') {",
                '        fmt.Fprintf(os.Stderr, "Error reading JSON file: expected array end ]\\n")',
                "        os.Exit(1)",
                "    }",
                "    if d.More() {",
                '        fmt.Fprintf(os.Stderr, "Error reading JSON file: trailing data after JSON array\\n")',
                "        os.Exit(1)",
                "    }",
                "    return out",
                "}",
                "",
                "func _meme_read_json_list_int(path string) []int64 {",
                "    raws := _meme_parse_json_raw(path)",
                "    out := make([]int64, len(raws))",
                "    for i, r := range raws {",
                "        s := strings.TrimSpace(string(r))",
                '        if s == "true" || s == "false" {',
                '            fmt.Fprintf(os.Stderr, "Error reading JSON file: boolean in int array\\n")',
                "            os.Exit(1)",
                "        }",
                "        v, err := strconv.ParseInt(s, 10, 64)",
                "        if err != nil {",
                '            fmt.Fprintf(os.Stderr, "Error reading JSON file: %s\\n", err)',
                "            os.Exit(1)",
                "        }",
                "        out[i] = v",
                "    }",
                "    return out",
                "}",
                "",
                "func _meme_read_json_list_float(path string) []float64 {",
                "    raws := _meme_parse_json_raw(path)",
                "    out := make([]float64, len(raws))",
                "    for i, r := range raws {",
                "        s := strings.TrimSpace(string(r))",
                '        if s == "true" || s == "false" {',
                '            fmt.Fprintf(os.Stderr, "Error reading JSON file: boolean in float array\\n")',
                "            os.Exit(1)",
                "        }",
                "        v, err := strconv.ParseFloat(s, 64)",
                "        if err != nil {",
                '            fmt.Fprintf(os.Stderr, "Error reading JSON file: %s\\n", err)',
                "            os.Exit(1)",
                "        }",
                "        out[i] = v",
                "    }",
                "    return out",
                "}",
                "",
                "func _meme_read_json_list_string(path string) []string {",
                "    raws := _meme_parse_json_raw(path)",
                "    out := make([]string, len(raws))",
                "    for i, r := range raws {",
                "        var s string",
                "        if err := json.Unmarshal(r, &s); err != nil {",
                '            fmt.Fprintf(os.Stderr, "Error reading JSON file: %s\\n", err)',
                "            os.Exit(1)",
                "        }",
                "        out[i] = s",
                "    }",
                "    return out",
                "}",
                "",
                "func _meme_read_json_list_bool(path string) []bool {",
                "    raws := _meme_parse_json_raw(path)",
                "    out := make([]bool, len(raws))",
                "    for i, r := range raws {",
                "        s := strings.TrimSpace(string(r))",
                '        if s == "true" {',
                "            out[i] = true",
                '        } else if s == "false" {',
                "            out[i] = false",
                "        } else {",
                '            fmt.Fprintf(os.Stderr, "Error reading JSON file: invalid bool element\\n")',
                "            os.Exit(1)",
                "        }",
                "    }",
                "    return out",
                "}",
                "",
            ]
        )

    if gen.uses_json_list_opt:
        gen.uses_json = True
        gen.uses_os = True
        helpers.extend(
            [
                "func _meme_read_json_list_int_opt(path string) *[]int64 {",
                "    data, err := os.ReadFile(_meme_resolve_path(path))",
                "    if err != nil {",
                "        return nil",
                "    }",
                "    var raw any",
                "    if err := json.Unmarshal(data, &raw); err != nil {",
                "        return nil",
                "    }",
                "    arr, ok := raw.([]any)",
                "    if !ok {",
                "        return nil",
                "    }",
                "    out := make([]int64, len(arr))",
                "    for i, item := range arr {",
                "        f, ok := item.(float64)",
                "        if !ok || f != float64(int64(f)) {",
                "            return nil",
                "        }",
                "        out[i] = int64(f)",
                "    }",
                "    return &out",
                "}",
                "",
                "func _meme_read_json_list_float_opt(path string) *[]float64 {",
                "    data, err := os.ReadFile(_meme_resolve_path(path))",
                "    if err != nil {",
                "        return nil",
                "    }",
                "    var raw any",
                "    if err := json.Unmarshal(data, &raw); err != nil {",
                "        return nil",
                "    }",
                "    arr, ok := raw.([]any)",
                "    if !ok {",
                "        return nil",
                "    }",
                "    out := make([]float64, len(arr))",
                "    for i, item := range arr {",
                "        f, ok := item.(float64)",
                "        if !ok {",
                "            return nil",
                "        }",
                "        out[i] = f",
                "    }",
                "    return &out",
                "}",
                "",
                "func _meme_read_json_list_string_opt(path string) *[]string {",
                "    data, err := os.ReadFile(_meme_resolve_path(path))",
                "    if err != nil {",
                "        return nil",
                "    }",
                "    var raw any",
                "    if err := json.Unmarshal(data, &raw); err != nil {",
                "        return nil",
                "    }",
                "    arr, ok := raw.([]any)",
                "    if !ok {",
                "        return nil",
                "    }",
                "    out := make([]string, len(arr))",
                "    for i, item := range arr {",
                "        s, ok := item.(string)",
                "        if !ok {",
                "            return nil",
                "        }",
                "        out[i] = s",
                "    }",
                "    return &out",
                "}",
                "",
                "func _meme_read_json_list_bool_opt(path string) *[]bool {",
                "    data, err := os.ReadFile(_meme_resolve_path(path))",
                "    if err != nil {",
                "        return nil",
                "    }",
                "    var raw any",
                "    if err := json.Unmarshal(data, &raw); err != nil {",
                "        return nil",
                "    }",
                "    arr, ok := raw.([]any)",
                "    if !ok {",
                "        return nil",
                "    }",
                "    out := make([]bool, len(arr))",
                "    for i, item := range arr {",
                "        b, ok := item.(bool)",
                "        if !ok {",
                "            return nil",
                "        }",
                "        out[i] = b",
                "    }",
                "    return &out",
                "}",
                "",
            ]
        )

    if gen.uses_optional_helpers:
        gen.uses_fmt = True
        gen.uses_os = True
        helpers.extend(
            [
                "// Optional representation: pointer *T where nil denotes nothing/None.",
                "func _meme_some[T any](v T) *T {",
                "    return &v",
                "}",
                "",
                "func _meme_unwrap[T any](opt *T) T {",
                "    if opt == nil {",
                '        fmt.Println("Unwrap failed: Optional value is nothing")',
                "        os.Exit(1)",
                "    }",
                "    return *opt",
                "}",
                "",
                "func _meme_unwrap_or_else[T any](opt *T, dflt func() T) T {",
                "    if opt != nil {",
                "        return *opt",
                "    }",
                "    return dflt()",
                "}",
                "",
            ]
        )

    if gen.uses_set:
        helpers.extend(
            [
                "// Set representation: map[T]bool with sorted-key iteration.",
                "type _MemeSet[T comparable] map[T]bool",
                "",
            ]
        )

    if gen.uses_set_copy:
        helpers.extend(
            [
                "func _meme_copy_set[T comparable](s _MemeSet[T]) _MemeSet[T] {",
                "    if s == nil { return nil }",
                "    res := make(_MemeSet[T], len(s))",
                "    for k, v := range s { res[k] = v }",
                "    return res",
                "}",
                "",
            ]
        )

    if gen.uses_map_copy:
        helpers.extend(
            [
                "func _meme_copy_map[K comparable, V any](m map[K]V) map[K]V {",
                "    if m == nil { return nil }",
                "    res := make(map[K]V, len(m))",
                "    for k, v := range m { res[k] = v }",
                "    return res",
                "}",
                "",
            ]
        )

    if gen.uses_map_helpers:
        helpers.extend(
            [
                "func _meme_map_has_key[K comparable, V any](m map[K]V, k K) bool {",
                "    _, ok := m[k]",
                "    return ok",
                "}",
                "",
                "func _meme_map_get[K comparable, V any](m map[K]V, k K, dflt V) V {",
                "    if v, ok := m[k]; ok {",
                "        return v",
                "    }",
                "    return dflt",
                "}",
                "",
            ]
        )

    if gen.uses_json_records:
        gen.uses_json = True
        gen.uses_os = True
        all_read = _get_transitive_json_records(gen.json_records_read | gen.json_record_lists_read, gen.records)
        for r_name in sorted(all_read):
            r_fields = gen.records.get(r_name, {})
            for ftype in r_fields.values():
                if "Set<" in ftype:
                    gen.uses_set = True
                if "Map<" in ftype:
                    gen.uses_strconv = True
            helpers.extend(_emit_go_json_record_reader(r_name, r_fields))

    if gen.uses_json_write:
        gen.uses_strings = True
        gen.uses_strconv = True
        gen.uses_format_float = True
        helpers.extend([
            "func _meme_format_json_float(v float64) string {",
            "    s := _meme_format_float(v, 6)",
            "    if strings.Contains(s, \".\") {",
            "        s = strings.TrimRight(s, \"0\")",
            "        if strings.HasSuffix(s, \".\") {",
            "            s += \"0\"",
            "        }",
            "    }",
            "    return s",
            "}",
            "",
            "func _meme_escape_json_str(s string) string {",
            "    var b strings.Builder",
            "    b.WriteByte('\"')",
            "    for i := 0; i < len(s); i++ {",
            "        c := s[i]",
            "        switch c {",
            "        case '\"':",
            "            b.WriteString(`\\\"`)",
            "        case '\\\\':",
            "            b.WriteString(`\\\\`)",
            "        case '\\n':",
            "            b.WriteString(`\\n`)",
            "        case '\\r':",
            "            b.WriteString(`\\r`)",
            "        case '\\t':",
            "            b.WriteString(`\\t`)",
            "        default:",
            "            if c < 0x20 {",
            "                b.WriteString(fmt.Sprintf(`\\u%04x`, c))",
            "            } else {",
            "                b.WriteByte(c)",
            "            }",
            "        }",
            "    }",
            "    b.WriteByte('\"')",
            "    return b.String()",
            "}",
            "",
        ])
        all_write = _get_transitive_json_records(gen.json_records_write, gen.records)
        for r_name in sorted(all_write):
            r_fields = gen.records.get(r_name, {})
            for ftype in r_fields.values():
                if "Set<" in ftype:
                    gen.uses_set = True
                    gen.uses_sort = True
                if "Map<" in ftype:
                    gen.uses_sort = True
            helpers.extend(_emit_go_json_record_writer(r_name, r_fields))

    if gen.uses_env:
        gen.uses_os = True
        helpers.extend(
            [
                "func _meme_env_var(name string) *string {",
                "    val, ok := os.LookupEnv(name)",
                "    if !ok {",
                "        return nil",
                "    }",
                "    return &val",
                "}",
                "",
            ]
        )
    if gen.uses_env_or:
        gen.uses_os = True
        helpers.extend(
            [
                "func _meme_env_var_or(name string, dflt string) string {",
                "    val, ok := os.LookupEnv(name)",
                "    if !ok {",
                "        return dflt",
                "    }",
                "    return val",
                "}",
                "",
            ]
        )
    if gen.uses_sha256:
        helpers.extend(
            [
                "func _meme_sha256(s string) string {",
                "    h := sha256.Sum256([]byte(s))",
                '    return fmt.Sprintf("%x", h)',
                "}",
                "",
            ]
        )

    if gen.uses_sha256 and gen.uses_bytes_helpers:
        helpers.extend(
            [
                "func _meme_sha256_bytes(b []byte) string {",
                "    h := sha256.Sum256(b)",
                '    return fmt.Sprintf("%x", h)',
                "}",
                "",
            ]
        )

    if gen.uses_base64:
        gen.uses_strings = True
        helpers.extend(
            [
                "func _meme_base64_decode(s string) *[]byte {",
                '    if s == "" {',
                "        e := []byte{}",
                "        return &e",
                "    }",
                "    if len(s)%4 != 0 || strings.ContainsAny(s, \"\\r\\n\") {",
                "        return nil",
                "    }",
                "    dec, err := base64.StdEncoding.Strict().DecodeString(s)",
                "    if err != nil {",
                "        return nil",
                "    }",
                "    return &dec",
                "}",
                "",
            ]
        )

    if gen.uses_sha256_file or (gen.uses_bytes_helpers and gen.uses_file_io):
        gen.uses_os = True
        gen.uses_strings = True
        gen.uses_syscall = True
        helpers.extend(
            [
                "func _meme_open_readonly_nofollow(path string) (*os.File, os.FileInfo, bool) {",
                "    p := strings.TrimSpace(path)",
                '    if p == "" || strings.HasSuffix(p, "/") || strings.IndexByte(p, 0) >= 0 || _meme_has_symlink_ancestor(p) {',
                "        return nil, nil, false",
                "    }",
                "    f, err := os.OpenFile(p, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)",
                "    if err != nil {",
                "        return nil, nil, false",
                "    }",
                "    st, err := f.Stat()",
                "    if err != nil || !st.Mode().IsRegular() {",
                "        _ = f.Close()",
                "        return nil, nil, false",
                "    }",
                "    _ = syscall.SetNonblock(int(f.Fd()), false)",
                "    return f, st, true",
                "}",
                "",
            ]
        )

    if gen.uses_sha256_file:
        gen.uses_io = True
        helpers.extend(
            [
                "func _meme_sha256_file(path string) *string {",
                "    f, _, ok := _meme_open_readonly_nofollow(path)",
                "    if !ok {",
                "        return nil",
                "    }",
                "    defer f.Close()",
                "    h := sha256.New()",
                "    buf := make([]byte, 65536)",
                "    if _, err := io.CopyBuffer(h, f, buf); err != nil {",
                "        return nil",
                "    }",
                '    res := fmt.Sprintf("%x", h.Sum(nil))',
                "    return &res",
                "}",
                "",
            ]
        )

    if gen.uses_fbuf:
        gen.uses_fmt = True
        gen.uses_os = True
        helpers.extend(
            [
                "func _meme_fbuf_copy(fb _MemeFloatBuffer) _MemeFloatBuffer {",
                "    if len(fb) == 0 { return _MemeFloatBuffer{} }",
                "    out := make(_MemeFloatBuffer, len(fb))",
                "    copy(out, fb)",
                "    return out",
                "}",
                "func _meme_fbuf_eq(a _MemeFloatBuffer, b _MemeFloatBuffer) bool {",
                "    if len(a) != len(b) { return false }",
                "    for i := range a {",
                "        if a[i] != b[i] { return false }",
                "    }",
                "    return true",
                "}",
                "func _meme_fbuf_of_size(n int64) _MemeFloatBuffer {",
                "    if n < 0 || n > 33554432 {",
                '        fmt.Fprintln(os.Stderr, "Error: float buffer size out of range (0..33554432)")',
                f"        {gen.exit_fn}(1)",
                "    }",
                "    return make(_MemeFloatBuffer, n)",
                "}",
                "func _meme_fbuf_from_list(xs []float64) _MemeFloatBuffer {",
                "    out := make(_MemeFloatBuffer, len(xs))",
                "    copy(out, xs)",
                "    return out",
                "}",
                "func _meme_list_from_fbuf(fb _MemeFloatBuffer) []float64 {",
                "    out := make([]float64, len(fb))",
                "    copy(out, fb)",
                "    return out",
                "}",
                "func _meme_fbuf_get(fb _MemeFloatBuffer, idx int64) float64 {",
                "    if idx < 0 || idx >= int64(len(fb)) {",
                '        fmt.Fprintln(os.Stderr, "Error: float buffer index out of range")',
                f"        {gen.exit_fn}(1)",
                "    }",
                "    return fb[idx]",
                "}",
                "func _meme_fbuf_set(fb _MemeFloatBuffer, idx int64, val float64) {",
                "    if idx < 0 || idx >= int64(len(fb)) {",
                '        fmt.Fprintln(os.Stderr, "Error: float buffer index out of range")',
                f"        {gen.exit_fn}(1)",
                "    }",
                "    fb[idx] = val",
                "}",
                "func _meme_fbuf_slice(fb _MemeFloatBuffer, start int64, end int64) _MemeFloatBuffer {",
                "    n := int64(len(fb))",
                "    s := start",
                "    if s < 0 { s = 0 }",
                "    if s > n { s = n }",
                "    e := end",
                "    if e < 0 { e = 0 }",
                "    if e > n { e = n }",
                "    if e <= s { return _MemeFloatBuffer{} }",
                "    out := make(_MemeFloatBuffer, e-s)",
                "    copy(out, fb[s:e])",
                "    return out",
                "}",
                "func _meme_fbuf_fill(fb _MemeFloatBuffer, val float64) {",
                "    for i := range fb { fb[i] = val }",
                "}",
                "func _meme_fbuf_dot(a _MemeFloatBuffer, b _MemeFloatBuffer) float64 {",
                "    if len(a) != len(b) {",
                '        fmt.Fprintln(os.Stderr, "Error: float buffer length mismatch")',
                f"        {gen.exit_fn}(1)",
                "    }",
                "    acc := 0.0",
                "    for i := range a { acc += a[i] * b[i] }",
                "    return acc",
                "}",
                "func _meme_fbuf_sum(fb _MemeFloatBuffer) float64 {",
                "    acc := 0.0",
                "    for _, v := range fb { acc += v }",
                "    return acc",
                "}",
                "",
            ]
        )
    if gen.uses_fbuf_bytes:
        gen.uses_math = True
        gen.uses_binary = True
        helpers.extend(
            [
                "func _meme_bytes_from_fbuf(fb _MemeFloatBuffer) []byte {",
                "    out := make([]byte, len(fb)*8)",
                "    for i, v := range fb {",
                "        binary.LittleEndian.PutUint64(out[i*8:], _meme_math.Float64bits(v))",
                "    }",
                "    return out",
                "}",
                "func _meme_fbuf_from_bytes(b []byte) *_MemeFloatBuffer {",
                "    if len(b)%8 != 0 { return nil }",
                "    n := len(b) / 8",
                "    out := make(_MemeFloatBuffer, n)",
                "    for i := 0; i < n; i++ {",
                "        out[i] = _meme_math.Float64frombits(binary.LittleEndian.Uint64(b[i*8:]))",
                "    }",
                "    return &out",
                "}",
                "",
            ]
        )

    if gen.uses_bytes_helpers:
        gen.uses_fmt = True
        gen.uses_os = True
        helpers.extend(
            [
                "func _meme_bytes_of_size(n int64) []byte {",
                "    if n < 0 || n > 268435456 {",
                '        fmt.Fprintln(os.Stderr, "Error: bytes size out of range (0..268435456)")',
                f"        {gen.exit_fn}(1)",
                "    }",
                "    return make([]byte, n)",
                "}",
                "func _meme_bytes_from_list(xs []int64) []byte {",
                "    out := make([]byte, len(xs))",
                "    for i, v := range xs {",
                "        if v < 0 || v > 255 {",
                '            fmt.Fprintln(os.Stderr, "Error: byte value out of range (0..255)")',
                f"            {gen.exit_fn}(1)",
                "        }",
                "        out[i] = byte(v)",
                "    }",
                "    return out",
                "}",
                "func _meme_bytes_get(b []byte, idx int64) int64 {",
                "    if idx < 0 || idx >= int64(len(b)) {",
                '        fmt.Fprintln(os.Stderr, "Error: bytes index out of range")',
                f"        {gen.exit_fn}(1)",
                "    }",
                "    return int64(b[idx])",
                "}",
                "func _meme_bytes_set(b []byte, idx int64, val int64) {",
                "    if idx < 0 || idx >= int64(len(b)) {",
                '        fmt.Fprintln(os.Stderr, "Error: bytes index out of range")',
                f"        {gen.exit_fn}(1)",
                "    }",
                "    if val < 0 || val > 255 {",
                '        fmt.Fprintln(os.Stderr, "Error: byte value out of range (0..255)")',
                f"        {gen.exit_fn}(1)",
                "    }",
                "    b[idx] = byte(val)",
                "}",
                "func _meme_bytes_slice(b []byte, start int64, end int64) []byte {",
                "    n := int64(len(b))",
                "    s := start",
                "    if s < 0 { s = 0 }",
                "    if s > n { s = n }",
                "    e := end",
                "    if e < 0 { e = 0 }",
                "    if e > n { e = n }",
                "    if e <= s { return []byte{} }",
                "    out := make([]byte, e-s)",
                "    copy(out, b[s:e])",
                "    return out",
                "}",
                "",
            ]
        )

    if gen.uses_string_from_bytes:
        gen.uses_bytes = True
        gen.uses_utf8 = True
        helpers.extend(
            [
                "func _meme_string_from_bytes(b []byte) *string {",
                "    if bytes.IndexByte(b, 0) >= 0 || !utf8.Valid(b) {",
                "        return nil",
                "    }",
                "    s := string(b)",
                "    return &s",
                "}",
                "",
            ]
        )

    if gen.uses_bytes_helpers and gen.uses_file_io:
        gen.uses_io = True
        helpers.extend(
            [
                "func _meme_read_file_bytes(path string) *[]byte {",
                "    f, st, ok := _meme_open_readonly_nofollow(path)",
                "    if !ok {",
                "        return nil",
                "    }",
                "    defer f.Close()",
                "    if st.Size() < 0 || st.Size() > 268435456 {",
                "        return nil",
                "    }",
                "    data, err := io.ReadAll(io.LimitReader(f, 268435457))",
                "    if err != nil || int64(len(data)) > 268435456 {",
                "        return nil",
                "    }",
                "    return &data",
                "}",
                "func _meme_read_file_bytes_chunk(count int64, path string, offset int64) *[]byte {",
                "    if count < 0 || count > 268435456 || offset < 0 {",
                "        return nil",
                "    }",
                "    f, st, ok := _meme_open_readonly_nofollow(path)",
                "    if !ok {",
                "        return nil",
                "    }",
                "    defer f.Close()",
                "    if count == 0 || offset >= st.Size() {",
                "        e := []byte{}",
                "        return &e",
                "    }",
                "    want := count",
                "    if rem := st.Size() - offset; rem < want { want = rem }",
                "    if _, err := f.Seek(offset, io.SeekStart); err != nil {",
                "        return nil",
                "    }",
                "    out := make([]byte, want)",
                "    n, err := io.ReadFull(f, out)",
                "    if err != nil && err != io.EOF && err != io.ErrUnexpectedEOF {",
                "        return nil",
                "    }",
                "    out = out[:n]",
                "    return &out",
                "}",
                "func _meme_write_file_bytes(path string, data []byte) {",
                "    p := strings.TrimSpace(path)",
                "    if !_meme_write_temp_and_replace(p, data) {",
                '        fmt.Printf("Error writing file: %s\\n", path)',
                f"        {gen.exit_fn}(1)",
                "    }",
                "}",
                "",
            ]
        )

    if gen.uses_run_command or gen.uses_run_interactive:
        gen.uses_exec = True
        gen.uses_strings = True
        gen.uses_syscall = True
        helpers.extend(
            [
                "func _meme_valid_argv(argv []string) bool {",
                '    if len(argv) == 0 || argv[0] == "" {',
                "        return false",
                "    }",
                "    for _, a := range argv {",
                "        if strings.IndexByte(a, 0) >= 0 {",
                "            return false",
                "        }",
                "    }",
                "    return true",
                "}",
                "",
                "func _meme_spawn_exit_code(err error) (int64, bool) {",
                "    if err == nil {",
                "        return 0, true",
                "    }",
                "    if ee, ok := err.(*exec.ExitError); ok {",
                "        if ws, ok := ee.Sys().(syscall.WaitStatus); ok && ws.Signaled() {",
                "            return 128 + int64(ws.Signal()), true",
                "        }",
                "        return int64(ee.ExitCode()), true",
                "    }",
                "    return 0, false",
                "}",
                "",
            ]
        )

    if gen.uses_run_command:
        gen.uses_bytes = True
        pr_type = _go_ident("ProcessResult")
        pr_ec = _go_ident("exit_code")
        pr_out = _go_ident("stdout")
        pr_err = _go_ident("stderr")
        helpers.extend(
            [
                f"func _meme_run_command(argv []string) *{pr_type} {{",
                "    if !_meme_valid_argv(argv) {",
                "        return nil",
                "    }",
                "    cmd := exec.Command(argv[0], argv[1:]...)",
                "    var outBuf, errBuf bytes.Buffer",
                "    cmd.Stdout = &outBuf",
                "    cmd.Stderr = &errBuf",
                "    err := cmd.Run()",
                "    code, ok := _meme_spawn_exit_code(err)",
                "    if !ok {",
                "        return nil",
                "    }",
                f"    return &{pr_type}{{",
                f"        {pr_ec}: code,",
                f"        {pr_out}: outBuf.String(),",
                f"        {pr_err}: errBuf.String(),",
                "    }",
                "}",
                "",
            ]
        )

    if gen.uses_run_interactive:
        gen.uses_os = True
        gen.uses_signal = True
        gen.uses_syscall = True
        helpers.extend(
            [
                "func _meme_run_interactive(argv []string) *int64 {",
                "    if !_meme_valid_argv(argv) {",
                "        return nil",
                "    }",
                "    _ = os.Stdout.Sync()",
                "    _ = os.Stderr.Sync()",
                "    sigCh := make(chan os.Signal, 4)",
                "    signal.Notify(sigCh, os.Interrupt, syscall.SIGQUIT)",
                "    defer signal.Stop(sigCh)",
                "    cmd := exec.Command(argv[0], argv[1:]...)",
                "    cmd.Stdin = os.Stdin",
                "    cmd.Stdout = os.Stdout",
                "    cmd.Stderr = os.Stderr",
                "    err := cmd.Run()",
                "    code, ok := _meme_spawn_exit_code(err)",
                "    if !ok {",
                "        return nil",
                "    }",
                "    return &code",
                "}",
                "",
            ]
        )

    if gen.uses_current_dir:
        gen.uses_os = True
        gen.uses_fmt = True
        helpers.extend(
            [
                "func _meme_current_dir() string {",
                "    d, err := os.Getwd()",
                "    if err != nil {",
                '        fmt.Println("Error getting current directory")',
                "        os.Exit(1)",
                "    }",
                "    return d",
                "}",
                "",
            ]
        )

    if gen.uses_change_dir:
        gen.uses_os = True
        gen.uses_fmt = True
        gen.uses_strings = True
        helpers.extend(
            [
                "func _meme_try_change_dir(path string) bool {",
                "    p := strings.TrimSpace(path)",
                '    if p == "" || strings.IndexByte(p, 0) >= 0 {',
                "        return false",
                "    }",
                "    return os.Chdir(p) == nil",
                "}",
                "",
                "func _meme_change_dir(path string) {",
                "    if !_meme_try_change_dir(path) {",
                '        fmt.Printf("Error changing directory: %s\\n", path)',
                "        os.Exit(1)",
                "    }",
                "}",
                "",
            ]
        )

    if gen.uses_set_env_var:
        gen.uses_os = True
        gen.uses_fmt = True
        gen.uses_strings = True
        helpers.extend(
            [
                "func _meme_set_env_var(name string, val string) {",
                '    if name == "" || strings.Contains(name, "=") || strings.IndexByte(name, 0) >= 0 || strings.IndexByte(val, 0) >= 0 {',
                '        fmt.Printf("Error setting environment variable: %s\\n", name)',
                "        os.Exit(1)",
                "    }",
                "    if err := os.Setenv(name, val); err != nil {",
                '        fmt.Printf("Error setting environment variable: %s\\n", name)',
                "        os.Exit(1)",
                "    }",
                "}",
                "",
            ]
        )

    if gen.uses_read_line_opt or gen.uses_input_helpers:
        gen.uses_os = True
        gen.uses_fmt = True
        gen.uses_strings = True
        helpers.extend(
            [
                "func _meme_read_line_opt(prompt string) *string {",
                '    q := strings.TrimSpace(strings.ToLower(os.Getenv("MEME_QUIET_PROMPTS")))',
                '    quiet := q == "1" || q == "true" || q == "yes"',
                '    if prompt != "" && !quiet {',
                "        fmt.Print(prompt)",
                "    }",
                "    var buf []byte",
                "    var b [1]byte",
                "    for {",
                "        n, err := os.Stdin.Read(b[:])",
                "        if n > 0 {",
                "            buf = append(buf, b[0])",
                "            if b[0] == '\\n' {",
                "                break",
                "            }",
                "        }",
                "        if err != nil || n == 0 {",
                "            break",
                "        }",
                "    }",
                "    if len(buf) == 0 {",
                "        return nil",
                "    }",
                "    if buf[len(buf)-1] == '\\n' {",
                "        buf = buf[:len(buf)-1]",
                "    }",
                "    if len(buf) > 0 && buf[len(buf)-1] == '\\r' {",
                "        buf = buf[:len(buf)-1]",
                "    }",
                "    s := string(buf)",
                "    return &s",
                "}",
                "",
            ]
        )

    # Route helper os.Exit(...) statements through _meme_exit when raw mode is used.
    if gen.uses_raw_mode:
        gen.uses_os = True
        helpers = [re.sub(r"^(\s*)os\.Exit\(", r"\1_meme_exit(", line) for line in helpers]

    need_termios = gen.uses_is_terminal or gen.uses_raw_mode or gen.uses_terminal_size
    if need_termios:
        gen.uses_runtime = True
        gen.uses_syscall = True
        gen.uses_unsafe = True
        helpers.extend(
            [
                "type _memeTermiosLinux struct {",
                "    Iflag  uint32",
                "    Oflag  uint32",
                "    Cflag  uint32",
                "    Lflag  uint32",
                "    Line   uint8",
                "    Cc     [32]uint8",
                "    Ispeed uint32",
                "    Ospeed uint32",
                "}",
                "",
                "type _memeTermiosDarwin struct {",
                "    Iflag  uint64",
                "    Oflag  uint64",
                "    Cflag  uint64",
                "    Lflag  uint64",
                "    Cc     [20]uint8",
                "    Ispeed uint64",
                "    Ospeed uint64",
                "}",
                "",
                "func _meme_is_tty(fd uintptr) bool {",
                '    if runtime.GOOS == "darwin" {',
                "        var t _memeTermiosDarwin",
                "        _, _, errno := syscall.Syscall(syscall.SYS_IOCTL, fd, 0x40487413, uintptr(unsafe.Pointer(&t)))",
                "        return errno == 0",
                "    }",
                "    var t _memeTermiosLinux",
                "    _, _, errno := syscall.Syscall(syscall.SYS_IOCTL, fd, 0x5401, uintptr(unsafe.Pointer(&t)))",
                "    return errno == 0",
                "}",
                "",
            ]
        )

    if gen.uses_raw_mode:
        gen.uses_os = True
        helpers.extend(
            [
                "var _meme_raw_mode_active bool",
                "var _meme_orig_termios_linux _memeTermiosLinux",
                "var _meme_orig_termios_darwin _memeTermiosDarwin",
                "",
                "func _meme_exit_raw_mode() {",
                "    if !_meme_raw_mode_active {",
                "        return",
                "    }",
                "    _meme_raw_mode_active = false",
                "    if !_meme_is_tty(0) {",
                "        return",
                "    }",
                '    if runtime.GOOS == "darwin" {',
                "        t := _meme_orig_termios_darwin",
                "        _, _, _ = syscall.Syscall(syscall.SYS_IOCTL, 0, 0x80487416, uintptr(unsafe.Pointer(&t)))",
                "    } else {",
                "        t := _meme_orig_termios_linux",
                "        _, _, _ = syscall.Syscall(syscall.SYS_IOCTL, 0, 0x5404, uintptr(unsafe.Pointer(&t)))",
                "    }",
                "}",
                "",
                "func _meme_exit(code int) {",
                "    _meme_exit_raw_mode()",
                "    os.Exit(code)",
                "}",
                "",
                "func _meme_enter_raw_mode() {",
                "    if _meme_raw_mode_active || !_meme_is_tty(0) {",
                "        return",
                "    }",
                '    if runtime.GOOS == "darwin" {',
                "        var orig _memeTermiosDarwin",
                "        if _, _, errno := syscall.Syscall(syscall.SYS_IOCTL, 0, 0x40487413, uintptr(unsafe.Pointer(&orig))); errno != 0 {",
                "            return",
                "        }",
                "        raw := orig",
                "        raw.Iflag &^= 0x0002 | 0x0100 | 0x0010 | 0x0020 | 0x0200",
                "        raw.Cflag |= 0x0300",
                "        raw.Lflag &^= 0x0008 | 0x0100 | 0x0400 | 0x0080",
                "        raw.Cc[16] = 1",
                "        raw.Cc[17] = 0",
                "        if _, _, errno := syscall.Syscall(syscall.SYS_IOCTL, 0, 0x80487416, uintptr(unsafe.Pointer(&raw))); errno != 0 {",
                "            return",
                "        }",
                "        _meme_orig_termios_darwin = orig",
                "    } else {",
                "        var orig _memeTermiosLinux",
                "        if _, _, errno := syscall.Syscall(syscall.SYS_IOCTL, 0, 0x5401, uintptr(unsafe.Pointer(&orig))); errno != 0 {",
                "            return",
                "        }",
                "        raw := orig",
                "        raw.Iflag &^= 0x0002 | 0x0100 | 0x0010 | 0x0020 | 0x0400",
                "        raw.Cflag |= 0x0030",
                "        raw.Lflag &^= 0x0008 | 0x0002 | 0x8000 | 0x0001",
                "        raw.Cc[6] = 1",
                "        raw.Cc[5] = 0",
                "        if _, _, errno := syscall.Syscall(syscall.SYS_IOCTL, 0, 0x5404, uintptr(unsafe.Pointer(&raw))); errno != 0 {",
                "            return",
                "        }",
                "        _meme_orig_termios_linux = orig",
                "    }",
                "    _meme_raw_mode_active = true",
                "}",
                "",
            ]
        )

    if gen.uses_is_terminal:
        helpers.extend(
            [
                "func _meme_is_terminal() bool {",
                "    return _meme_is_tty(0) && _meme_is_tty(1)",
                "}",
                "",
            ]
        )

    if gen.uses_terminal_size:
        ts_type = _go_ident("TerminalSize")
        ts_rows = _go_ident("rows")
        ts_cols = _go_ident("cols")
        helpers.extend(
            [
                f"func _meme_terminal_size() *{ts_type} {{",
                "    type _memeWinsize struct {",
                "        Row    uint16",
                "        Col    uint16",
                "        Xpixel uint16",
                "        Ypixel uint16",
                "    }",
                "    var req uintptr = 0x5413",
                '    if runtime.GOOS == "darwin" {',
                "        req = 0x40087468",
                "    }",
                "    for _, fd := range []uintptr{1, 0} {",
                "        if !_meme_is_tty(fd) {",
                "            continue",
                "        }",
                "        var ws _memeWinsize",
                "        if _, _, errno := syscall.Syscall(syscall.SYS_IOCTL, fd, req, uintptr(unsafe.Pointer(&ws))); errno == 0 && ws.Row > 0 && ws.Col > 0 {",
                f"            res := {ts_type}{{{ts_rows}: int64(ws.Row), {ts_cols}: int64(ws.Col)}}",
                "            return &res",
                "        }",
                "    }",
                "    return nil",
                "}",
                "",
            ]
        )

    if gen.uses_file_stat:
        fs_type = _go_ident("FileStat")
        fs_size = _go_ident("size")
        fs_mtime = _go_ident("mtime")
        fs_ctime = _go_ident("ctime")
        fs_is_file = _go_ident("is_file")
        fs_is_dir = _go_ident("is_dir")
        fs_is_symlink = _go_ident("is_symlink")
        helpers.extend(
            [
                "func _meme_stat_ctime(sys any) int64 {",
                "    if sys == nil {",
                "        return 0",
                "    }",
                "    v := reflect.ValueOf(sys)",
                "    if v.Kind() == reflect.Ptr {",
                "        if v.IsNil() {",
                "            return 0",
                "        }",
                "        v = v.Elem()",
                "    }",
                "    if v.Kind() != reflect.Struct {",
                "        return 0",
                "    }",
                '    for _, fname := range []string{"Ctim", "Ctimespec"} {',
                "        f := v.FieldByName(fname)",
                "        if f.IsValid() && f.Kind() == reflect.Struct {",
                '            sec := f.FieldByName("Sec")',
                "            if sec.IsValid() {",
                "                switch sec.Kind() {",
                "                case reflect.Int, reflect.Int8, reflect.Int16, reflect.Int32, reflect.Int64:",
                "                    return sec.Int()",
                "                case reflect.Uint, reflect.Uint8, reflect.Uint16, reflect.Uint32, reflect.Uint64:",
                "                    return int64(sec.Uint())",
                "                }",
                "            }",
                "        }",
                "    }",
                "    return 0",
                "}",
                "",
                f"func _meme_file_stat(path string) *{fs_type} {{",
                "    p := strings.TrimSpace(path)",
                '    if p == "" || strings.ContainsRune(p, 0) {',
                "        return nil",
                "    }",
                "    fi, err := os.Lstat(p)",
                "    if err != nil {",
                "        return nil",
                "    }",
                "    mode := fi.Mode()",
                f"    res := {fs_type}{{",
                f"        {fs_size}: fi.Size(),",
                f"        {fs_mtime}: fi.ModTime().Unix(),",
                f"        {fs_ctime}: _meme_stat_ctime(fi.Sys()),",
                f"        {fs_is_file}: mode.IsRegular(),",
                f"        {fs_is_dir}: mode.IsDir(),",
                f"        {fs_is_symlink}: mode&os.ModeSymlink != 0,",
                "    }",
                "    return &res",
                "}",
                "",
            ]
        )

    if gen.uses_realpath or gen.uses_path_within:
        helpers.extend(
            [
                "func _meme_realpath(path string) *string {",
                "    p := strings.TrimSpace(path)",
                '    if p == "" || strings.ContainsRune(p, 0) {',
                "        return nil",
                "    }",
                "    target := p",
                "    if !filepath.IsAbs(p) {",
                "        wd, err := os.Getwd()",
                "        if err != nil {",
                "            return nil",
                "        }",
                "        realWd, err := filepath.EvalSymlinks(wd)",
                "        if err != nil {",
                "            return nil",
                "        }",
                "        if realWd == string(os.PathSeparator) {",
                "            target = realWd + p",
                "        } else {",
                "            target = realWd + string(os.PathSeparator) + p",
                "        }",
                "    }",
                "    real, err := filepath.EvalSymlinks(target)",
                "    if err != nil {",
                "        return nil",
                "    }",
                "    return &real",
                "}",
                "",
            ]
        )

    if gen.uses_path_within:
        helpers.extend(
            [
                "func _meme_path_within(path string, root string) bool {",
                "    rp := _meme_realpath(path)",
                "    rr := _meme_realpath(root)",
                "    if rp == nil || rr == nil {",
                "        return false",
                "    }",
                "    if *rp == *rr {",
                "        return true",
                "    }",
                '    if *rr == "/" {',
                '        return strings.HasPrefix(*rp, "/")',
                "    }",
                '    return strings.HasPrefix(*rp, *rr+"/")',
                "}",
                "",
            ]
        )

    if gen.uses_monotonic_ms:
        helpers.extend(
            [
                "var _memeMonoStart = time.Now()",
                "",
                "func _meme_monotonic_ms() int64 {",
                "    return time.Since(_memeMonoStart).Milliseconds()",
                "}",
                "",
            ]
        )

    if gen.uses_read_key:
        gen.uses_runtime = True
        gen.uses_syscall = True
        gen.uses_time = True
        gen.uses_unsafe = True
        helpers.extend(
            [
                "const (",
                "    _memePollIn        = 0x0001",
                "    _memePollErr       = 0x0008",
                "    _memePollHup       = 0x0010",
                "    _memePollNval      = 0x0020",
                "    _memeSysPpollAmd64 = 271",
                "    _memeSysPpollArm64 = 73",
                "    _memeSysPpoll386   = 309",
                "    _memeSysPollDarwin = 230",
                ")",
                "",
                "type _memePollFd struct {",
                "    Fd      int32",
                "    Events  int16",
                "    Revents int16",
                "}",
                "",
                "func _meme_wait_stdin(hasTimeout bool, deadline time.Time) (bool, bool) {",
                "    pfd := _memePollFd{Fd: 0, Events: _memePollIn}",
                '    if runtime.GOOS == "linux" {',
                "        var sysNo uintptr",
                '        switch runtime.GOARCH {',
                '        case "amd64":',
                "            sysNo = _memeSysPpollAmd64",
                '        case "arm64", "riscv64":',
                "            sysNo = _memeSysPpollArm64",
                '        case "386":',
                "            sysNo = _memeSysPpoll386",
                "        default:",
                "            return false, false",
                "        }",
                "        for {",
                "            var ts syscall.Timespec",
                "            var tsPtr uintptr",
                "            if hasTimeout {",
                "                rem := time.Until(deadline)",
                "                if rem < 0 {",
                "                    rem = 0",
                "                }",
                "                ts = syscall.NsecToTimespec(rem.Nanoseconds())",
                "                tsPtr = uintptr(unsafe.Pointer(&ts))",
                "            }",
                "            n, _, errno := syscall.Syscall6(sysNo, uintptr(unsafe.Pointer(&pfd)), 1, tsPtr, 0, 8, 0)",
                "            if errno == syscall.EINTR {",
                "                if hasTimeout && !time.Now().Before(deadline) {",
                "                    return false, true",
                "                }",
                "                continue",
                "            }",
                "            if errno != 0 || n == 0 {",
                "                return false, true",
                "            }",
                "            if (pfd.Revents&(_memePollErr|_memePollNval)) != 0 || ((pfd.Revents&_memePollHup) != 0 && (pfd.Revents&_memePollIn) == 0) {",
                "                return false, true",
                "            }",
                "            return true, true",
                "        }",
                '    } else if runtime.GOOS == "darwin" {',
                "        for {",
                "            var waitMs int32 = -1",
                "            if hasTimeout {",
                "                rem := time.Until(deadline)",
                "                if rem <= 0 {",
                "                    waitMs = 0",
                "                } else {",
                "                    ms := int64((rem + time.Millisecond - 1) / time.Millisecond)",
                "                    if ms > 2147483647 {",
                "                        waitMs = 2147483647",
                "                    } else {",
                "                        waitMs = int32(ms)",
                "                    }",
                "                }",
                "            }",
                "            n, _, errno := syscall.Syscall(_memeSysPollDarwin, uintptr(unsafe.Pointer(&pfd)), 1, uintptr(waitMs))",
                "            if errno == syscall.EINTR {",
                "                if hasTimeout && !time.Now().Before(deadline) {",
                "                    return false, true",
                "                }",
                "                continue",
                "            }",
                "            if errno != 0 || n == 0 {",
                "                return false, true",
                "            }",
                "            if (pfd.Revents&(_memePollErr|_memePollNval)) != 0 || ((pfd.Revents&_memePollHup) != 0 && (pfd.Revents&_memePollIn) == 0) {",
                "                return false, true",
                "            }",
                "            return true, true",
                "        }",
                "    }",
                "    return false, false",
                "}",
                "",
                "func _meme_read_byte(hasTimeout bool, timeoutMs int64) (byte, bool) {",
                "    const maxDurationMs int64 = 9223372036854",
                "    var deadline time.Time",
                "    if hasTimeout {",
                "        if timeoutMs < 0 {",
                "            timeoutMs = 0",
                "        }",
                "        if timeoutMs > maxDurationMs {",
                "            hasTimeout = false",
                "        } else {",
                "            deadline = time.Now().Add(time.Duration(timeoutMs) * time.Millisecond)",
                "        }",
                "    }",
                "    ready, supported := _meme_wait_stdin(hasTimeout, deadline)",
                "    if supported && !ready {",
                "        return 0, false",
                "    }",
                "    if !supported && hasTimeout {",
                "        origFlags, _, ferr := syscall.Syscall(syscall.SYS_FCNTL, 0, syscall.F_GETFL, 0)",
                "        if ferr == 0 && (origFlags&syscall.O_NONBLOCK) == 0 && syscall.SetNonblock(0, true) == nil {",
                "            defer syscall.SetNonblock(0, false)",
                "        }",
                "    }",
                "    var b [1]byte",
                "    for {",
                "        n, err := syscall.Read(0, b[:])",
                "        if n == 1 {",
                "            return b[0], true",
                "        }",
                "        if n == 0 && err == nil {",
                "            return 0, false",
                "        }",
                "        if err == syscall.EINTR {",
                "            if hasTimeout && !time.Now().Before(deadline) {",
                "                return 0, false",
                "            }",
                "            continue",
                "        }",
                "        if !supported && (err == syscall.EAGAIN || err == syscall.EWOULDBLOCK) {",
                "            if hasTimeout {",
                "                rem := time.Until(deadline)",
                "                if rem <= 0 {",
                "                    return 0, false",
                "                }",
                "                if rem > time.Millisecond {",
                "                    rem = time.Millisecond",
                "                }",
                "                time.Sleep(rem)",
                "            } else {",
                "                time.Sleep(time.Millisecond)",
                "            }",
                "            continue",
                "        }",
                "        return 0, false",
                "    }",
                "}",
                "",
                "func _meme_read_key(hasTimeout bool, timeoutMs int64) *string {",
                "    b0, ok := _meme_read_byte(hasTimeout, timeoutMs)",
                "    if !ok {",
                "        return nil",
                "    }",
                "    res := func(s string) *string { return &s }",
                "    if b0 == 0x0D || b0 == 0x0A {",
                '        return res("enter")',
                "    }",
                "    if b0 == 0x09 {",
                '        return res("tab")',
                "    }",
                "    if b0 == 0x7F || b0 == 0x08 {",
                '        return res("backspace")',
                "    }",
                "    if b0 == 0x00 {",
                '        return res("ctrl+space")',
                "    }",
                "    if b0 >= 0x01 && b0 <= 0x1A {",
                '        return res("ctrl+" + string(rune(b0+0x60)))',
                "    }",
                "    if b0 == 0x1B {",
                "        b1, ok := _meme_read_byte(true, 25)",
                "        if !ok {",
                '            return res("escape")',
                "        }",
                "        if b1 == 0x5B {",
                "            var seq [16]byte",
                "            slen := 1",
                "            seq[0] = 0x5B",
                "            for slen < 16 {",
                "                nb, ok := _meme_read_byte(true, 25)",
                "                if !ok {",
                "                    break",
                "                }",
                "                seq[slen] = nb",
                "                slen++",
                "                if nb >= 0x40 && nb <= 0x7E {",
                "                    break",
                "                }",
                "            }",
                "            if slen == 1 {",
                '                return res("alt+[")',
                "            }",
                "            switch string(seq[:slen]) {",
                *[f'            case "{seq}": return res("{name}")' for seq, name in CSI_KEY_TABLE],
                "            default:",
                '                return res("unknown")',
                "            }",
                "        }",
                "        if b1 == 0x4F {",
                f"            b2, ok := _meme_read_byte(true, {READ_KEY_ESC_TIMEOUT_MS})",
                "            if !ok {",
                '                return res("alt+O")',
                "            }",
                "            switch b2 {",
                *[f"            case '{ch}': return res(\"{name}\")" for ch, name in SS3_KEY_TABLE],
                "            default:",
                '                return res("unknown")',
                "            }",
                "        }",
                "        if b1 >= 0x20 && b1 <= 0x7E {",
                '            return res("alt+" + string(byte(b1)))',
                "        }",
                '        return res("unknown")',
                "    }",
                "    if b0 >= 0x20 && b0 <= 0x7E {",
                "        return res(string(byte(b0)))",
                "    }",
                "    if b0 >= 0xC2 && b0 <= 0xF4 {",
                "        need := 4",
                "        if b0 <= 0xDF {",
                "            need = 2",
                "        } else if b0 <= 0xEF {",
                "            need = 3",
                "        }",
                "        var u [4]byte",
                "        u[0] = b0",
                "        for i := 1; i < need; i++ {",
                "            nb, ok := _meme_read_byte(true, 25)",
                "            if !ok || (nb&0xC0) != 0x80 {",
                '                return res("unknown")',
                "            }",
                "            u[i] = nb",
                "        }",
                "        var cp uint32",
                "        if need == 2 {",
                "            cp = (uint32(u[0]&0x1F) << 6) | uint32(u[1]&0x3F)",
                "            if cp < 0x80 || cp > 0x7FF {",
                '                return res("unknown")',
                "            }",
                "        } else if need == 3 {",
                "            cp = (uint32(u[0]&0x0F) << 12) | (uint32(u[1]&0x3F) << 6) | uint32(u[2]&0x3F)",
                "            if cp < 0x800 || cp > 0xFFFF || (cp >= 0xD800 && cp <= 0xDFFF) {",
                '                return res("unknown")',
                "            }",
                "        } else {",
                "            cp = (uint32(u[0]&0x07) << 18) | (uint32(u[1]&0x3F) << 12) | (uint32(u[2]&0x3F) << 6) | uint32(u[3]&0x3F)",
                "            if cp < 0x10000 || cp > 0x10FFFF {",
                '                return res("unknown")',
                "            }",
                "        }",
                "        return res(string(u[:need]))",
                "    }",
                '    return res("unknown")',
                "}",
                "",
            ]
        )

    if gen.uses_sleep_ms:
        gen.uses_time = True
        helpers.extend(
            [
                "func _meme_sleep_ms(ms int64) {",
                "    if ms <= 0 {",
                "        return",
                "    }",
                "    const maxChunk int64 = 9223372036854",
                "    for ms > 0 {",
                "        chunk := ms",
                "        if chunk > maxChunk {",
                "            chunk = maxChunk",
                "        }",
                "        time.Sleep(time.Duration(chunk) * time.Millisecond)",
                "        ms -= chunk",
                "    }",
                "}",
                "",
            ]
        )

    if gen.uses_math_helpers:
        gen.uses_math = True
        gen.uses_fmt = True
        gen.uses_os = True
        helpers.extend(
            [
                "func _meme_check_i64(r float64, name string) int64 {",
                "    if _meme_math.IsNaN(r) || _meme_math.IsInf(r, 0) || r < -9223372036854775808.0 || r >= 9223372036854775808.0 {",
                "        fmt.Printf(\"Error: %s requires finite value in Int range\\n\", name)",
                "        os.Exit(1)",
                "    }",
                "    return int64(r)",
                "}",
                "func _meme_int_of(x float64) int64 { return _meme_check_i64(x, \"int of\") }",
                "func _meme_floor(x float64) int64 { return _meme_check_i64(_meme_math.Floor(x), \"floor\") }",
                "func _meme_ceil(x float64) int64 { return _meme_check_i64(_meme_math.Ceil(x), \"ceil\") }",
                "func _meme_round(x float64) int64 { return _meme_check_i64(_meme_math.Round(x), \"round\") }",
                "func _meme_abs_int(x int64) int64 {",
                "    if x == _meme_math.MinInt64 {",
                "        fmt.Println(\"Error: integer overflow in abs\")",
                "        os.Exit(1)",
                "    }",
                "    if x < 0 {",
                "        return -x",
                "    }",
                "    return x",
                "}",
                "func _meme_min_int(a int64, b int64) int64 { if a < b { return a }; return b }",
                "func _meme_max_int(a int64, b int64) int64 { if a > b { return a }; return b }",
                "func _meme_min_float(a float64, b float64) float64 {",
                "    if _meme_math.IsNaN(a) { return a }",
                "    if _meme_math.IsNaN(b) { return b }",
                "    if a == 0.0 && b == 0.0 {",
                "        if _meme_math.Signbit(a) { return a }",
                "        return b",
                "    }",
                "    if a < b { return a }",
                "    return b",
                "}",
                "func _meme_max_float(a float64, b float64) float64 {",
                "    if _meme_math.IsNaN(a) { return a }",
                "    if _meme_math.IsNaN(b) { return b }",
                "    if a == 0.0 && b == 0.0 {",
                "        if _meme_math.Signbit(a) { return b }",
                "        return a",
                "    }",
                "    if a > b { return a }",
                "    return b",
                "}",
                "func _meme_clamp_int(x int64, lo int64, hi int64) int64 {",
                "    if lo > hi { fmt.Println(\"Error: clamp requires low <= high\"); os.Exit(1) }",
                "    if x < lo { return lo }",
                "    if x > hi { return hi }",
                "    return x",
                "}",
                "func _meme_clamp_float(x float64, lo float64, hi float64) float64 {",
                "    if _meme_math.IsNaN(lo) || _meme_math.IsNaN(hi) || lo > hi { fmt.Println(\"Error: clamp requires low <= high\"); os.Exit(1) }",
                "    if x < lo { return lo }",
                "    if x > hi { return hi }",
                "    return x",
                "}",
                "func _meme_sqrt(x float64) float64 {",
                "    if _meme_math.IsNaN(x) || x < 0.0 { fmt.Println(\"Error: sqrt requires non-negative value\"); os.Exit(1) }",
                "    return _meme_math.Sqrt(x)",
                "}",
                "func _meme_log(x float64) float64 {",
                "    if _meme_math.IsNaN(x) || x <= 0.0 { fmt.Println(\"Error: log requires positive value\"); os.Exit(1) }",
                "    return _meme_math.Log(x)",
                "}",
                "func _meme_pow(a float64, b float64) float64 {",
                "    if _meme_math.IsNaN(a) || _meme_math.IsNaN(b) || (a == 0.0 && b < 0.0) || (a < 0.0 && (_meme_math.IsInf(b, 0) || _meme_math.Floor(b) != b)) {",
                "        fmt.Println(\"Error: pow domain or range error\"); os.Exit(1)",
                "    }",
                "    r := _meme_math.Pow(a, b)",
                "    if _meme_math.IsNaN(r) || _meme_math.IsInf(r, 0) { fmt.Println(\"Error: pow domain or range error\"); os.Exit(1) }",
                "    return r",
                "}",
                "func _meme_exp(x float64) float64 {",
                "    if _meme_math.IsNaN(x) { fmt.Println(\"Error: exp overflow or domain error\"); os.Exit(1) }",
                "    r := _meme_math.Exp(x)",
                "    if _meme_math.IsNaN(r) || _meme_math.IsInf(r, 0) { fmt.Println(\"Error: exp overflow or domain error\"); os.Exit(1) }",
                "    return r",
                "}",
                "func _meme_hypot(a float64, b float64) float64 {",
                "    r := _meme_math.Hypot(a, b)",
                "    if _meme_math.IsNaN(r) || _meme_math.IsInf(r, 0) { fmt.Println(\"Error: hypot overflow\"); os.Exit(1) }",
                "    return r",
                "}",
                "",
            ]
        )

    # Collect required imports in sorted order
    imports: list[str] = []
    if gen.uses_bytes:
        imports.append('"bytes"')
    if gen.uses_crypto_rand:
        imports.append('"crypto/rand"')
    if gen.uses_sha256:
        imports.append('"crypto/sha256"')
        gen.uses_fmt = True
    if gen.uses_encoding_hex:
        imports.append('"encoding/hex"')
    if gen.uses_base64:
        imports.append('"encoding/base64"')
    if gen.uses_binary:
        imports.append('"encoding/binary"')
    if gen.uses_json:
        imports.append('"encoding/json"')
    if gen.uses_errors:
        imports.append('"errors"')
    if gen.uses_fmt:
        imports.append('"fmt"')
    if gen.uses_io:
        imports.append('"io"')
    if gen.uses_math:
        imports.append('_meme_math "math"')
    if gen.uses_os:
        imports.append('"os"')
    if gen.uses_exec:
        imports.append('"os/exec"')
    if gen.uses_signal:
        imports.append('"os/signal"')
    if gen.uses_filepath:
        imports.append('"path/filepath"')
    if gen.uses_reflect:
        imports.append('"reflect"')
    if gen.uses_runtime:
        imports.append('"runtime"')
    if gen.uses_slices:
        imports.append('"slices"')
    if gen.uses_sort:
        imports.append('"sort"')
    if gen.uses_strconv:
        imports.append('"strconv"')
    if gen.uses_strings:
        imports.append('"strings"')
    if gen.uses_utf8:
        imports.append('"unicode/utf8"')
    if gen.uses_syscall:
        imports.append('"syscall"')
    if gen.uses_time:
        imports.append('"time"')
    if gen.uses_unsafe:
        imports.append('"unsafe"')

    out: list[str] = ["package main", ""]
    if imports:
        out.append("import (")
        for imp in sorted(imports):
            out.append(f"    {imp}")
        out.append(")")
        out.append("")

    if record_blocks:
        out.extend(record_blocks)

    if helpers:
        out.extend(helpers)

    if fn_blocks:
        out.extend(fn_blocks)

    out.append("func main() {")
    if gen.uses_raw_mode:
        out.append("    defer _meme_exit_raw_mode()")
    if main_lines:
        out.extend(main_lines)
    out.append("}")
    out.append("")

    raw_code = "\n".join(out)
    try:
        proc = subprocess.run(
            ["gofmt"],
            input=raw_code,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout
    except Exception:
        pass
    return raw_code
