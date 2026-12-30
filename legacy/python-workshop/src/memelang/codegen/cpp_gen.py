"""Deterministic C++20 (`g++ -std=c++20`) code generator for Memelang ProgramIR."""

from __future__ import annotations

import json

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
    IsLowerExpr,
    IsTerminalExpr,
    IsUpperExpr,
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


_CPP_KEYWORDS = {
    "alignas", "alignof", "and", "and_eq", "asm", "auto", "bitand", "bitor",
    "bool", "break", "case", "catch", "char", "char8_t", "char16_t", "char32_t",
    "class", "compl", "concept", "const", "consteval", "constexpr", "constinit",
    "const_cast", "continue", "co_await", "co_return", "co_yield", "decltype",
    "default", "delete", "do", "double", "dynamic_cast", "else", "enum", "explicit",
    "export", "extern", "false", "float", "for", "friend", "goto", "if", "inline",
    "int", "long", "mutable", "namespace", "new", "noexcept", "not", "not_eq",
    "nullptr", "operator", "or", "or_eq", "private", "protected", "public",
    "register", "reinterpret_cast", "requires", "return", "short", "signed",
    "sizeof", "static", "static_assert", "static_cast", "struct", "switch",
    "template", "this", "thread_local", "throw", "true", "try", "typedef",
    "typeid", "typename", "union", "unsigned", "using", "virtual", "void",
    "volatile", "wchar_t", "while", "xor", "xor_eq", "main",
    "stdin", "stdout", "stderr",
    "fabs", "copysign", "isnan", "isinf", "isfinite", "signbit", "floor",
    "ceil", "round", "sqrt", "log", "exp", "pow", "hypot", "tanh", "sin",
    "cos", "atan2",
}


def _escape_cpp_str(val: str) -> str:
    return escape_str(val, "cpp")


def _cpp_ident(name: str) -> str:
    validate_ident(name)
    return f"meme_{name}" if name in _CPP_KEYWORDS or name.startswith("_meme_") else name


def _is_record_name(name: str, records: set[str] | None = None) -> bool:
    if records is not None:
        return name in records
    return name not in ("Int", "Float", "Bool", "String", "Void") and not any(
        name.startswith(p) for p in ("List<", "Map<", "Set<", "Optional<")
    )


def _cpp_type(meme_type: MemeType | str, records: set[str] | None = None) -> str:
    if meme_type.startswith("List<") and meme_type.endswith(">"):
        inner = meme_type[5:-1]
        return f"_MemeCow<std::vector<{_cpp_type(inner, records)}>>"
    if meme_type.startswith("Optional<") and meme_type.endswith(">"):
        inner = meme_type[9:-1]
        return f"std::optional<{_cpp_type(inner, records)}>"
    map_t = _map_types_of(meme_type)
    if map_t is not None:
        return f"_MemeCow<std::unordered_map<{_cpp_type(map_t[0], records)}, {_cpp_type(map_t[1], records)}>>"
    set_t = _set_type_of(meme_type)
    if set_t is not None:
        return f"_MemeCow<std::set<{_cpp_type(set_t, records)}>>"
    mapping = {
        "Int": "long long",
        "Float": "double",
        "Bool": "bool",
        "String": "std::string",
        "Bytes": "std::vector<uint8_t>",
        "FloatBuffer": "_MemeFloatBuffer",
        "Void": "void",
    }
    if meme_type in mapping:
        return mapping[meme_type]
    return _cpp_ident(meme_type)


class _CppGen(BaseGen):
    def __init__(self) -> None:
        self.uses_random = False
        self.uses_csprng = False
        self.uses_input = False
        self.uses_str_helpers = False
        self.uses_bytes = False
        self.uses_base64 = False
        self.uses_fbuf = False
        self.uses_fbuf_bytes = False
        self.uses_sha256_file = False
        self.uses_json_io = False
        self.uses_file_io = False
        self.uses_list_remove = False
        self.uses_parse_int_or_else = False
        self.uses_is_digit = False
        self.uses_is_letter = False
        self.uses_is_upper = False
        self.uses_is_lower = False
        self.uses_format_float = False
        self.uses_sha256 = False
        self.uses_argv = False
        self.uses_json_list_opt = False
        self.uses_optional_helpers = False
        self.uses_json_records = False
        self.uses_json_write = False
        self.uses_run_command = False
        self.uses_run_interactive = False
        self.uses_current_dir = False
        self.uses_change_dir = False
        self.uses_set_env_var = False
        self.uses_read_line_opt = False
        self.uses_raw_mode = False
        self.uses_terminal_size = False
        self.uses_file_stat = False
        self.uses_realpath = False
        self.uses_path_within = False
        self.uses_monotonic_ms = False
        self.uses_read_key = False
        self.uses_sleep_ms = False
        self.uses_math_helpers = False
        self.json_records_read: set[str] = set()
        self.json_record_lists_read: set[str] = set()
        self.json_records_write: set[str] = set()
        self._match_counter = 0
        self.func_returns: dict[str, MemeType] = {}
        self.records: dict[str, dict[str, MemeType]] = {}

    def gen_expr(self, expr: IRExpr, scope: dict[str, MemeType]) -> str:
        if isinstance(expr, LiteralExpr):
            if expr.data_type == "Bool":
                return "true" if expr.value else "false"
            if expr.data_type == "Int":
                return f"{expr.value}LL"
            if expr.data_type == "Float":
                s = repr(float(expr.value))  # type: ignore[arg-type]
                if "." not in s and "e" not in s and "E" not in s:
                    s += ".0"
                return s
            if expr.data_type == "String":
                s_val = str(expr.value)
                if "\x00" in s_val:
                    byte_len = len(s_val.encode("utf-8"))
                    return f"std::string({_escape_cpp_str(s_val)}, {byte_len})"
                return f"std::string({_escape_cpp_str(s_val)})"

        if isinstance(expr, ListLiteralExpr):
            el_cpp = _cpp_type(expr.element_type)
            if not expr.elements:
                return f"_MemeCow<std::vector<{el_cpp}>>{{}}"
            inner = ", ".join(self.gen_expr(e, scope) for e in expr.elements)
            return f"_MemeCow<std::vector<{el_cpp}>>(std::vector<{el_cpp}>{{{inner}}})"

        if isinstance(expr, VarRefExpr):
            return _cpp_ident(expr.name)

        if isinstance(expr, RandomIntExpr):
            self.uses_random = True
            return f"_meme_rand_int({self.gen_expr(expr.min_val, scope)}, {self.gen_expr(expr.max_val, scope)})"

        if isinstance(expr, RandomListExpr):
            self.uses_random = True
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
            if expr.op == "%" and self.infer_type(expr.left, scope) == "Float":
                return f"std::fmod({left}, {right})"
            op_map = {"and": "&&", "or": "||", "//": "/"}
            cpp_op = op_map.get(expr.op, expr.op)
            return f"({left} {cpp_op} {right})"

        if isinstance(expr, ListLengthExpr):
            return f"static_cast<long long>(({self.gen_expr(expr.target, scope)}).read().size())"

        if isinstance(expr, ListIndexExpr):
            tgt_t = self.infer_type(expr.target, scope)
            if tgt_t == "Bytes":
                self.uses_bytes = True
                return f"_meme_bytes_get({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.index, scope)})"
            if tgt_t == "FloatBuffer":
                self.uses_fbuf = True
                return f"_meme_fbuf_get({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.index, scope)})"
            if tgt_t.startswith("Map<"):
                return f"({self.gen_expr(expr.target, scope)}).read().at({self.gen_expr(expr.index, scope)})"
            indexed = f"({self.gen_expr(expr.target, scope)}).read().at(static_cast<std::size_t>({self.gen_expr(expr.index, scope)}))"
            if self.infer_type(expr, scope) == "Bool":
                return f"static_cast<bool>({indexed})"
            return indexed

        if isinstance(expr, CallExpr):
            args = ", ".join(self.gen_expr(a, scope) for a in expr.args)
            return f"{_cpp_ident(expr.func_name)}({args})"

        if isinstance(expr, ReadInputExpr):
            self.uses_input = True
            raw = f"_meme_read_line({_escape_cpp_str(expr.prompt)})"
            if expr.target_type == "Int":
                return f"_meme_parse_int({raw})"
            if expr.target_type == "Float":
                return f"_meme_parse_float({raw})"
            if expr.target_type == "Bool":
                return f"_meme_parse_bool({raw})"
            return raw

        if isinstance(expr, StrEndsWithExpr):
            self.uses_str_helpers = True
            return f"_meme_ends_with_ci({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.suffix, scope)})"

        if isinstance(expr, StrStartsWithExpr):
            self.uses_str_helpers = True
            return f"_meme_starts_with({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.prefix, scope)})"

        if isinstance(expr, StrContainsExpr):
            return f"({self.gen_expr(expr.target, scope)}.find({self.gen_expr(expr.substring, scope)}) != std::string::npos)"

        if isinstance(expr, StringReplaceExpr):
            self.uses_str_helpers = True
            return f"_meme_str_replace({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.old, scope)}, {self.gen_expr(expr.new, scope)})"

        if isinstance(expr, StringUpperExpr):
            self.uses_str_helpers = True
            return f"_meme_str_upper({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, StringLowerExpr):
            self.uses_str_helpers = True
            return f"_meme_str_lower({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, StringTrimExpr):
            self.uses_str_helpers = True
            return f"_meme_trim({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, StringSplitExpr):
            self.uses_str_helpers = True
            return f"_meme_str_split({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.separator, scope)})"

        if isinstance(expr, StringJoinExpr):
            self.uses_str_helpers = True
            return f"_meme_str_join({self.gen_expr(expr.items, scope)}, {self.gen_expr(expr.separator, scope)})"

        if isinstance(expr, StringIndexOfExpr):
            self.uses_str_helpers = True
            return f"_meme_str_index_of({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.substring, scope)})"

        if isinstance(expr, StringCharAtExpr):
            self.uses_str_helpers = True
            return f"_meme_char_at({self.gen_expr(expr.target, scope)}, {self.gen_expr(expr.index, scope)})"

        if isinstance(expr, StringLengthExpr):
            self.uses_str_helpers = True
            tgt = self.gen_expr(expr.target, scope)
            return f"_meme_str_len({tgt})"

        if isinstance(expr, StringSliceExpr):
            self.uses_str_helpers = True
            tgt = self.gen_expr(expr.target, scope)
            start = self.gen_expr(expr.start, scope)
            end = self.gen_expr(expr.end, scope)
            return f"_meme_str_slice({tgt}, {start}, {end})"

        if isinstance(expr, ParseIntExpr):
            self.uses_input = True
            return f"_meme_parse_int({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, ParseIntOrDefaultExpr):
            self.uses_parse_int_or_else = True
            tgt = self.gen_expr(expr.target, scope)
            dflt = self.gen_expr(expr.default_val, scope)
            return f"_meme_parse_int_or_else({tgt}, [&]() -> long long {{ return {dflt}; }})"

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
            return f"std::to_string({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, FormatFloatExpr):
            self.uses_format_float = True
            tgt = self.gen_expr(expr.target, scope)
            dec = self.gen_expr(expr.decimals, scope)
            return f"_meme_format_float({tgt}, {dec})"

        if isinstance(expr, FloatOfExpr):
            return f"static_cast<double>({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, IntOfExpr):
            self.uses_math_helpers = True
            return f"_meme_int_of({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, MathConstExpr):
            return "3.14159265358979323846"

        if isinstance(expr, MathFuncExpr):
            fn = expr.func
            arg_codes = [self.gen_expr(a, scope) for a in expr.args]
            if fn == "abs":
                at = self.infer_type(expr.args[0], scope)
                if at == "Int":
                    self.uses_math_helpers = True
                    return f"_meme_abs_int({arg_codes[0]})"
                return f"std::fabs({arg_codes[0]})"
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
            if fn in ("tanh", "sin", "cos"):
                return f"std::{fn}({arg_codes[0]})"
            if fn == "atan2":
                return f"std::atan2({arg_codes[0]}, {arg_codes[1]})"
            raise ValueError(f"Unsupported math function: {fn}")

        if isinstance(expr, NumberOfExpr):
            self.uses_str_helpers = True
            tgt = self.gen_expr(expr.target, scope)
            return f"_meme_number_of({tgt})"

        if isinstance(expr, CharacterOfExpr):
            self.uses_str_helpers = True
            tgt = self.gen_expr(expr.target, scope)
            return f"_meme_character_of({tgt})"

        if isinstance(expr, Sha256Expr):
            self.uses_sha256 = True
            tgt = self.gen_expr(expr.target, scope)
            if self.infer_type(expr.target, scope) == "Bytes":
                self.uses_bytes = True
                return f"_meme_sha256_bytes({tgt})"
            return f"_meme_sha256({tgt})"

        if isinstance(expr, CurrentEpochExpr):
            return "static_cast<long long>(std::chrono::duration_cast<std::chrono::seconds>(std::chrono::system_clock::now().time_since_epoch()).count())"

        if isinstance(expr, EnvVarExpr):
            v = self.gen_expr(expr.var_name, scope)
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope)
                return f"([&]() -> std::string {{ const char* _ev = std::getenv(({v}).c_str()); return _ev != nullptr ? std::string(_ev) : ({d}); }})()"
            return f"([&]() -> std::optional<std::string> {{ const char* _ev = std::getenv(({v}).c_str()); return _ev != nullptr ? std::optional<std::string>(std::string(_ev)) : std::nullopt; }})()"

        if isinstance(expr, ReadJsonListExpr):
            if expr.element_type not in ("Int", "Float", "String", "Bool"):
                raise ValueError(f"Unsupported ReadJsonList element type: {expr.element_type!r}")
            self.uses_str_helpers = True
            self.uses_json_io = True
            if expr.default_val is not None:
                self.uses_json_list_opt = True
                call = f"_meme_read_json_list_{expr.element_type.lower()}_opt({self.gen_expr(expr.filepath, scope)})"
                if not isinstance(expr.default_val, OptionalNoneExpr):
                    d = self.gen_expr(expr.default_val, scope)
                    return f"({call}.value_or({d}))"
                return call
            return f"_meme_read_json_list_{expr.element_type.lower()}({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadJsonRecordExpr):
            self.uses_json_records = True
            self.uses_str_helpers = True
            self.json_records_read.add(expr.record_name)
            p = self.gen_expr(expr.filepath, scope)
            call = f"_meme_read_json_record_{_cpp_ident(expr.record_name)}({p})"
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope)
                return f"({call}.value_or({d}))"
            return call

        if isinstance(expr, ReadJsonRecordsExpr):
            self.uses_json_records = True
            self.uses_str_helpers = True
            self.json_record_lists_read.add(expr.record_name)
            p = self.gen_expr(expr.filepath, scope)
            call = f"_meme_read_json_records_{_cpp_ident(expr.record_name)}({p})"
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                d = self.gen_expr(expr.default_val, scope)
                return f"({call}.value_or({d}))"
            return call

        if isinstance(expr, FileExistsExpr):
            self.uses_str_helpers = True
            self.uses_file_io = True
            return f"_meme_file_exists({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadFileStringExpr):
            self.uses_str_helpers = True
            self.uses_file_io = True
            if expr.default_val is not None:
                call = f"_meme_read_file_string_opt({self.gen_expr(expr.filepath, scope)})"
                if not isinstance(expr.default_val, OptionalNoneExpr):
                    d = self.gen_expr(expr.default_val, scope)
                    return f"({call}.value_or({d}))"
                return call
            return f"_meme_read_file_string({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadFileLinesExpr):
            self.uses_str_helpers = True
            self.uses_file_io = True
            if expr.default_val is not None:
                call = f"_meme_read_file_lines_opt({self.gen_expr(expr.filepath, scope)})"
                if not isinstance(expr.default_val, OptionalNoneExpr):
                    d = self.gen_expr(expr.default_val, scope)
                    return f"({call}.value_or({d}))"
                return call
            return f"_meme_read_file_lines({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ListFilesExpr):
            self.uses_str_helpers = True
            self.uses_file_io = True
            return f"_meme_list_files({self.gen_expr(expr.path, scope)})"

        if isinstance(expr, ArgCountExpr):
            self.uses_argv = True
            return "static_cast<long long>(_meme_argv().size())"

        if isinstance(expr, ArgAtExpr):
            self.uses_argv = True
            return f"_meme_arg_at({self.gen_expr(expr.index, scope)})"

        if isinstance(expr, RecordLiteralExpr):
            rec_def = self.records.get(expr.record_name)
            if rec_def:
                field_map = {f.name: f.value for f in expr.fields}
                ordered_fields = [
                    (fname, field_map[fname]) for fname in rec_def if fname in field_map
                ]
            else:
                ordered_fields = [(f.name, f.value) for f in expr.fields]
            fields = ", ".join(
                f".{_cpp_ident(fname)} = {self.gen_expr(fval, scope)}"
                for fname, fval in ordered_fields
            )
            return f"{_cpp_ident(expr.record_name)}{{ {fields} }}"

        if isinstance(expr, RecordFieldExpr):
            return f"{self.gen_expr(expr.target, scope)}.{_cpp_ident(expr.field_name)}"

        if isinstance(expr, MapLiteralExpr):
            map_t = _cpp_type(f"Map<{expr.key_type}, {expr.value_type}>")
            if not expr.entries:
                return f"{map_t}{{}}"
            k_cpp = _cpp_type(expr.key_type)
            v_cpp = _cpp_type(expr.value_type)
            entries_str = ", ".join(
                f"{{{self.gen_expr(e.key, scope)}, {self.gen_expr(e.value, scope)}}}"
                for e in expr.entries
            )
            return f"{map_t}(std::unordered_map<{k_cpp}, {v_cpp}>{{{entries_str}}})"

        if isinstance(expr, MapGetExpr):
            tgt = self.gen_expr(expr.target, scope)
            k = self.gen_expr(expr.key, scope)
            if expr.default_val is not None:
                def_val = self.gen_expr(expr.default_val, scope)
                return f"([&]() {{ const auto& _m = ({tgt}).read(); auto _k = {k}; auto _it = _m.find(_k); return _it != _m.end() ? _it->second : ({def_val}); }}())"
            return f"({tgt}).read().at({k})"

        if isinstance(expr, MapHasKeyExpr):
            tgt = self.gen_expr(expr.target, scope)
            k = self.gen_expr(expr.key, scope)
            return f"(({tgt}).read().count({k}) > 0)"

        if isinstance(expr, OptionalNoneExpr):
            return "std::nullopt"

        if isinstance(expr, OptionalWrapExpr):
            return f"std::make_optional({self.gen_expr(expr.value, scope)})"

        if isinstance(expr, OptionalIsNothingExpr):
            tgt = self.gen_expr(expr.target, scope)
            if expr.negated:
                return f"({tgt}.has_value())"
            return f"(!{tgt}.has_value())"

        if isinstance(expr, OptionalUnwrapExpr):
            self.uses_optional_helpers = True
            return f"_meme_unwrap({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, OptionalUnwrapOrDefaultExpr):
            self.uses_optional_helpers = True
            tgt = self.gen_expr(expr.target, scope)
            dflt = self.gen_expr(expr.default_val, scope)
            return f"_meme_unwrap_or_else({tgt}, [&]() {{ return {dflt}; }})"

        if isinstance(expr, EmptySetExpr):
            return f"{_cpp_type(f'Set<{expr.element_type}>')}{{}}"

        if isinstance(expr, SetLiteralExpr):
            if not expr.elements:
                return f"{_cpp_type(f'Set<{expr.element_type}>')}{{}}"
            elems = ", ".join(self.gen_expr(e, scope) for e in expr.elements)
            return f"{_cpp_type(f'Set<{expr.element_type}>')}(std::set<{_cpp_type(expr.element_type)}>{{{elems}}})"

        if isinstance(expr, SetContainsExpr):
            return f"(({self.gen_expr(expr.target, scope)}).read().contains({self.gen_expr(expr.value, scope)}))"

        if isinstance(expr, SetLengthExpr):
            return f"(static_cast<long long>(({self.gen_expr(expr.target, scope)}).read().size()))"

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
            self.uses_str_helpers = True
            self.uses_change_dir = True
            return f"_meme_try_change_dir({self.gen_expr(expr.path, scope)})"

        if isinstance(expr, ReadLineOptExpr):
            self.uses_read_line_opt = True
            call = f"_meme_read_line_opt({_escape_cpp_str(expr.prompt)})"
            if expr.default_val is not None and not isinstance(expr.default_val, OptionalNoneExpr):
                self.uses_optional_helpers = True
                d = self.gen_expr(expr.default_val, scope)
                return f"_meme_unwrap_or_else({call}, [&]() {{ return {d}; }})"
            return call

        if isinstance(expr, IsTerminalExpr):
            return "(static_cast<bool>(::isatty(STDIN_FILENO) && ::isatty(STDOUT_FILENO)))"

        if isinstance(expr, TerminalSizeExpr):
            self.uses_terminal_size = True
            return "_meme_terminal_size()"

        if isinstance(expr, FileStatExpr):
            self.uses_file_stat = True
            return f"_meme_file_stat({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, RealpathExpr):
            self.uses_realpath = True
            return f"_meme_realpath({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, PathWithinExpr):
            self.uses_realpath = True
            self.uses_path_within = True
            return f"_meme_path_within({self.gen_expr(expr.filepath, scope)}, {self.gen_expr(expr.root, scope)})"

        if isinstance(expr, MonotonicMsExpr):
            self.uses_monotonic_ms = True
            return "_meme_monotonic_ms()"

        if isinstance(expr, RandomFloatExpr):
            self.uses_random = True
            if expr.min_val is not None and expr.max_val is not None:
                return f"_meme_rand_float_range({self.gen_expr(expr.min_val, scope)}, {self.gen_expr(expr.max_val, scope)})"
            return "_meme_rand_float()"

        if isinstance(expr, SecureRandomHexExpr):
            self.uses_csprng = True
            return f"_meme_secure_random_hex({self.gen_expr(expr.num_bytes, scope)})"

        if isinstance(expr, SecureRandomIntExpr):
            self.uses_csprng = True
            return f"_meme_secure_random_int({self.gen_expr(expr.min_val, scope)}, {self.gen_expr(expr.max_val, scope)})"

        if isinstance(expr, RandomUuidExpr):
            self.uses_csprng = True
            return "_meme_random_uuid()"

        if isinstance(expr, EmptyBytesExpr):
            self.uses_bytes = True
            return "std::vector<uint8_t>{}"

        if isinstance(expr, BytesOfSizeExpr):
            self.uses_bytes = True
            return f"_meme_bytes_of_size({self.gen_expr(expr.size, scope)})"

        if isinstance(expr, BytesFromStringExpr):
            self.uses_bytes = True
            return f"_meme_bytes_from_string({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, BytesFromListExpr):
            self.uses_bytes = True
            return f"_meme_bytes_from_list({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, StringFromBytesExpr):
            self.uses_bytes = True
            return f"_meme_string_from_bytes({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, BytesToHexExpr):
            self.uses_bytes = True
            return f"_meme_bytes_to_hex({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, BytesLengthExpr):
            self.uses_bytes = True
            return f"static_cast<long long>(({self.gen_expr(expr.target, scope)}).size())"

        if isinstance(expr, BytesSliceExpr):
            self.uses_bytes = True
            return (
                f"_meme_bytes_slice({self.gen_expr(expr.target, scope)}, "
                f"{self.gen_expr(expr.start, scope)}, {self.gen_expr(expr.end, scope)})"
            )

        if isinstance(expr, Sha256FileExpr):
            self.uses_str_helpers = True
            self.uses_file_io = True
            self.uses_sha256 = True
            self.uses_sha256_file = True
            return f"_meme_sha256_file({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadFileBytesExpr):
            self.uses_str_helpers = True
            self.uses_file_io = True
            self.uses_bytes = True
            return f"_meme_read_file_bytes({self.gen_expr(expr.filepath, scope)})"

        if isinstance(expr, ReadFileBytesChunkExpr):
            self.uses_str_helpers = True
            self.uses_file_io = True
            self.uses_bytes = True
            return (
                f"_meme_read_file_bytes_chunk({self.gen_expr(expr.count, scope)}, "
                f"{self.gen_expr(expr.filepath, scope)}, {self.gen_expr(expr.offset, scope)})"
            )

        if isinstance(expr, Base64EncodeExpr):
            self.uses_bytes = True
            self.uses_base64 = True
            return f"_meme_base64_encode({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, Base64DecodeExpr):
            self.uses_bytes = True
            self.uses_base64 = True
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
            self.uses_bytes = True
            self.uses_fbuf = True
            self.uses_fbuf_bytes = True
            return f"_meme_bytes_from_fbuf({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, FloatBufferFromBytesExpr):
            self.uses_bytes = True
            self.uses_fbuf = True
            self.uses_fbuf_bytes = True
            return f"_meme_fbuf_from_bytes({self.gen_expr(expr.target, scope)})"

        if isinstance(expr, FloatBufferLengthExpr):
            self.uses_fbuf = True
            return f"static_cast<long long>(({self.gen_expr(expr.target, scope)}).data.size())"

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
                return "_meme_read_key(false, 0LL)"
            return f"_meme_read_key(true, {self.gen_expr(expr.timeout_ms, scope)})"

        raise TypeError(f"Unsupported IRExpr: {type(expr)!r}")

    def gen_stmt(
        self, stmt: IRStatement, scope: dict[str, MemeType], indent: int = 1
    ) -> list[str]:
        pad = "    " * indent

        if isinstance(stmt, VarDeclStmt):
            val_code = self.gen_expr(stmt.value, scope)
            scope[stmt.name] = stmt.var_type
            return [f"{pad}{_cpp_type(stmt.var_type)} {_cpp_ident(stmt.name)} = {val_code};"]

        if isinstance(stmt, AssignStmt):
            return [f"{pad}{_cpp_ident(stmt.name)} = {self.gen_expr(stmt.value, scope)};"]

        if isinstance(stmt, CompoundAssignStmt):
            return [
                f"{pad}{_cpp_ident(stmt.target)} {stmt.operator}= {self.gen_expr(stmt.value, scope)};"
            ]

        if isinstance(stmt, SortCollectionStmt):
            tgt = _cpp_ident(stmt.target)
            if stmt.direction == "ascending":
                return [f"{pad}{{ auto& _w = {tgt}.write(); std::sort(_w.begin(), _w.end()); }}"]
            return [
                f"{pad}{{ auto& _w = {tgt}.write(); std::sort(_w.begin(), _w.end(), std::greater<>{{}}); }}"
            ]

        if isinstance(stmt, ClampCollectionStmt):
            tgt = _cpp_ident(stmt.target)
            lo = self.gen_expr(stmt.min_val, scope)
            hi = self.gen_expr(stmt.max_val, scope)
            return [
                f"{pad}{{",
                f"{pad}    auto _lo = {lo};",
                f"{pad}    auto _hi = {hi};",
                f"{pad}    if (_lo <= _hi) {{",
                f"{pad}        for (auto& _x : {tgt}.write()) {{ _x = std::clamp(_x, _lo, _hi); }}",
                f"{pad}    }}",
                f"{pad}}}",
            ]

        if isinstance(stmt, FilterCollectionStmt):
            tgt = _cpp_ident(stmt.target)
            iv = _cpp_ident(stmt.item_var)
            sub = dict(scope)
            col_t = scope.get(stmt.target, "List<Int>")
            el_mtype = col_t[5:-1] if col_t.startswith("List<") else "Int"
            sub[stmt.item_var] = el_mtype  # type: ignore[assignment]
            pred = self.gen_expr(stmt.predicate, sub)
            return [
                f"{pad}std::erase_if({tgt}.write(), [&](const {_cpp_type(el_mtype)}& {iv}) {{",  # type: ignore[arg-type]
                f"{pad}    return !({pred});",
                f"{pad}}});",
            ]

        if isinstance(stmt, ListAppendStmt):
            return [f"{pad}{_cpp_ident(stmt.target)}.write().push_back({self.gen_expr(stmt.value, scope)});"]

        if isinstance(stmt, ListInsertStmt):
            tgt = _cpp_ident(stmt.target)
            idx = self.gen_expr(stmt.index, scope)
            val = self.gen_expr(stmt.value, scope)
            return [
                f"{pad}{{",
                f"{pad}    auto _idx = static_cast<std::ptrdiff_t>({idx});",
                f"{pad}    auto _val = {val};",
                f"{pad}    auto& _w = {tgt}.write();",
                f"{pad}    if (_idx < 0) _idx = 0;",
                f"{pad}    if (_idx > static_cast<std::ptrdiff_t>(_w.size())) _idx = static_cast<std::ptrdiff_t>(_w.size());",
                f"{pad}    _w.insert(_w.begin() + _idx, std::move(_val));",
                f"{pad}}}",
            ]

        if isinstance(stmt, ListSetIndexStmt):
            tgt = _cpp_ident(stmt.target)
            idx = self.gen_expr(stmt.index, scope)
            val = self.gen_expr(stmt.value, scope)
            if scope.get(stmt.target) == "Bytes":
                self.uses_bytes = True
                return [f"{pad}_meme_bytes_set({tgt}, {idx}, {val});"]
            if scope.get(stmt.target) == "FloatBuffer":
                self.uses_fbuf = True
                return [f"{pad}_meme_fbuf_set({tgt}, {idx}, {val});"]
            if stmt.nested_index is not None:
                nidx = self.gen_expr(stmt.nested_index, scope)
                return [
                    f"{pad}{{",
                    f"{pad}    auto _idx = static_cast<std::size_t>({idx});",
                    f"{pad}    auto _nidx = static_cast<std::size_t>({nidx});",
                    f"{pad}    auto _val = {val};",
                    f"{pad}    {tgt}.write().at(_idx).write().at(_nidx) = std::move(_val);",
                    f"{pad}}}",
                ]
            return [
                f"{pad}{{",
                f"{pad}    auto _idx = static_cast<std::size_t>({idx});",
                f"{pad}    auto _val = {val};",
                f"{pad}    {tgt}.write().at(_idx) = std::move(_val);",
                f"{pad}}}",
            ]

        if isinstance(stmt, ListRemoveStmt):
            self.uses_list_remove = True
            tgt = _cpp_ident(stmt.target)
            if stmt.index is not None:
                idx = self.gen_expr(stmt.index, scope)
                return [f"{pad}_meme_list_remove({tgt}.write(), {idx});"]
            return [f"{pad}_meme_list_remove_last({tgt}.write());"]

        if isinstance(stmt, FailStmt):
            return [
                f"{pad}std::cout << _meme_fmt({self.gen_expr(stmt.message, scope)}) << \"\\n\";",
                f"{pad}std::exit(1);",
            ]

        if isinstance(stmt, ExitStmt):
            return [
                f"{pad}std::exit(static_cast<int>(({self.gen_expr(stmt.code, scope)}) & 0xFF));"
            ]

        if isinstance(stmt, AssertStmt):
            cond = self.gen_expr(stmt.condition, scope)
            line = stmt.source_line if stmt.source_line is not None else 1
            src_text = stmt.source_text if getattr(stmt, "source_text", None) else format_expr(stmt.condition)
            escaped_src = _escape_cpp_str(src_text)
            return [
                f"{pad}if (!({cond})) {{",
                f"{pad}    std::cerr << \"ASSERT FAILED line \" << {line} << \": \" << {escaped_src} << \"\\n\";",
                f"{pad}    std::exit(1);",
                f"{pad}}}",
            ]

        if isinstance(stmt, (PrintStmt, PrintErrorStmt, PrintRawStmt)):
            stream = "std::cerr" if isinstance(stmt, PrintErrorStmt) else "std::cout"
            suffix = " << std::flush" if isinstance(stmt, PrintRawStmt) else " << '\\n'"
            if not stmt.expressions:
                return [f"{pad}{stream}{suffix};"]
            parts: list[str] = []
            for idx, e in enumerate(stmt.expressions):
                if idx > 0:
                    parts.append('" "')
                parts.append(f"_meme_fmt({self.gen_expr(e, scope)})")
            return [f"{pad}{stream} << {' << '.join(parts)}{suffix};"]

        if isinstance(stmt, EnterRawModeStmt):
            self.uses_raw_mode = True
            return [f"{pad}_meme_enter_raw_mode();"]

        if isinstance(stmt, ExitRawModeStmt):
            self.uses_raw_mode = True
            return [f"{pad}_meme_exit_raw_mode();"]

        if isinstance(stmt, SleepMsStmt):
            self.uses_sleep_ms = True
            return [f"{pad}_meme_sleep_ms({self.gen_expr(stmt.duration_ms, scope)});"]

        if isinstance(stmt, SeedRandomStmt):
            self.uses_random = True
            return [f"{pad}_meme_seed_random({self.gen_expr(stmt.seed, scope)});"]

        if isinstance(stmt, IfStmt):
            lines = [f"{pad}if ({self.gen_expr(stmt.condition, scope)}) {{"]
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
            self._match_counter += 1
            m_var = f"_meme_m{self._match_counter}"
            lines = [f"{pad}{{"]
            if stmt.cases:
                lines.append(f"{pad}    auto {m_var} = {self.gen_expr(stmt.target, scope)};")
                for i, case in enumerate(stmt.cases):
                    kw = "if" if i == 0 else "} else if"
                    lines.append(f"{pad}    {kw} ({m_var} == {self.gen_expr(case.value, scope)}) {{")
                    case_scope = dict(scope)
                    for ch in case.body:
                        lines.extend(self.gen_stmt(ch, case_scope, indent + 2))
                if stmt.default_body:
                    lines.append(f"{pad}    }} else {{")
                    def_scope = dict(scope)
                    for ch in stmt.default_body:
                        lines.extend(self.gen_stmt(ch, def_scope, indent + 2))
                lines.append(f"{pad}    }}")
            elif stmt.default_body:
                lines.append(f"{pad}    (void)({self.gen_expr(stmt.target, scope)});")
                def_scope = dict(scope)
                for ch in stmt.default_body:
                    lines.extend(self.gen_stmt(ch, def_scope, indent + 1))
            else:
                lines.append(f"{pad}    (void)({self.gen_expr(stmt.target, scope)});")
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
                _cpp_ident(stmt.collection)
                if isinstance(col_expr, VarRefExpr)
                else f"({self.gen_expr(col_expr, scope)})"
            )
            item_ident = _cpp_ident(stmt.item_var)
            set_t = _set_type_of(col_t)
            if map_t is not None:
                el_mtype = map_t[0]
                sub[stmt.item_var] = el_mtype  # type: ignore[assignment]
                el_cpp = _cpp_type(el_mtype)  # type: ignore[arg-type]
                lines = [
                    f"{pad}{{",
                    f"{pad}    auto _meme_col = {col_ident};",
                    f"{pad}    std::vector<{el_cpp}> _meme_keys;",
                    f"{pad}    _meme_keys.reserve(_meme_col.read().size());",
                    f"{pad}    for (const auto& _meme_kv : _meme_col.read()) {{ _meme_keys.push_back(_meme_kv.first); }}",
                    f"{pad}    std::sort(_meme_keys.begin(), _meme_keys.end());",
                ]
                if stmt.index_var is not None:
                    sub[stmt.index_var] = "Int"
                    idx_ident = _cpp_ident(stmt.index_var)
                    lines.append(
                        f"{pad}    for (std::size_t _meme_idx = 0; _meme_idx < _meme_keys.size(); ++_meme_idx) {{"
                    )
                    lines.append(
                        f"{pad}        long long {idx_ident} = static_cast<long long>(_meme_idx);"
                    )
                    lines.append(f"{pad}        {el_cpp} {item_ident} = _meme_keys[_meme_idx];")
                else:
                    lines.append(f"{pad}    for ({el_cpp} {item_ident} : _meme_keys) {{")
                for ch in stmt.body:
                    lines.extend(self.gen_stmt(ch, sub, indent + 2))
                lines.append(f"{pad}    }}")
                lines.append(f"{pad}}}")
                return lines
            elif set_t is not None:
                el_mtype = set_t
                sub[stmt.item_var] = el_mtype  # type: ignore[assignment]
                el_cpp = _cpp_type(el_mtype)  # type: ignore[arg-type]
                if stmt.index_var is not None:
                    sub[stmt.index_var] = "Int"
                    idx_ident = _cpp_ident(stmt.index_var)
                    lines = [
                        f"{pad}{{",
                        f"{pad}    auto _meme_col = {col_ident};",
                        f"{pad}    long long {idx_ident} = 0;",
                        f"{pad}    for (const auto& {item_ident} : _meme_col.read()) {{",
                    ]
                    for ch in stmt.body:
                        lines.extend(self.gen_stmt(ch, sub, indent + 2))
                    lines.append(f"{pad}        ++{idx_ident};")
                    lines.append(f"{pad}    }}")
                    lines.append(f"{pad}}}")
                else:
                    lines = [
                        f"{pad}{{",
                        f"{pad}    auto _meme_col = {col_ident};",
                        f"{pad}    for (const auto& {item_ident} : _meme_col.read()) {{",
                    ]
                    for ch in stmt.body:
                        lines.extend(self.gen_stmt(ch, sub, indent + 2))
                    lines.append(f"{pad}    }}")
                    lines.append(f"{pad}}}")
                return lines
            else:
                el_mtype = col_t[5:-1] if col_t.startswith("List<") else "Int"
                sub[stmt.item_var] = el_mtype  # type: ignore[assignment]
                el_cpp = _cpp_type(el_mtype)  # type: ignore[arg-type]
                if stmt.index_var is not None:
                    sub[stmt.index_var] = "Int"
                    idx_ident = _cpp_ident(stmt.index_var)
                    lines = [
                        f"{pad}{{",
                        f"{pad}    auto _meme_col = {col_ident};",
                        f"{pad}    for (std::size_t _meme_idx = 0; _meme_idx < _meme_col.read().size(); ++_meme_idx) {{",
                        f"{pad}        long long {idx_ident} = static_cast<long long>(_meme_idx);",
                        f"{pad}        {el_cpp} {item_ident} = _meme_col.read()[_meme_idx];",
                    ]
                    for ch in stmt.body:
                        lines.extend(self.gen_stmt(ch, sub, indent + 2))
                    lines.append(f"{pad}    }}")
                    lines.append(f"{pad}}}")
                    return lines
                else:
                    lines = [
                        f"{pad}{{",
                        f"{pad}    auto _meme_col = {col_ident};",
                        f"{pad}    for ({el_cpp} {item_ident} : _meme_col.read()) {{",
                    ]
                    for ch in stmt.body:
                        lines.extend(self.gen_stmt(ch, sub, indent + 2))
                    lines.append(f"{pad}    }}")
                    lines.append(f"{pad}}}")
                    return lines

        if isinstance(stmt, ForRangeStmt):
            sub = dict(scope)
            sub[stmt.loop_var] = "Int"
            lv = _cpp_ident(stmt.loop_var)
            s = self.gen_expr(stmt.start, scope)
            e = self.gen_expr(stmt.end, scope)
            lines = [
                f"{pad}for (long long {lv} = ({s}); {lv} <= ({e}); ++{lv}) {{"
            ]
            for ch in stmt.body:
                lines.extend(self.gen_stmt(ch, sub, indent + 1))
            lines.append(f"{pad}}}")
            return lines

        if isinstance(stmt, WhileStmt):
            lines = [f"{pad}while ({self.gen_expr(stmt.condition, scope)}) {{"]
            sub = dict(scope)
            for ch in stmt.body:
                lines.extend(self.gen_stmt(ch, sub, indent + 1))
            lines.append(f"{pad}}}")
            return lines

        if isinstance(stmt, BreakStmt):
            return [f"{pad}break;"]

        if isinstance(stmt, ContinueStmt):
            return [f"{pad}continue;"]

        if isinstance(stmt, ReturnStmt):
            if stmt.value is None:
                return [f"{pad}return;"]
            return [f"{pad}return {self.gen_expr(stmt.value, scope)};"]

        if isinstance(stmt, RecordDefStmt):
            return []

        if isinstance(stmt, RecordSetFieldStmt):
            return [
                f"{pad}{_cpp_ident(stmt.target)}.{_cpp_ident(stmt.field_name)} = {self.gen_expr(stmt.value, scope)};"
            ]

        if isinstance(stmt, MapSetStmt):
            tgt = _cpp_ident(stmt.target)
            k = self.gen_expr(stmt.key, scope)
            v = self.gen_expr(stmt.value, scope)
            return [
                f"{pad}{{",
                f"{pad}    auto _k = {k};",
                f"{pad}    auto _v = {v};",
                f"{pad}    {tgt}.write()[std::move(_k)] = std::move(_v);",
                f"{pad}}}",
            ]

        if isinstance(stmt, SetAddStmt):
            tgt = _cpp_ident(stmt.target)
            val = self.gen_expr(stmt.value, scope)
            return [
                f"{pad}{{",
                f"{pad}    auto _val = {val};",
                f"{pad}    {tgt}.write().insert(std::move(_val));",
                f"{pad}}}",
            ]

        if isinstance(stmt, SetRemoveStmt):
            tgt = _cpp_ident(stmt.target)
            val = self.gen_expr(stmt.value, scope)
            return [
                f"{pad}{{",
                f"{pad}    auto _val = {val};",
                f"{pad}    {tgt}.write().erase(_val);",
                f"{pad}}}",
            ]

        if isinstance(stmt, WriteFileStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            return [
                f"{pad}_meme_write_file({self.gen_expr(stmt.filepath, scope)}, {self.gen_expr(stmt.content, scope)});"
            ]

        if isinstance(stmt, WriteFileBytesStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            self.uses_bytes = True
            return [
                f"{pad}_meme_write_file_bytes({self.gen_expr(stmt.filepath, scope)}, {self.gen_expr(stmt.data, scope)});"
            ]

        if isinstance(stmt, FillFloatBufferStmt):
            self.uses_fbuf = True
            return [
                f"{pad}_meme_fbuf_fill({_cpp_ident(stmt.target)}, {self.gen_expr(stmt.value, scope)});"
            ]

        if isinstance(stmt, WriteJsonStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            self.uses_json_write = True
            self.uses_format_float = True
            tgt_t = self.infer_type(stmt.target, scope)
            fp = self.gen_expr(stmt.filepath, scope)
            tgt = self.gen_expr(stmt.target, scope)
            if tgt_t in self.records:
                self.json_records_write.add(tgt_t)
                return [f"{pad}_meme_write_file({fp}, _meme_serialize_json_record_{_cpp_ident(tgt_t)}({tgt}));"]
            elif tgt_t.startswith("List<") and tgt_t.endswith(">"):
                r_name = tgt_t[5:-1]
                self.json_records_write.add(r_name)
                return [f"{pad}_meme_write_file({fp}, _meme_serialize_json_records_{_cpp_ident(r_name)}({tgt}));"]

        if isinstance(stmt, AppendFileStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            return [
                f"{pad}_meme_append_file({self.gen_expr(stmt.filepath, scope)}, {self.gen_expr(stmt.content, scope)});"
            ]

        if isinstance(stmt, CopyFileStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            return [
                f"{pad}_meme_copy_file({self.gen_expr(stmt.src, scope)}, {self.gen_expr(stmt.dst, scope)});"
            ]

        if isinstance(stmt, MoveFileStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            return [
                f"{pad}_meme_move_file({self.gen_expr(stmt.src, scope)}, {self.gen_expr(stmt.dst, scope)});"
            ]

        if isinstance(stmt, RenameFileStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            return [
                f"{pad}_meme_rename_file({self.gen_expr(stmt.path, scope)}, {self.gen_expr(stmt.new_name, scope)});"
            ]

        if isinstance(stmt, DeleteFileStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            return [
                f"{pad}_meme_delete_file({self.gen_expr(stmt.path, scope)});"
            ]

        if isinstance(stmt, CreateDirectoryStmt):
            self.uses_str_helpers = True
            self.uses_file_io = True
            return [
                f"{pad}_meme_create_directory({self.gen_expr(stmt.path, scope)});"
            ]

        if isinstance(stmt, ChangeDirStmt):
            self.uses_str_helpers = True
            self.uses_change_dir = True
            return [
                f"{pad}_meme_change_dir({self.gen_expr(stmt.path, scope)});"
            ]

        if isinstance(stmt, SetEnvVarStmt):
            self.uses_set_env_var = True
            return [
                f"{pad}_meme_set_env_var({self.gen_expr(stmt.var_name, scope)}, {self.gen_expr(stmt.value, scope)});"
            ]

        if isinstance(stmt, ImportStmt):
            return []

        if isinstance(stmt, TestBlockStmt):
            return []

        if isinstance(stmt, CallStmt):
            args = ", ".join(self.gen_expr(a, scope) for a in stmt.args)
            return [f"{pad}{_cpp_ident(stmt.func_name)}({args});"]

        raise TypeError(f"Unsupported statement inside block: {type(stmt)!r}")

    def gen_func(self, fn: FuncDefStmt) -> list[str]:
        self.func_returns[fn.name] = fn.return_type
        params = ", ".join(f"{_cpp_type(p.param_type)} {_cpp_ident(p.name)}" for p in fn.params)
        fn_scope = {p.name: p.param_type for p in fn.params}
        lines = [f"{_cpp_type(fn.return_type)} {_cpp_ident(fn.name)}({params}) {{"]
        for ch in fn.body:
            lines.extend(self.gen_stmt(ch, fn_scope, indent=1))
        lines.append("}")
        return lines


_CPP_JSON_PARSER_HELPERS = [
    "enum class _MemeJK { Null, Bool, Num, Str, Arr, Obj };",
    "struct _MemeJV {",
    "    _MemeJK kind = _MemeJK::Null;",
    "    bool b = false;",
    "    double num = 0.0;",
    "    bool is_int = false;",
    "    long long i_val = 0;",
    "    std::string s;",
    "    std::vector<_MemeJV> arr;",
    "    std::vector<std::pair<std::string, _MemeJV>> obj;",
    "};",
    "",
    "inline void _meme_skip_ws(const std::string& s, size_t& i) {",
    "    while (i < s.size() && std::isspace(static_cast<unsigned char>(s[i]))) ++i;",
    "}",
    "",
    "inline bool _meme_parse_jv(const std::string& raw, size_t& i, _MemeJV& out, int depth = 0);",
    "",
    "inline bool _meme_parse_jv_str(const std::string& raw, size_t& i, std::string& out) {",
    "    if (i >= raw.size() || raw[i] != '\"') return false;",
    "    ++i;",
    "    out.clear();",
    "    while (i < raw.size() && raw[i] != '\"') {",
    "        if (raw[i] == '\\\\') {",
    "            ++i;",
    "            if (i >= raw.size()) return false;",
    "            char c = raw[i++];",
    "            if (c == '\"') out.push_back('\"');",
    "            else if (c == '\\\\') out.push_back('\\\\');",
    "            else if (c == '/') out.push_back('/');",
    "            else if (c == 'b') out.push_back('\\b');",
    "            else if (c == 'f') out.push_back('\\f');",
    "            else if (c == 'n') out.push_back('\\n');",
    "            else if (c == 'r') out.push_back('\\r');",
    "            else if (c == 't') out.push_back('\\t');",
    "            else if (c == 'u') {",
    "                if (i + 4 > raw.size()) return false;",
    "                unsigned int cp = 0;",
    "                for (int k = 0; k < 4; ++k) {",
    "                    char h = raw[i++];",
    "                    cp <<= 4;",
    "                    if (h >= '0' && h <= '9') cp |= (h - '0');",
    "                    else if (h >= 'a' && h <= 'f') cp |= (h - 'a' + 10);",
    "                    else if (h >= 'A' && h <= 'F') cp |= (h - 'A' + 10);",
    "                    else return false;",
    "                }",
    "                if (cp <= 0x7F) out.push_back(static_cast<char>(cp));",
    "                else if (cp <= 0x7FF) {",
    "                    out.push_back(static_cast<char>(0xC0 | (cp >> 6)));",
    "                    out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));",
    "                } else {",
    "                    out.push_back(static_cast<char>(0xE0 | (cp >> 12)));",
    "                    out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));",
    "                    out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));",
    "                }",
    "            } else return false;",
    "        } else {",
    "            out.push_back(raw[i++]);",
    "        }",
    "    }",
    "    if (i >= raw.size() || raw[i] != '\"') return false;",
    "    ++i;",
    "    return true;",
    "}",
    "",
    "inline bool _meme_parse_jv(const std::string& raw, size_t& i, _MemeJV& out, int depth) {",
    "    if (depth > 512) return false;",
    "    _meme_skip_ws(raw, i);",
    "    if (i >= raw.size()) return false;",
    "    if (raw.compare(i, 4, \"null\") == 0) {",
    "        i += 4; out.kind = _MemeJK::Null; return true;",
    "    }",
    "    if (raw.compare(i, 4, \"true\") == 0) {",
    "        i += 4; out.kind = _MemeJK::Bool; out.b = true; return true;",
    "    }",
    "    if (raw.compare(i, 5, \"false\") == 0) {",
    "        i += 5; out.kind = _MemeJK::Bool; out.b = false; return true;",
    "    }",
    "    if (raw[i] == '\"') {",
    "        out.kind = _MemeJK::Str;",
    "        return _meme_parse_jv_str(raw, i, out.s);",
    "    }",
    "    if (raw[i] == '-' || (raw[i] >= '0' && raw[i] <= '9')) {",
    "        size_t start = i;",
    "        bool has_dot_or_exp = false;",
    "        if (raw[i] == '-') ++i;",
    "        while (i < raw.size() && (raw[i] >= '0' && raw[i] <= '9')) ++i;",
    "        if (i < raw.size() && raw[i] == '.') {",
    "            has_dot_or_exp = true; ++i;",
    "            while (i < raw.size() && (raw[i] >= '0' && raw[i] <= '9')) ++i;",
    "        }",
    "        if (i < raw.size() && (raw[i] == 'e' || raw[i] == 'E')) {",
    "            has_dot_or_exp = true; ++i;",
    "            if (i < raw.size() && (raw[i] == '+' || raw[i] == '-')) ++i;",
    "            while (i < raw.size() && (raw[i] >= '0' && raw[i] <= '9')) ++i;",
    "        }",
    "        std::string num_str = raw.substr(start, i - start);",
    "        try {",
    "            out.kind = _MemeJK::Num;",
    "            out.num = std::stod(num_str);",
    "            if (!has_dot_or_exp) {",
    "                out.is_int = true;",
    "                out.i_val = std::stoll(num_str);",
    "            } else if (std::isfinite(out.num) && out.num >= -9223372036854775808.0 && out.num < 9223372036854775808.0 && out.num == static_cast<double>(static_cast<long long>(out.num))) {",
    "                out.is_int = true;",
    "                out.i_val = static_cast<long long>(out.num);",
    "            } else {",
    "                out.is_int = false;",
    "            }",
    "            return true;",
    "        } catch (...) {",
    "            return false;",
    "        }",
    "    }",
    "    if (raw[i] == '[') {",
    "        ++i;",
    "        out.kind = _MemeJK::Arr;",
    "        out.arr.clear();",
    "        _meme_skip_ws(raw, i);",
    "        if (i < raw.size() && raw[i] == ']') { ++i; return true; }",
    "        while (i < raw.size()) {",
    "            _MemeJV el;",
    "            if (!_meme_parse_jv(raw, i, el, depth + 1)) return false;",
    "            out.arr.push_back(std::move(el));",
    "            _meme_skip_ws(raw, i);",
    "            if (i < raw.size() && raw[i] == ',') { ++i; continue; }",
    "            if (i < raw.size() && raw[i] == ']') { ++i; return true; }",
    "            return false;",
    "        }",
    "        return false;",
    "    }",
    "    if (raw[i] == '{') {",
    "        ++i;",
    "        out.kind = _MemeJK::Obj;",
    "        out.obj.clear();",
    "        _meme_skip_ws(raw, i);",
    "        if (i < raw.size() && raw[i] == '}') { ++i; return true; }",
    "        while (i < raw.size()) {",
    "            _meme_skip_ws(raw, i);",
    "            std::string key;",
    "            if (!_meme_parse_jv_str(raw, i, key)) return false;",
    "            _meme_skip_ws(raw, i);",
    "            if (i >= raw.size() || raw[i] != ':') return false;",
    "            ++i;",
    "            _MemeJV val;",
    "            if (!_meme_parse_jv(raw, i, val, depth + 1)) return false;",
    "            out.obj.emplace_back(std::move(key), std::move(val));",
    "            _meme_skip_ws(raw, i);",
    "            if (i < raw.size() && raw[i] == ',') { ++i; continue; }",
    "            if (i < raw.size() && raw[i] == '}') { ++i; return true; }",
    "            return false;",
    "        }",
    "        return false;",
    "    }",
    "    return false;",
    "}",
    "",
    "inline const _MemeJV* _meme_find_field(const _MemeJV& obj, const std::string& key) {",
    "    if (obj.kind != _MemeJK::Obj) return nullptr;",
    "    for (const auto& pair : obj.obj) {",
    "        if (pair.first == key) return &pair.second;",
    "    }",
    "    return nullptr;",
    "}",
    "",
    "inline std::optional<_MemeJV> _meme_read_json_file(const std::string& path) {",
    "    std::string raw;",
    "    if (!_meme_try_read_file_raw(_meme_resolve_path(path), raw)) return std::nullopt;",
    "    size_t i = 0;",
    "    _MemeJV root;",
    "    if (!_meme_parse_jv(raw, i, root)) return std::nullopt;",
    "    _meme_skip_ws(raw, i);",
    "    if (i < raw.size()) return std::nullopt;",
    "    return root;",
    "}",
    "",
]


def _cpp_json_decode_val(jv_ptr: str, ftype: str, indent: str) -> tuple[str, list[str]]:
    if ftype == "Int":
        return f"{jv_ptr}->i_val", [
            f"{indent}if (!{jv_ptr} || {jv_ptr}->kind != _MemeJK::Num || !{jv_ptr}->is_int) return std::nullopt;",
        ]
    if ftype == "Float":
        return f"{jv_ptr}->num", [
            f"{indent}if (!{jv_ptr} || {jv_ptr}->kind != _MemeJK::Num) return std::nullopt;",
        ]
    if ftype == "String":
        return f"{jv_ptr}->s", [
            f"{indent}if (!{jv_ptr} || {jv_ptr}->kind != _MemeJK::Str) return std::nullopt;",
        ]
    if ftype == "Bool":
        return f"{jv_ptr}->b", [
            f"{indent}if (!{jv_ptr} || {jv_ptr}->kind != _MemeJK::Bool) return std::nullopt;",
        ]
    if ftype.startswith("Optional<") and ftype.endswith(">"):
        inner = ftype[9:-1]
        temp_opt = f"_opt_{abs(hash(ftype + jv_ptr)) % 1000000}"
        inner_val, inner_code = _cpp_json_decode_val(jv_ptr, inner, indent + "    ")
        code = [
            f"{indent}std::optional<{_cpp_type(inner)}> {temp_opt} = std::nullopt;",
            f"{indent}if ({jv_ptr} && {jv_ptr}->kind != _MemeJK::Null) {{",
            *inner_code,
            f"{indent}    {temp_opt} = {inner_val};",
            f"{indent}}}",
        ]
        return temp_opt, code
    if ftype.startswith("List<") and ftype.endswith(">"):
        el_t = ftype[5:-1]
        temp_list = f"_l_{abs(hash(ftype + jv_ptr)) % 1000000}"
        el_val, el_code = _cpp_json_decode_val("(&_it)", el_t, indent + "    ")
        code = [
            f"{indent}if (!{jv_ptr} || {jv_ptr}->kind != _MemeJK::Arr) return std::nullopt;",
            f"{indent}std::vector<{_cpp_type(el_t)}> {temp_list}_raw;",
            f"{indent}for (const auto& _it : {jv_ptr}->arr) {{",
            *el_code,
            f"{indent}    {temp_list}_raw.push_back({el_val});",
            f"{indent}}}",
            f"{indent}{_cpp_type(ftype)} {temp_list}(std::move({temp_list}_raw));",
        ]
        return temp_list, code
    if ftype.startswith("Set<") and ftype.endswith(">"):
        el_t = ftype[4:-1]
        temp_set = f"_s_{abs(hash(ftype + jv_ptr)) % 1000000}"
        el_val, el_code = _cpp_json_decode_val("(&_it)", el_t, indent + "    ")
        code = [
            f"{indent}if (!{jv_ptr} || {jv_ptr}->kind != _MemeJK::Arr) return std::nullopt;",
            f"{indent}std::set<{_cpp_type(el_t)}> {temp_set}_raw;",
            f"{indent}for (const auto& _it : {jv_ptr}->arr) {{",
            *el_code,
            f"{indent}    {temp_set}_raw.insert({el_val});",
            f"{indent}}}",
            f"{indent}{_cpp_type(ftype)} {temp_set}(std::move({temp_set}_raw));",
        ]
        return temp_set, code
    if ftype.startswith("Map<") and ftype.endswith(">"):
        mt = _map_types_of(ftype)
        assert mt is not None
        k_t, v_t = mt
        temp_map = f"_m_{abs(hash(ftype + jv_ptr)) % 1000000}"
        v_val, v_code = _cpp_json_decode_val("(&_pair.second)", v_t, indent + "    ")
        code = [
            f"{indent}if (!{jv_ptr} || {jv_ptr}->kind != _MemeJK::Obj) return std::nullopt;",
            f"{indent}std::unordered_map<{_cpp_type(k_t)}, {_cpp_type(v_t)}> {temp_map}_raw;",
            f"{indent}for (const auto& _pair : {jv_ptr}->obj) {{",
        ]
        if k_t == "Int":
            temp_pk = f"_pk_{abs(hash(ftype + jv_ptr)) % 1000000}"
            code.extend([
                f"{indent}    long long {temp_pk};",
                f"{indent}    try {{",
                f"{indent}        size_t _idx = 0;",
                f"{indent}        {temp_pk} = std::stoll(_pair.first, &_idx);",
                f"{indent}        if (_idx != _pair.first.size()) return std::nullopt;",
                f"{indent}    }} catch (...) {{ return std::nullopt; }}",
            ])
            key_access = temp_pk
        else:
            key_access = "_pair.first"
        code.extend(v_code)
        code.append(f"{indent}    {temp_map}_raw[{key_access}] = {v_val};")
        code.append(f"{indent}}}")
        code.append(f"{indent}{_cpp_type(ftype)} {temp_map}(std::move({temp_map}_raw));")
        return temp_map, code
    r_ident = _cpp_ident(ftype)
    temp_val = f"_rec_{abs(hash(ftype + jv_ptr)) % 1000000}"
    code = [
        f"{indent}if (!{jv_ptr} || {jv_ptr}->kind != _MemeJK::Obj) return std::nullopt;",
        f"{indent}auto _parsed_{temp_val} = _meme_parse_record_{r_ident}(*{jv_ptr});",
        f"{indent}if (!_parsed_{temp_val}.has_value()) return std::nullopt;",
        f"{indent}{r_ident} {temp_val} = std::move(*_parsed_{temp_val});",
    ]
    return temp_val, code


def _cpp_json_serialize_val(val_expr: str, ftype: str) -> str:
    if ftype == "Int":
        return f"std::to_string({val_expr})"
    if ftype == "Float":
        return f"_meme_format_json_float({val_expr})"
    if ftype == "String":
        return f"_meme_escape_json_str({val_expr})"
    if ftype == "Bool":
        return f"({val_expr} ? \"true\" : \"false\")"
    if ftype.startswith("Optional<") and ftype.endswith(">"):
        inner = ftype[9:-1]
        inner_code = _cpp_json_serialize_val(f"*{val_expr}", inner)
        return f"(!{val_expr}.has_value() ? std::string(\"null\") : {inner_code})"
    if ftype.startswith("List<") and ftype.endswith(">"):
        el_t = ftype[5:-1]
        el_code = _cpp_json_serialize_val("_x", el_t)
        return (
            f"([&]() {{ std::string s = \"[\"; bool first = true;"
            f" for (const auto& _x : ({val_expr}).read()) {{ if (!first) s += \",\"; first = false; s += {el_code}; }}"
            f" s += \"]\"; return s; }}())"
        )
    if ftype.startswith("Set<") and ftype.endswith(">"):
        el_t = ftype[4:-1]
        el_code = _cpp_json_serialize_val("_x", el_t)
        return (
            f"([&]() {{ std::string s = \"[\"; bool first = true;"
            f" for (const auto& _x : ({val_expr}).read()) {{ if (!first) s += \",\"; first = false; s += {el_code}; }}"
            f" s += \"]\"; return s; }}())"
        )
    if ftype.startswith("Map<") and ftype.endswith(">"):
        mt = _map_types_of(ftype)
        assert mt is not None
        k_t, v_t = mt
        k_ser = "std::to_string(_k)" if k_t == "Int" else "_k"
        v_code = _cpp_json_serialize_val("_m.at(_k)", v_t)
        return (
            f"([&]() {{ const auto& _m = ({val_expr}).read();"
            f" std::vector<{_cpp_type(k_t)}> _keys;"
            f" for (const auto& _kv : _m) _keys.push_back(_kv.first);"
            f" std::sort(_keys.begin(), _keys.end());"
            f' std::string s = "{{"; bool first = true;'
            f" for (const auto& _k : _keys) {{ if (!first) s += \",\"; first = false; s += _meme_escape_json_str({k_ser}) + \":\" + {v_code}; }}"
            f' s += "}}"; return s; }}())'
        )
    r_ident = _cpp_ident(ftype)
    return f"_meme_serialize_json_record_{r_ident}({val_expr})"


def _emit_cpp_json_record_reader(r_name: str, fields: dict[str, MemeType]) -> list[str]:
    ident = _cpp_ident(r_name)
    lines = [
        f"inline std::optional<{ident}> _meme_parse_record_{ident}(const _MemeJV& _jv) {{",
        "    if (_jv.kind != _MemeJK::Obj) return std::nullopt;",
        f"    {ident} _rec;",
    ]
    for fname, ftype in fields.items():
        validate_ident(fname)
        fn_str = json.dumps(fname)
        f_ident = _cpp_ident(fname)
        lines.append(f"    const _MemeJV* _f_{fname} = _meme_find_field(_jv, {fn_str});")
        if ftype.startswith("Optional<"):
            inner = ftype[9:-1]
            dec_val, dec_code = _cpp_json_decode_val(f"_f_{fname}", inner, "    ")
            lines.extend([
                f"    if (!_f_{fname} || _f_{fname}->kind == _MemeJK::Null) {{",
                f"        _rec.{f_ident} = std::nullopt;",
                "    } else {",
                *dec_code,
                f"        _rec.{f_ident} = {dec_val};",
                "    }",
            ])
        else:
            dec_val, dec_code = _cpp_json_decode_val(f"_f_{fname}", ftype, "    ")
            lines.extend(dec_code)
            lines.append(f"    _rec.{f_ident} = {dec_val};")

    lines.append("    return _rec;")
    lines.append("}")
    lines.append("")
    lines.extend([
        f"inline std::optional<{ident}> _meme_read_json_record_{ident}(const std::string& path) {{",
        "    auto jv = _meme_read_json_file(path);",
        "    if (!jv) return std::nullopt;",
        f"    return _meme_parse_record_{ident}(*jv);",
        "}",
        "",
        f"inline std::optional<_MemeCow<std::vector<{ident}>>> _meme_read_json_records_{ident}(const std::string& path) {{",
        "    auto jv = _meme_read_json_file(path);",
        "    if (!jv || jv->kind != _MemeJK::Arr) return std::nullopt;",
        f"    std::vector<{ident}> out;",
        "    for (const auto& item : jv->arr) {",
        f"        auto rec = _meme_parse_record_{ident}(item);",
        "        if (!rec) return std::nullopt;",
        "        out.push_back(*rec);",
        "    }",
        f"    return std::make_optional(_MemeCow<std::vector<{ident}>>(std::move(out)));",
        "}",
        "",
    ])
    return lines


def _emit_cpp_json_record_writer(r_name: str, fields: dict[str, MemeType]) -> list[str]:
    ident = _cpp_ident(r_name)
    lines = [
        f"inline std::string _meme_serialize_json_record_{ident}(const {ident}& rec) {{",
        "    std::vector<std::string> parts;",
    ]
    for fname, ftype in fields.items():
        k_str = json.dumps(fname) + ":"
        f_ident = _cpp_ident(fname)
        val_code = _cpp_json_serialize_val(f"rec.{f_ident}", ftype)
        lines.append(f"    parts.push_back(std::string({json.dumps(k_str)}) + {val_code});")
    lines.extend([
        "    std::string out = \"{\";",
        "    for (size_t i = 0; i < parts.size(); ++i) {",
        "        if (i > 0) out += \",\";",
        "        out += parts[i];",
        "    }",
        "    out += \"}\";",
        "    return out;",
        "}",
        "",
        f"inline std::string _meme_serialize_json_records_{ident}(const std::vector<{ident}>& recs) {{",
        "    std::string out = \"[\";",
        "    for (size_t i = 0; i < recs.size(); ++i) {",
        "        if (i > 0) out += \",\";",
        f"        out += _meme_serialize_json_record_{ident}(recs[i]);",
        "    }",
        "    out += \"]\";",
        "    return out;",
        "}",
        "",
        f"inline std::string _meme_serialize_json_records_{ident}(const _MemeCow<std::vector<{ident}>>& recs) {{",
        f"    return _meme_serialize_json_records_{ident}(recs.read());",
        "}",
        "",
    ])
    return lines


def generate_cpp(ir: ProgramIR) -> str:
    gen = _CppGen()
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

    if test_blocks:
        gen.uses_argv = True

    record_fwd_decls: list[str] = [f"struct {_cpp_ident(r.name)};" for r in records]
    if record_fwd_decls:
        record_fwd_decls.append("")

    record_blocks: list[str] = []
    for r in records:
        r_name = _cpp_ident(r.name)
        record_blocks.append(f"struct {r_name} {{")
        for f in r.fields:
            if f.field_type.startswith("Optional<") and f.field_type.endswith(">"):
                inner = f.field_type[9:-1]
                if _is_record_name(inner, set(gen.records.keys())):
                    f_type = f"_MemeBoxOpt<{_cpp_ident(inner)}>"
                else:
                    f_type = _cpp_type(f.field_type)
            else:
                f_type = _cpp_type(f.field_type)
            record_blocks.append(f"    {f_type} {_cpp_ident(f.name)}{{}};")
        record_blocks.append(f"    bool operator==(const {r_name}&) const = default;")
        record_blocks.append(f"    auto operator<=>(const {r_name}&) const = default;")
        record_blocks.append("};")
        record_blocks.append(f"inline std::string _meme_fmt(const {r_name}& self) {{")
        if not r.fields:
            record_blocks.append(f"    return {_escape_cpp_str(f'{r.name}()')};")
        else:
            parts = [
                f"oss << {_escape_cpp_str(f'{f.name}=')} << _meme_fmt(self.{_cpp_ident(f.name)});"
                for f in r.fields
            ]
            record_blocks.append("    std::ostringstream oss;")
            record_blocks.append(f"    oss << {_escape_cpp_str(f'{r.name}(')};")
            for idx, part in enumerate(parts):
                if idx > 0:
                    record_blocks.append('    oss << ", ";')
                record_blocks.append(f"    {part}")
            record_blocks.append('    oss << ")";')
            record_blocks.append("    return oss.str();")
        record_blocks.append("}")
        record_blocks.append("")

    fn_fwd_decls: list[str] = []
    for fn in funcs:
        params = ", ".join(f"{_cpp_type(p.param_type)} {_cpp_ident(p.name)}" for p in fn.params)
        fn_fwd_decls.append(f"{_cpp_type(fn.return_type)} {_cpp_ident(fn.name)}({params});")
    if fn_fwd_decls:
        fn_fwd_decls.append("")

    fn_blocks: list[str] = []
    for fn in funcs:
        fn_blocks.extend(gen.gen_func(fn))
        fn_blocks.append("")

    main_scope: dict[str, MemeType] = {}
    main_lines: list[str] = []
    if test_blocks:
        main_lines.append("    if (meme_argc > 2 && std::string(meme_argv[1]) == \"--meme-test\") {")
        main_lines.append("        std::string _meme_target_test = meme_argv[2];")
        for tb in test_blocks:
            main_lines.append(f"        if (_meme_target_test == {_escape_cpp_str(tb.name)}) {{")
            tb_scope = dict(main_scope)
            for s in tb.body:
                main_lines.extend(gen.gen_stmt(s, tb_scope, indent=3))
            main_lines.append("            return 0;")
            main_lines.append("        }")
        main_lines.append("        std::cerr << \"Unknown test block: \" << _meme_target_test << \"\\n\";")
        main_lines.append("        std::exit(1);")
        main_lines.append("    }")
    for stmt in main_stmts:
        main_lines.extend(gen.gen_stmt(stmt, main_scope, indent=1))

    headers: list[str] = [
        "#if defined(__APPLE__) && !defined(_DARWIN_C_SOURCE)",
        "#define _DARWIN_C_SOURCE",
        "#endif",
        "#include <algorithm>",
        "#include <cctype>",
        "#include <cerrno>",
        "#include <chrono>",
        "#include <cmath>",
        "#include <cstdint>",
        "#include <cstdio>",
        "#include <cstdlib>",
        "#include <fcntl.h>",
        "#include <filesystem>",
        "#include <iomanip>",
        "#include <iostream>",
        "#include <memory>",
        "#include <optional>",
        "#include <set>",
        "#include <sstream>",
        "#include <string>",
        "#include <sys/stat.h>",
        "#include <unistd.h>",
        "#include <unordered_map>",
        "#include <utility>",
        "#include <vector>",
    ]
    if gen.uses_csprng:
        headers.extend([
            "#if !defined(__APPLE__) && !defined(__FreeBSD__) && !defined(__OpenBSD__) && !defined(__NetBSD__)",
            "#include <sys/random.h>",
            "#endif",
        ])
    if gen.uses_run_command:
        headers.extend(["#include <new>", "#include <poll.h>"])
    elif gen.uses_read_key:
        headers.append("#include <poll.h>")
    if gen.uses_run_command or gen.uses_run_interactive:
        headers.extend(["#include <csignal>", "#include <sys/wait.h>"])
    if gen.uses_read_key or gen.uses_sha256:
        headers.extend(["#include <climits>", "#include <cstring>"])
    elif gen.uses_fbuf_bytes:
        headers.append("#include <cstring>")
    if gen.uses_read_key or gen.uses_sleep_ms:
        headers.append("#include <time.h>")
    if gen.uses_raw_mode or gen.uses_terminal_size:
        headers.extend(["#include <sys/ioctl.h>", "#include <termios.h>"])
    if gen.uses_raw_mode:
        headers.append("#include <exception>")
    headers.append("")

    helpers: list[str] = [
        "template <typename T> class _MemeCow;",
        "template <typename T> std::string _meme_fmt(const _MemeCow<T>& cow);",
        "struct _MemeFloatBuffer {",
        "    std::vector<double> data;",
        "    bool operator==(const _MemeFloatBuffer& o) const { return data == o.data; }",
        "    bool operator!=(const _MemeFloatBuffer& o) const { return !(*this == o); }",
        "};",
        "inline std::string _meme_fmt(const _MemeFloatBuffer& fb) { return \"FloatBuffer(\" + std::to_string(fb.data.size()) + \")\"; }",
        "inline std::string _meme_fmt(const std::vector<uint8_t>& b) { return \"Bytes(\" + std::to_string(b.size()) + \")\"; }",
        "inline std::string _meme_fmt(bool v) { return v ? \"true\" : \"false\"; }",
        "inline std::string _meme_fmt(double v) {",
        "    if (std::isfinite(v) && std::trunc(v) == v && v >= -9007199254740992.0 && v <= 9007199254740992.0) {",
        "        return std::to_string(static_cast<long long>(v));",
        "    }",
        "    std::ostringstream oss;",
        "    oss << v;",
        "    return oss.str();",
        "}",
        "inline const std::string& _meme_fmt(const std::string& v) { return v; }",
        "template <typename T>",
        "std::string _meme_fmt(const T& v) {",
        "    std::ostringstream oss;",
        "    oss << v;",
        "    return oss.str();",
        "}",
        "template <typename T>",
        "std::string _meme_fmt(const std::vector<T>& vec) {",
        "    std::ostringstream oss;",
        "    oss << '[';",
        "    for (std::size_t i = 0; i < vec.size(); ++i) {",
        "        if (i > 0) oss << \", \";",
        "        oss << _meme_fmt(vec[i]);",
        "    }",
        "    oss << ']';",
        "    return oss.str();",
        "}",
        "template <typename K, typename V>",
        "std::string _meme_fmt(const std::unordered_map<K, V>& map) {",
        "    std::vector<std::pair<K, V>> items(map.begin(), map.end());",
        "    std::sort(items.begin(), items.end(), [](const auto& a, const auto& b) {",
        "        return _meme_fmt(a.first) < _meme_fmt(b.first);",
        "    });",
        "    std::ostringstream oss;",
        "    oss << '{';",
        "    for (std::size_t i = 0; i < items.size(); ++i) {",
        "        if (i > 0) oss << \", \";",
        "        oss << _meme_fmt(items[i].first) << \": \" << _meme_fmt(items[i].second);",
        "    }",
        "    oss << '}';",
        "    return oss.str();",
        "}",
        "template <typename T>",
        "std::string _meme_fmt(const std::optional<T>& opt) {",
        "    if (opt.has_value()) return _meme_fmt(*opt);",
        "    return \"None\";",
        "}",
        "template <typename T>",
        "class _MemeBoxOpt {",
        "public:",
        "    std::unique_ptr<T> ptr;",
        "    _MemeBoxOpt() noexcept : ptr(nullptr) {}",
        "    _MemeBoxOpt(std::nullopt_t) noexcept : ptr(nullptr) {}",
        "    _MemeBoxOpt(const T& val) : ptr(std::make_unique<T>(val)) {}",
        "    _MemeBoxOpt(T&& val) : ptr(std::make_unique<T>(std::move(val))) {}",
        "    _MemeBoxOpt(const std::optional<T>& opt) {",
        "        if (opt.has_value()) { ptr = std::make_unique<T>(*opt); } else { ptr = nullptr; }",
        "    }",
        "    _MemeBoxOpt(std::optional<T>&& opt) {",
        "        if (opt.has_value()) { ptr = std::make_unique<T>(std::move(*opt)); } else { ptr = nullptr; }",
        "    }",
        "    _MemeBoxOpt(const _MemeBoxOpt& other) {",
        "        if (other.ptr) { ptr = std::make_unique<T>(*other.ptr); } else { ptr = nullptr; }",
        "    }",
        "    _MemeBoxOpt(_MemeBoxOpt&& other) noexcept = default;",
        "    _MemeBoxOpt& operator=(const _MemeBoxOpt& other) {",
        "        if (this != &other) {",
        "            if (other.ptr) { ptr = std::make_unique<T>(*other.ptr); } else { ptr.reset(); }",
        "        }",
        "        return *this;",
        "    }",
        "    _MemeBoxOpt& operator=(_MemeBoxOpt&& other) noexcept = default;",
        "    _MemeBoxOpt& operator=(std::nullopt_t) noexcept {",
        "        ptr.reset();",
        "        return *this;",
        "    }",
        "    _MemeBoxOpt& operator=(const std::optional<T>& opt) {",
        "        if (opt.has_value()) { ptr = std::make_unique<T>(*opt); } else { ptr.reset(); }",
        "        return *this;",
        "    }",
        "    _MemeBoxOpt& operator=(const T& val) {",
        "        ptr = std::make_unique<T>(val);",
        "        return *this;",
        "    }",
        "    _MemeBoxOpt& operator=(T&& val) {",
        "        ptr = std::make_unique<T>(std::move(val));",
        "        return *this;",
        "    }",
        "    bool has_value() const noexcept { return ptr != nullptr; }",
        "    explicit operator bool() const noexcept { return ptr != nullptr; }",
        "    const T& value() const {",
        "        if (!ptr) throw std::bad_optional_access();",
        "        return *ptr;",
        "    }",
        "    T& value() {",
        "        if (!ptr) throw std::bad_optional_access();",
        "        return *ptr;",
        "    }",
        "    const T& operator*() const noexcept { return *ptr; }",
        "    T& operator*() noexcept { return *ptr; }",
        "    const T* operator->() const noexcept { return ptr.get(); }",
        "    T* operator->() noexcept { return ptr.get(); }",
        "    bool operator==(const _MemeBoxOpt& other) const {",
        "        if (!ptr && !other.ptr) return true;",
        "        if (!ptr || !other.ptr) return false;",
        "        return *ptr == *other.ptr;",
        "    }",
        "    auto operator<=>(const _MemeBoxOpt& other) const {",
        "        if (!ptr && !other.ptr) return std::strong_ordering::equal;",
        "        if (!ptr) return std::strong_ordering::less;",
        "        if (!other.ptr) return std::strong_ordering::greater;",
        "        return *ptr <=> *other.ptr;",
        "    }",
        "};",
        "template <typename T>",
        "std::string _meme_fmt(const _MemeBoxOpt<T>& opt) {",
        "    if (opt.has_value()) return _meme_fmt(*opt);",
        "    return \"None\";",
        "}",
        "template <typename T>",
        "std::string _meme_fmt(const std::set<T>& s) {",
        "    std::ostringstream oss;",
        "    oss << '{';",
        "    bool first = true;",
        "    for (const auto& el : s) {",
        "        if (!first) oss << \", \";",
        "        first = false;",
        "        oss << _meme_fmt(el);",
        "    }",
        "    oss << '}';",
        "    return oss.str();",
        "}",
        "template <typename T>",
        "class _MemeCow {",
        "public:",
        "    std::shared_ptr<T> ptr;",
        "    _MemeCow() : ptr(std::make_shared<T>()) {}",
        "    explicit _MemeCow(const T& val) : ptr(std::make_shared<T>(val)) {}",
        "    explicit _MemeCow(T&& val) : ptr(std::make_shared<T>(std::move(val))) {}",
        "    explicit _MemeCow(std::shared_ptr<T> p) : ptr(std::move(p)) {",
        "        if (!ptr) ptr = std::make_shared<T>();",
        "    }",
        "    _MemeCow(const _MemeCow&) noexcept = default;",
        "    _MemeCow(_MemeCow&&) noexcept = default;",
        "    _MemeCow& operator=(const _MemeCow&) noexcept = default;",
        "    _MemeCow& operator=(_MemeCow&&) noexcept = default;",
        "    _MemeCow& operator=(const T& val) {",
        "        ptr = std::make_shared<T>(val);",
        "        return *this;",
        "    }",
        "    _MemeCow& operator=(T&& val) {",
        "        ptr = std::make_shared<T>(std::move(val));",
        "        return *this;",
        "    }",
        "    const T& read() const noexcept { return *ptr; }",
        "    T& write() {",
        "        if (!ptr) {",
        "            ptr = std::make_shared<T>();",
        "        } else if (ptr.use_count() > 1) {",
        "            ptr = std::make_shared<T>(*ptr);",
        "        }",
        "        return *ptr;",
        "    }",
        "    std::size_t size() const noexcept { return read().size(); }",
        "    bool empty() const noexcept { return read().empty(); }",
        "    bool operator==(const _MemeCow& other) const {",
        "        if (ptr == other.ptr) return true;",
        "        if (!ptr || !other.ptr) return false;",
        "        return *ptr == *other.ptr;",
        "    }",
        "    auto operator<=>(const _MemeCow& other) const requires requires(const T& a, const T& b) { a <=> b; } {",
        "        if (ptr == other.ptr) return std::strong_ordering::equal;",
        "        return *ptr <=> *other.ptr;",
        "    }",
        "};",
        "template <typename T>",
        "std::string _meme_fmt(const _MemeCow<T>& cow) {",
        "    return _meme_fmt(cow.read());",
        "}",
        "",
    ]

    if gen.uses_argv:
        helpers.extend(
            [
                "inline std::vector<std::string>& _meme_argv() {",
                "    static std::vector<std::string> args;",
                "    return args;",
                "}",
                "inline std::string _meme_arg_at(long long idx) {",
                "    const auto& args = _meme_argv();",
                "    if (idx < 0 || static_cast<std::size_t>(idx) >= args.size()) {",
                "        std::cout << \"Error: argument index \" << idx << \" out of range\\n\";",
                "        std::exit(1);",
                "    }",
                "    return args[static_cast<std::size_t>(idx)];",
                "}",
                "",
            ]
        )

    if gen.uses_list_remove:
        helpers.extend(
            [
                "template <typename T>",
                "inline void _meme_list_remove(std::vector<T>& vec, int64_t idx) {",
                "    if (idx < 0 || static_cast<std::size_t>(idx) >= vec.size()) {",
                "        std::cout << \"Error: list index out of range\\n\";",
                "        std::exit(1);",
                "    }",
                "    vec.erase(vec.begin() + static_cast<std::ptrdiff_t>(idx));",
                "}",
                "template <typename T>",
                "inline void _meme_list_remove_last(std::vector<T>& vec) {",
                "    if (vec.empty()) {",
                "        std::cout << \"Error: list index out of range\\n\";",
                "        std::exit(1);",
                "    }",
                "    vec.pop_back();",
                "}",
                "",
            ]
        )

    if gen.uses_parse_int_or_else:
        helpers.extend(
            [
                "template <typename F>",
                "inline long long _meme_parse_int_or_else(const std::string& s, F default_fn) {",
                "    std::size_t a = 0;",
                "    while (a < s.size() && std::isspace(static_cast<unsigned char>(s[a]))) ++a;",
                "    std::size_t b = s.size();",
                "    while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;",
                "    std::string ts = s.substr(a, b - a);",
                "    if (ts.empty()) {",
                "        return default_fn();",
                "    }",
                "    try {",
                "        std::size_t idx = 0;",
                "        long long v = std::stoll(ts, &idx);",
                "        if (idx != ts.size()) {",
                "            return default_fn();",
                "        }",
                "        return v;",
                "    } catch (...) {",
                "        return default_fn();",
                "    }",
                "}",
                "",
            ]
        )

    if gen.uses_is_digit:
        helpers.extend(
            [
                "inline bool _meme_is_digit(const std::string& s) {",
                "    return s.size() == 1 && s[0] >= '0' && s[0] <= '9';",
                "}",
                "",
            ]
        )

    if gen.uses_is_letter:
        helpers.extend(
            [
                "inline bool _meme_is_letter(const std::string& s) {",
                "    return s.size() == 1 && ((s[0] >= 'A' && s[0] <= 'Z') || (s[0] >= 'a' && s[0] <= 'z'));",
                "}",
                "",
            ]
        )

    if gen.uses_is_upper:
        helpers.extend(
            [
                "inline bool _meme_is_upper(const std::string& s) {",
                "    return s.size() == 1 && s[0] >= 'A' && s[0] <= 'Z';",
                "}",
                "",
            ]
        )

    if gen.uses_is_lower:
        helpers.extend(
            [
                "inline bool _meme_is_lower(const std::string& s) {",
                "    return s.size() == 1 && s[0] >= 'a' && s[0] <= 'z';",
                "}",
                "",
            ]
        )

    if gen.uses_format_float:
        helpers.extend(
            [
                "inline std::string _meme_format_float(double v, int64_t n) {",
                "    bool neg = (v < 0.0);",
                "    double mag = std::fabs(v);",
                "    if (n == 0) {",
                "        double r = std::floor(mag + 0.5);",
                "        if (r == 0.0) neg = false;",
                "        std::ostringstream ss;",
                "        if (neg) ss << \"-\";",
                "        ss << std::fixed << std::setprecision(0) << r;",
                "        return ss.str();",
                "    }",
                "    double factor = std::pow(10.0, (double)n);",
                "    double rounded_total = std::floor(mag * factor + 0.5);",
                "    double int_part = std::floor(rounded_total / factor);",
                "    uint64_t frac_part = (uint64_t)(rounded_total - int_part * factor + 0.5);",
                "    if (int_part == 0.0 && frac_part == 0) neg = false;",
                "    std::ostringstream ss;",
                "    if (neg) ss << \"-\";",
                "    ss << std::fixed << std::setprecision(0) << int_part << \".\";",
                "    ss << std::setw(n) << std::setfill('0') << frac_part;",
                "    return ss.str();",
                "}",
                "",
            ]
        )

    if gen.uses_sha256:
        helpers.extend(
            [
                "static inline uint32_t _meme_ror32(uint32_t x, uint32_t n) {",
                "    return (x >> n) | (x << (32 - n));",
                "}",
                "struct _MemeSha256Ctx {",
                "    uint32_t h[8]{};",
                "    uint32_t k[64]{};",
                "    uint8_t buf[64]{};",
                "    std::size_t buf_len = 0;",
                "    uint64_t bit_len = 0;",
                "    _MemeSha256Ctx() {",
                "        std::vector<uint64_t> primes;",
                "        uint64_t cand = 2;",
                "        while (primes.size() < 64) {",
                "            bool is_p = true;",
                "            for (uint64_t p : primes) {",
                "                if (cand % p == 0) { is_p = false; break; }",
                "                if (p * p > cand) break;",
                "            }",
                "            if (is_p) primes.push_back(cand);",
                "            cand++;",
                "        }",
                "        for (int i = 0; i < 8; ++i) {",
                "            double f = std::sqrt(static_cast<double>(primes[i]));",
                "            h[i] = static_cast<uint32_t>((f - std::floor(f)) * 4294967296.0);",
                "        }",
                "        for (int i = 0; i < 64; ++i) {",
                "            double f = std::cbrt(static_cast<double>(primes[i]));",
                "            k[i] = static_cast<uint32_t>((f - std::floor(f)) * 4294967296.0);",
                "        }",
                "    }",
                "    void compress(const uint8_t* chunk) {",
                "        uint32_t w[64];",
                "        for (int i = 0; i < 16; ++i) {",
                "            w[i] = (static_cast<uint32_t>(chunk[4*i]) << 24) |",
                "                   (static_cast<uint32_t>(chunk[4*i+1]) << 16) |",
                "                   (static_cast<uint32_t>(chunk[4*i+2]) << 8) |",
                "                    static_cast<uint32_t>(chunk[4*i+3]);",
                "        }",
                "        for (int i = 16; i < 64; ++i) {",
                "            uint32_t s0 = _meme_ror32(w[i - 15], 7) ^ _meme_ror32(w[i - 15], 18) ^ (w[i - 15] >> 3);",
                "            uint32_t s1 = _meme_ror32(w[i - 2], 17) ^ _meme_ror32(w[i - 2], 19) ^ (w[i - 2] >> 10);",
                "            w[i] = w[i - 16] + s0 + w[i - 7] + s1;",
                "        }",
                "        uint32_t a = h[0], b = h[1], c = h[2], d = h[3];",
                "        uint32_t e = h[4], f = h[5], g = h[6], hh = h[7];",
                "        for (int i = 0; i < 64; ++i) {",
                "            uint32_t s1 = _meme_ror32(e, 6) ^ _meme_ror32(e, 11) ^ _meme_ror32(e, 25);",
                "            uint32_t ch = (e & f) ^ ((~e) & g);",
                "            uint32_t t1 = hh + s1 + ch + k[i] + w[i];",
                "            uint32_t s0 = _meme_ror32(a, 2) ^ _meme_ror32(a, 13) ^ _meme_ror32(a, 22);",
                "            uint32_t maj = (a & b) ^ (a & c) ^ (b & c);",
                "            uint32_t t2 = s0 + maj;",
                "            hh = g; g = f; f = e; e = d + t1;",
                "            d = c; c = b; b = a; a = t1 + t2;",
                "        }",
                "        h[0] += a; h[1] += b; h[2] += c; h[3] += d;",
                "        h[4] += e; h[5] += f; h[6] += g; h[7] += hh;",
                "    }",
                "    void update(const uint8_t* data, std::size_t len) {",
                "        bit_len += static_cast<uint64_t>(len) * 8;",
                "        std::size_t pos = 0;",
                "        while (pos < len) {",
                "            std::size_t take = std::min<std::size_t>(64 - buf_len, len - pos);",
                "            std::memcpy(buf + buf_len, data + pos, take);",
                "            buf_len += take; pos += take;",
                "            if (buf_len == 64) { compress(buf); buf_len = 0; }",
                "        }",
                "    }",
                "    std::string finalize() {",
                "        uint64_t bl = bit_len;",
                "        buf[buf_len++] = 0x80;",
                "        if (buf_len > 56) {",
                "            std::memset(buf + buf_len, 0, 64 - buf_len);",
                "            compress(buf); buf_len = 0;",
                "        }",
                "        std::memset(buf + buf_len, 0, 56 - buf_len);",
                "        for (int i = 0; i < 8; ++i) buf[56 + i] = static_cast<uint8_t>((bl >> ((7 - i) * 8)) & 0xFF);",
                "        compress(buf);",
                "        std::ostringstream oss;",
                "        for (int i = 0; i < 8; ++i) oss << std::hex << std::setw(8) << std::setfill('0') << h[i];",
                "        return oss.str();",
                "    }",
                "};",
                "inline std::string _meme_sha256_raw(const uint8_t* p, std::size_t n) {",
                "    _MemeSha256Ctx ctx; ctx.update(p, n); return ctx.finalize();",
                "}",
                "inline std::string _meme_sha256(const std::string& s) {",
                "    return _meme_sha256_raw(reinterpret_cast<const uint8_t*>(s.data()), s.size());",
                "}",
                "",
            ]
        )

    if gen.uses_sha256 and gen.uses_bytes:
        helpers.extend(
            [
                "inline std::string _meme_sha256_bytes(const std::vector<uint8_t>& b) {",
                "    return _meme_sha256_raw(b.data(), b.size());",
                "}",
                "",
            ]
        )

    if gen.uses_fbuf:
        helpers.extend(
            [
                "inline _MemeFloatBuffer _meme_fbuf_of_size(long long n) {",
                "    if (n < 0 || n > 33554432LL) {",
                "        std::cerr << \"Error: float buffer size out of range (0..33554432)\\n\";",
                "        std::exit(1);",
                "    }",
                "    _MemeFloatBuffer fb; fb.data.assign(static_cast<std::size_t>(n), 0.0); return fb;",
                "}",
                "inline _MemeFloatBuffer _meme_fbuf_from_list(const _MemeCow<std::vector<double>>& xs) {",
                "    _MemeFloatBuffer fb; fb.data = xs.read(); return fb;",
                "}",
                "inline _MemeCow<std::vector<double>> _meme_list_from_fbuf(const _MemeFloatBuffer& fb) {",
                "    return _MemeCow<std::vector<double>>(fb.data);",
                "}",
                "inline double _meme_fbuf_get(const _MemeFloatBuffer& fb, long long idx) {",
                "    if (idx < 0 || static_cast<std::size_t>(idx) >= fb.data.size()) {",
                "        std::cerr << \"Error: float buffer index out of range\\n\";",
                "        std::exit(1);",
                "    }",
                "    return fb.data[static_cast<std::size_t>(idx)];",
                "}",
                "inline void _meme_fbuf_set(_MemeFloatBuffer& fb, long long idx, double val) {",
                "    if (idx < 0 || static_cast<std::size_t>(idx) >= fb.data.size()) {",
                "        std::cerr << \"Error: float buffer index out of range\\n\";",
                "        std::exit(1);",
                "    }",
                "    fb.data[static_cast<std::size_t>(idx)] = val;",
                "}",
                "inline _MemeFloatBuffer _meme_fbuf_slice(const _MemeFloatBuffer& fb, long long start, long long end) {",
                "    long long n = static_cast<long long>(fb.data.size());",
                "    long long s = start < 0 ? 0 : (start > n ? n : start);",
                "    long long e = end < 0 ? 0 : (end > n ? n : end);",
                "    if (e <= s) return {};",
                "    _MemeFloatBuffer out; out.data.assign(fb.data.begin() + s, fb.data.begin() + e); return out;",
                "}",
                "inline void _meme_fbuf_fill(_MemeFloatBuffer& fb, double val) {",
                "    for (double& x : fb.data) x = val;",
                "}",
                "inline double _meme_fbuf_dot(const _MemeFloatBuffer& a, const _MemeFloatBuffer& b) {",
                "    if (a.data.size() != b.data.size()) {",
                "        std::cerr << \"Error: float buffer length mismatch\\n\";",
                "        std::exit(1);",
                "    }",
                "    double acc = 0.0;",
                "    for (std::size_t i = 0; i < a.data.size(); ++i) acc += a.data[i] * b.data[i];",
                "    return acc;",
                "}",
                "inline double _meme_fbuf_sum(const _MemeFloatBuffer& fb) {",
                "    double acc = 0.0;",
                "    for (double v : fb.data) acc += v;",
                "    return acc;",
                "}",
                "",
            ]
        )
    if gen.uses_fbuf_bytes:
        helpers.extend(
            [
                "inline std::vector<uint8_t> _meme_bytes_from_fbuf(const _MemeFloatBuffer& fb) {",
                "    std::vector<uint8_t> out(fb.data.size() * 8);",
                "    for (std::size_t i = 0; i < fb.data.size(); ++i) {",
                "        uint64_t bits = 0; std::memcpy(&bits, &fb.data[i], 8);",
                "        for (int b = 0; b < 8; ++b) out[i * 8 + b] = static_cast<uint8_t>((bits >> (b * 8)) & 0xFFULL);",
                "    }",
                "    return out;",
                "}",
                "inline std::optional<_MemeFloatBuffer> _meme_fbuf_from_bytes(const std::vector<uint8_t>& b) {",
                "    if (b.size() % 8 != 0) return std::nullopt;",
                "    _MemeFloatBuffer out; out.data.resize(b.size() / 8);",
                "    for (std::size_t i = 0; i < out.data.size(); ++i) {",
                "        uint64_t bits = 0;",
                "        for (int j = 0; j < 8; ++j) bits |= static_cast<uint64_t>(b[i * 8 + j]) << (j * 8);",
                "        double v = 0.0; std::memcpy(&v, &bits, 8);",
                "        out.data[i] = v;",
                "    }",
                "    return out;",
                "}",
                "",
            ]
        )

    if gen.uses_bytes:
        helpers.extend(
            [
                "inline std::vector<uint8_t> _meme_bytes_of_size(long long n) {",
                "    if (n < 0 || n > 268435456LL) {",
                "        std::cerr << \"Error: bytes size out of range (0..268435456)\\n\";",
                "        std::exit(1);",
                "    }",
                "    return std::vector<uint8_t>(static_cast<std::size_t>(n), 0);",
                "}",
                "inline std::vector<uint8_t> _meme_bytes_from_string(const std::string& s) {",
                "    return std::vector<uint8_t>(s.begin(), s.end());",
                "}",
                "inline std::vector<uint8_t> _meme_bytes_from_list(const _MemeCow<std::vector<long long>>& xs) {",
                "    const auto& v = xs.read();",
                "    std::vector<uint8_t> out;",
                "    out.reserve(v.size());",
                "    for (long long x : v) {",
                "        if (x < 0 || x > 255) {",
                "            std::cerr << \"Error: byte value out of range (0..255)\\n\";",
                "            std::exit(1);",
                "        }",
                "        out.push_back(static_cast<uint8_t>(x));",
                "    }",
                "    return out;",
                "}",
                "inline long long _meme_bytes_get(const std::vector<uint8_t>& b, long long idx) {",
                "    if (idx < 0 || static_cast<std::size_t>(idx) >= b.size()) {",
                "        std::cerr << \"Error: bytes index out of range\\n\";",
                "        std::exit(1);",
                "    }",
                "    return static_cast<long long>(b[static_cast<std::size_t>(idx)]);",
                "}",
                "inline void _meme_bytes_set(std::vector<uint8_t>& b, long long idx, long long val) {",
                "    if (idx < 0 || static_cast<std::size_t>(idx) >= b.size()) {",
                "        std::cerr << \"Error: bytes index out of range\\n\";",
                "        std::exit(1);",
                "    }",
                "    if (val < 0 || val > 255) {",
                "        std::cerr << \"Error: byte value out of range (0..255)\\n\";",
                "        std::exit(1);",
                "    }",
                "    b[static_cast<std::size_t>(idx)] = static_cast<uint8_t>(val);",
                "}",
                "inline std::vector<uint8_t> _meme_bytes_slice(const std::vector<uint8_t>& b, long long start, long long end) {",
                "    long long n = static_cast<long long>(b.size());",
                "    long long s = start < 0 ? 0 : (start > n ? n : start);",
                "    long long e = end < 0 ? 0 : (end > n ? n : end);",
                "    if (e <= s) return {};",
                "    return std::vector<uint8_t>(b.begin() + s, b.begin() + e);",
                "}",
                "inline std::string _meme_bytes_to_hex(const std::vector<uint8_t>& b) {",
                "    static const char kHex[] = \"0123456789abcdef\";",
                "    std::string out;",
                "    out.reserve(b.size() * 2);",
                "    for (uint8_t byte : b) {",
                "        out.push_back(kHex[(byte >> 4) & 0x0F]);",
                "        out.push_back(kHex[byte & 0x0F]);",
                "    }",
                "    return out;",
                "}",
                "inline bool _meme_is_valid_utf8_no_nul(const std::vector<uint8_t>& b) {",
                "    std::size_t i = 0, n = b.size();",
                "    while (i < n) {",
                "        uint8_t c0 = b[i];",
                "        if (c0 == 0) return false;",
                "        if (c0 < 0x80) { ++i; continue; }",
                "        if (c0 >= 0xC2 && c0 <= 0xDF) {",
                "            if (i + 1 >= n || (b[i + 1] & 0xC0) != 0x80) return false;",
                "            i += 2; continue;",
                "        }",
                "        if (c0 >= 0xE0 && c0 <= 0xEF) {",
                "            if (i + 2 >= n) return false;",
                "            uint8_t c1 = b[i + 1], c2 = b[i + 2];",
                "            if ((c1 & 0xC0) != 0x80 || (c2 & 0xC0) != 0x80) return false;",
                "            if ((c0 == 0xE0 && c1 < 0xA0) || (c0 == 0xED && c1 >= 0xA0)) return false;",
                "            i += 3; continue;",
                "        }",
                "        if (c0 >= 0xF0 && c0 <= 0xF4) {",
                "            if (i + 3 >= n) return false;",
                "            uint8_t c1 = b[i + 1], c2 = b[i + 2], c3 = b[i + 3];",
                "            if ((c1 & 0xC0) != 0x80 || (c2 & 0xC0) != 0x80 || (c3 & 0xC0) != 0x80) return false;",
                "            if ((c0 == 0xF0 && c1 < 0x90) || (c0 == 0xF4 && c1 >= 0x90)) return false;",
                "            i += 4; continue;",
                "        }",
                "        return false;",
                "    }",
                "    return true;",
                "}",
                "inline std::optional<std::string> _meme_string_from_bytes(const std::vector<uint8_t>& b) {",
                "    if (!_meme_is_valid_utf8_no_nul(b)) return std::nullopt;",
                "    return std::string(reinterpret_cast<const char*>(b.data()), b.size());",
                "}",
                "",
            ]
        )

    if gen.uses_base64:
        helpers.extend(
            [
                "inline std::string _meme_base64_encode(const std::vector<uint8_t>& d) {",
                "    static const char kT[] = \"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/\";",
                "    std::string out;",
                "    out.reserve(((d.size() + 2) / 3) * 4);",
                "    for (std::size_t i = 0; i < d.size(); i += 3) {",
                "        uint32_t a = d[i];",
                "        uint32_t b1 = (i + 1 < d.size()) ? d[i + 1] : 0;",
                "        uint32_t c1 = (i + 2 < d.size()) ? d[i + 2] : 0;",
                "        uint32_t tri = (a << 16) | (b1 << 8) | c1;",
                "        out.push_back(kT[(tri >> 18) & 63]);",
                "        out.push_back(kT[(tri >> 12) & 63]);",
                "        out.push_back((i + 1 < d.size()) ? kT[(tri >> 6) & 63] : '=');",
                "        out.push_back((i + 2 < d.size()) ? kT[tri & 63] : '=');",
                "    }",
                "    return out;",
                "}",
                "inline int _meme_b64_val(unsigned char c) {",
                "    if (c >= 'A' && c <= 'Z') return c - 'A';",
                "    if (c >= 'a' && c <= 'z') return c - 'a' + 26;",
                "    if (c >= '0' && c <= '9') return c - '0' + 52;",
                "    if (c == '+') return 62;",
                "    if (c == '/') return 63;",
                "    return -1;",
                "}",
                "inline std::optional<std::vector<uint8_t>> _meme_base64_decode(const std::string& s) {",
                "    if (s.empty()) return std::vector<uint8_t>{};",
                "    if (s.size() % 4 != 0) return std::nullopt;",
                "    std::vector<uint8_t> out;",
                "    out.reserve((s.size() / 4) * 3);",
                "    for (std::size_t i = 0; i < s.size(); i += 4) {",
                "        unsigned char c0 = static_cast<unsigned char>(s[i]);",
                "        unsigned char c1 = static_cast<unsigned char>(s[i + 1]);",
                "        unsigned char c2 = static_cast<unsigned char>(s[i + 2]);",
                "        unsigned char c3 = static_cast<unsigned char>(s[i + 3]);",
                "        int v0 = _meme_b64_val(c0), v1 = _meme_b64_val(c1);",
                "        if (v0 < 0 || v1 < 0) return std::nullopt;",
                "        if (c2 == '=') {",
                "            if (c3 != '=' || i + 4 != s.size() || (v1 & 0x0F) != 0) return std::nullopt;",
                "            out.push_back(static_cast<uint8_t>((v0 << 2) | (v1 >> 4)));",
                "        } else if (c3 == '=') {",
                "            if (i + 4 != s.size()) return std::nullopt;",
                "            int v2 = _meme_b64_val(c2);",
                "            if (v2 < 0 || (v2 & 0x03) != 0) return std::nullopt;",
                "            out.push_back(static_cast<uint8_t>((v0 << 2) | (v1 >> 4)));",
                "            out.push_back(static_cast<uint8_t>(((v1 & 0x0F) << 4) | (v2 >> 2)));",
                "        } else {",
                "            int v2 = _meme_b64_val(c2), v3 = _meme_b64_val(c3);",
                "            if (v2 < 0 || v3 < 0) return std::nullopt;",
                "            out.push_back(static_cast<uint8_t>((v0 << 2) | (v1 >> 4)));",
                "            out.push_back(static_cast<uint8_t>(((v1 & 0x0F) << 4) | (v2 >> 2)));",
                "            out.push_back(static_cast<uint8_t>(((v2 & 0x03) << 6) | v3));",
                "        }",
                "    }",
                "    return out;",
                "}",
                "",
            ]
        )

    if gen.uses_optional_helpers:
        helpers.extend(
            [
                "template <typename T>",
                "T _meme_unwrap(const std::optional<T>& opt) {",
                "    if (!opt.has_value()) {",
                "        std::cout << \"Unwrap failed: Optional value is nothing\\n\";",
                "        std::exit(1);",
                "    }",
                "    return *opt;",
                "}",
                "",
                "template <typename T>",
                "T _meme_unwrap(const _MemeBoxOpt<T>& opt) {",
                "    if (!opt.has_value()) {",
                "        std::cout << \"Unwrap failed: Optional value is nothing\\n\";",
                "        std::exit(1);",
                "    }",
                "    return *opt;",
                "}",
                "",
                "template <typename T, typename F>",
                "T _meme_unwrap_or_else(const std::optional<T>& opt, F default_fn) {",
                "    if (opt.has_value()) return *opt;",
                "    return default_fn();",
                "}",
                "",
                "template <typename T, typename F>",
                "T _meme_unwrap_or_else(const _MemeBoxOpt<T>& opt, F default_fn) {",
                "    if (opt.has_value()) return *opt;",
                "    return default_fn();",
                "}",
                "",
            ]
        )

    if gen.uses_random:
        helpers.extend(
            [
                "inline uint64_t& _meme_rng_state() {",
                "    static uint64_t state = 88172645463325252ULL;",
                "    return state;",
                "}",
                "inline void _meme_seed_random(long long seed) {",
                "    _meme_rng_state() = static_cast<uint64_t>(seed);",
                "}",
                "inline uint64_t _meme_rand64() {",
                "    uint64_t& s = _meme_rng_state();",
                "    s += 0x9E3779B97F4A7C15ULL;",
                "    uint64_t z = s;",
                "    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;",
                "    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;",
                "    return z ^ (z >> 31);",
                "}",
                "inline double _meme_rand_float() {",
                "    return static_cast<double>(_meme_rand64() >> 11) * (1.0 / 9007199254740992.0);",
                "}",
                "inline double _meme_rand_float_range(double lo, double hi) {",
                "    if (!std::isfinite(lo) || !std::isfinite(hi) || lo > hi || !std::isfinite(hi - lo)) {",
                "        std::cerr << \"Error: random float range invalid\\n\";",
                "        std::exit(1);",
                "    }",
                "    double r = _meme_rand_float();",
                "    if (lo == hi) return lo;",
                "    double v = lo + r * (hi - lo);",
                "    if (v >= hi) v = std::nextafter(hi, lo);",
                "    return v;",
                "}",
                "inline long long _meme_rand_int(long long lo, long long hi) {",
                "    if (hi < lo) {",
                "        std::cerr << \"Error: random integer range invalid\\n\";",
                "        std::exit(1);",
                "    }",
                "    if (hi == lo) return lo;",
                "    uint64_t diff = static_cast<uint64_t>(hi) - static_cast<uint64_t>(lo);",
                "    if (diff == UINT64_MAX) return static_cast<long long>(_meme_rand64());",
                "    uint64_t range = diff + 1ULL;",
                "    uint64_t threshold = (0ULL - range) % range;",
                "    for (;;) {",
                "        uint64_t r = _meme_rand64();",
                "        if (r >= threshold) return static_cast<long long>(static_cast<uint64_t>(lo) + (r % range));",
                "    }",
                "}",
                "inline _MemeCow<std::vector<long long>> _meme_rand_list(long long count, long long lo, long long hi) {",
                "    std::vector<long long> out;",
                "    if (count > 0) {",
                "        out.reserve(static_cast<std::size_t>(count));",
                "        for (long long i = 0; i < count; ++i) out.push_back(_meme_rand_int(lo, hi));",
                "    }",
                "    return _MemeCow<std::vector<long long>>(std::move(out));",
                "}",
                "",
            ]
        )

    if gen.uses_csprng:
        helpers.extend(
            [
                "inline void _meme_os_random_bytes(unsigned char* buf, std::size_t len) {",
                "#if defined(__APPLE__) || defined(__FreeBSD__) || defined(__OpenBSD__) || defined(__NetBSD__)",
                "    if (len > 0) arc4random_buf(buf, len);",
                "#else",
                "    std::size_t off = 0;",
                "    while (off < len) {",
                "        ssize_t n = ::getrandom(buf + off, len - off, 0);",
                "        if (n > 0) { off += static_cast<std::size_t>(n); continue; }",
                "        if (n < 0 && errno == EINTR) continue;",
                "        if (n < 0 && errno == ENOSYS) {",
                "            int fd = ::open(\"/dev/urandom\", O_RDONLY | O_CLOEXEC);",
                "            if (fd < 0) { std::cerr << \"Error: failed to read OS random bytes\\n\"; std::exit(1); }",
                "            while (off < len) {",
                "                ssize_t r = ::read(fd, buf + off, len - off);",
                "                if (r > 0) { off += static_cast<std::size_t>(r); continue; }",
                "                if (r < 0 && errno == EINTR) continue;",
                "                ::close(fd);",
                "                std::cerr << \"Error: failed to read OS random bytes\\n\";",
                "                std::exit(1);",
                "            }",
                "            ::close(fd);",
                "            return;",
                "        }",
                "        std::cerr << \"Error: failed to read OS random bytes\\n\";",
                "        std::exit(1);",
                "    }",
                "#endif",
                "}",
                "inline std::string _meme_secure_random_hex(long long n_bytes) {",
                "    if (n_bytes < 0 || n_bytes > 1048576) {",
                "        std::cerr << \"Error: secure random byte count out of range (0..1048576)\\n\";",
                "        std::exit(1);",
                "    }",
                "    if (n_bytes == 0) return \"\";",
                "    std::vector<unsigned char> buf(static_cast<std::size_t>(n_bytes));",
                "    _meme_os_random_bytes(buf.data(), buf.size());",
                "    static const char kHex[] = \"0123456789abcdef\";",
                "    std::string out(buf.size() * 2, '0');",
                "    for (std::size_t i = 0; i < buf.size(); ++i) {",
                "        out[i * 2] = kHex[(buf[i] >> 4) & 0x0F];",
                "        out[i * 2 + 1] = kHex[buf[i] & 0x0F];",
                "    }",
                "    return out;",
                "}",
                "inline uint64_t _meme_csprng_u64() {",
                "    unsigned char b[8];",
                "    _meme_os_random_bytes(b, 8);",
                "    uint64_t v = 0;",
                "    for (int i = 0; i < 8; ++i) v |= static_cast<uint64_t>(b[i]) << (i * 8);",
                "    return v;",
                "}",
                "inline long long _meme_secure_random_int(long long lo, long long hi) {",
                "    if (hi < lo) {",
                "        std::cerr << \"Error: secure random range invalid\\n\";",
                "        std::exit(1);",
                "    }",
                "    if (hi == lo) return lo;",
                "    uint64_t diff = static_cast<uint64_t>(hi) - static_cast<uint64_t>(lo);",
                "    if (diff == UINT64_MAX) return static_cast<long long>(_meme_csprng_u64());",
                "    uint64_t range = diff + 1ULL;",
                "    uint64_t threshold = (0ULL - range) % range;",
                "    for (;;) {",
                "        uint64_t r = _meme_csprng_u64();",
                "        if (r >= threshold) return static_cast<long long>(static_cast<uint64_t>(lo) + (r % range));",
                "    }",
                "}",
                "inline std::string _meme_random_uuid() {",
                "    unsigned char b[16];",
                "    _meme_os_random_bytes(b, 16);",
                "    b[6] = static_cast<unsigned char>((b[6] & 0x0F) | 0x40);",
                "    b[8] = static_cast<unsigned char>((b[8] & 0x3F) | 0x80);",
                "    char out[37];",
                "    std::snprintf(out, sizeof(out), \"%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x\",",
                "                  b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7],",
                "                  b[8], b[9], b[10], b[11], b[12], b[13], b[14], b[15]);",
                "    return std::string(out, 36);",
                "}",
                "",
            ]
        )

    if gen.uses_read_line_opt or gen.uses_input:
        helpers.extend(
            [
                "inline std::optional<std::string> _meme_read_line_opt(const std::string& prompt) {",
                "    const char* q = std::getenv(\"MEME_QUIET_PROMPTS\");",
                "    bool quiet = false;",
                "    if (q) {",
                "        std::string raw_q(q);",
                "        std::size_t qa = 0;",
                "        while (qa < raw_q.size() && std::isspace(static_cast<unsigned char>(raw_q[qa]))) ++qa;",
                "        std::size_t qb = raw_q.size();",
                "        while (qb > qa && std::isspace(static_cast<unsigned char>(raw_q[qb - 1]))) --qb;",
                "        std::string qs = raw_q.substr(qa, qb - qa);",
                "        for (char& c : qs) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));",
                "        quiet = (qs == \"1\" || qs == \"true\" || qs == \"yes\");",
                "    }",
                "    if (!prompt.empty() && !quiet) {",
                "        std::cout << prompt << std::flush;",
                "    }",
                "    std::string buf;",
                "    for (;;) {",
                "        char ch = '\\0';",
                "        ssize_t n = ::read(STDIN_FILENO, &ch, 1);",
                "        if (n < 0) {",
                "            if (errno == EINTR) continue;",
                "            break;",
                "        }",
                "        if (n == 0) break;",
                "        buf.push_back(ch);",
                "        if (ch == '\\n') break;",
                "    }",
                "    if (buf.empty()) return std::nullopt;",
                "    if (!buf.empty() && buf.back() == '\\n') buf.pop_back();",
                "    if (!buf.empty() && buf.back() == '\\r') buf.pop_back();",
                "    return std::make_optional(std::move(buf));",
                "}",
                "",
            ]
        )

    if gen.uses_input:
        helpers.extend(
            [
                "inline std::string _meme_read_line(const std::string& prompt) {",
                "    auto opt = _meme_read_line_opt(prompt);",
                "    return opt.has_value() ? std::move(*opt) : std::string();",
                "}",
                "inline long long _meme_parse_int(const std::string& s) {",
                "    std::size_t a = 0;",
                "    while (a < s.size() && std::isspace(static_cast<unsigned char>(s[a]))) ++a;",
                "    std::size_t b = s.size();",
                "    while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;",
                "    std::string ts = s.substr(a, b - a);",
                "    if (ts.empty()) {",
                "        std::cout << \"Error parsing integer: \" << s << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    try {",
                "        std::size_t idx = 0;",
                "        long long v = std::stoll(ts, &idx);",
                "        if (idx != ts.size()) {",
                "            std::cout << \"Error parsing integer: \" << s << \"\\n\";",
                "            std::exit(1);",
                "        }",
                "        return v;",
                "    } catch (...) {",
                "        std::cout << \"Error parsing integer: \" << s << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "}",
                "inline double _meme_parse_float(const std::string& s) {",
                "    try {",
                "        std::size_t idx = 0;",
                "        return std::stod(s, &idx);",
                "    } catch (...) {",
                "        return 0.0;",
                "    }",
                "}",
                "inline bool _meme_parse_bool(const std::string& s) {",
                "    std::size_t a = 0;",
                "    while (a < s.size() && std::isspace(static_cast<unsigned char>(s[a]))) ++a;",
                "    std::size_t b = s.size();",
                "    while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;",
                "    std::string low;",
                "    low.reserve(b - a);",
                "    for (std::size_t i = a; i < b; ++i) {",
                "        low.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(s[i]))));",
                "    }",
                "    return low == \"true\" || low == \"1\" || low == \"yes\";",
                "}",
                "",
            ]
        )

    if gen.uses_str_helpers or gen.uses_file_io:
        helpers.extend(
            [
                "inline std::string _meme_trim(const std::string& s) {",
                "    std::size_t a = 0;",
                "    while (a < s.size() && std::isspace(static_cast<unsigned char>(s[a]))) ++a;",
                "    std::size_t b = s.size();",
                "    while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;",
                "    return s.substr(a, b - a);",
                "}",
                "inline long long _meme_str_len(const std::string& s) {",
                "    long long count = 0;",
                "    for (unsigned char c : s) {",
                "        if ((c & 0xC0) != 0x80) ++count;",
                "    }",
                "    return count;",
                "}",
                "inline std::string _meme_str_slice(const std::string& s, long long start, long long end) {",
                "    if (start < 0) start = 0;",
                "    if (end <= start) return std::string();",
                "    std::size_t byte_start = s.size();",
                "    std::size_t byte_end = s.size();",
                "    long long cp_idx = 0;",
                "    for (std::size_t i = 0; i < s.size(); ++i) {",
                "        unsigned char c = static_cast<unsigned char>(s[i]);",
                "        if ((c & 0xC0) != 0x80) {",
                "            if (cp_idx == start) byte_start = i;",
                "            if (cp_idx == end) { byte_end = i; break; }",
                "            ++cp_idx;",
                "        }",
                "    }",
                "    if (byte_start >= s.size() || byte_end <= byte_start) return std::string();",
                "    return s.substr(byte_start, byte_end - byte_start);",
                "}",
                "inline bool _meme_ends_with_ci(const std::string& s, const std::string& suf) {",
                "    std::string ts = _meme_trim(s);",
                "    if (ts.size() < suf.size()) return false;",
                "    std::size_t off = ts.size() - suf.size();",
                "    for (std::size_t i = 0; i < suf.size(); ++i) {",
                "        if (std::tolower(static_cast<unsigned char>(ts[off + i])) != std::tolower(static_cast<unsigned char>(suf[i]))) return false;",
                "    }",
                "    return true;",
                "}",
                "inline bool _meme_starts_with(const std::string& s, const std::string& pre) {",
                "    return s.size() >= pre.size() && s.compare(0, pre.size(), pre) == 0;",
                "}",
                "inline std::string _meme_str_upper(const std::string& s) {",
                "    std::string out;",
                "    out.reserve(s.size());",
                "    for (unsigned char c : s) out.push_back(static_cast<char>(std::toupper(c)));",
                "    return out;",
                "}",
                "inline std::string _meme_str_lower(const std::string& s) {",
                "    std::string out;",
                "    out.reserve(s.size());",
                "    for (unsigned char c : s) out.push_back(static_cast<char>(std::tolower(c)));",
                "    return out;",
                "}",
                "inline std::string _meme_str_replace(const std::string& s, const std::string& old_sub, const std::string& new_sub) {",
                "    if (old_sub.empty()) {",
                "        std::string out = new_sub;",
                "        for (char c : s) {",
                "            out.push_back(c);",
                "            out += new_sub;",
                "        }",
                "        return out;",
                "    }",
                "    std::string out;",
                "    std::size_t pos = 0;",
                "    while (true) {",
                "        std::size_t found = s.find(old_sub, pos);",
                "        if (found == std::string::npos) {",
                "            out.append(s, pos, std::string::npos);",
                "            break;",
                "        }",
                "        out.append(s, pos, found - pos);",
                "        out += new_sub;",
                "        pos = found + old_sub.size();",
                "    }",
                "    return out;",
                "}",
                "inline _MemeCow<std::vector<std::string>> _meme_str_split(const std::string& s, const std::string& sep) {",
                "    if (sep.empty()) {",
                "        std::cout << \"Error: empty separator in split\\n\";",
                "        std::exit(1);",
                "    }",
                "    std::vector<std::string> out;",
                "    std::size_t pos = 0;",
                "    while (true) {",
                "        std::size_t found = s.find(sep, pos);",
                "        if (found == std::string::npos) {",
                "            out.push_back(s.substr(pos));",
                "            break;",
                "        }",
                "        out.push_back(s.substr(pos, found - pos));",
                "        pos = found + sep.size();",
                "    }",
                "    return _MemeCow<std::vector<std::string>>(std::move(out));",
                "}",
                "inline std::string _meme_str_join(const std::vector<std::string>& items, const std::string& sep) {",
                "    std::string out;",
                "    for (std::size_t i = 0; i < items.size(); ++i) {",
                "        if (i > 0) out += sep;",
                "        out += items[i];",
                "    }",
                "    return out;",
                "}",
                "inline std::string _meme_str_join(const _MemeCow<std::vector<std::string>>& items, const std::string& sep) {",
                "    return _meme_str_join(items.read(), sep);",
                "}",
                "inline long long _meme_str_index_of(const std::string& s, const std::string& sub) {",
                "    std::size_t pos = s.find(sub);",
                "    if (pos == std::string::npos) return -1LL;",
                "    long long cp = 0;",
                "    for (std::size_t i = 0; i < pos; ++i) {",
                "        if ((static_cast<unsigned char>(s[i]) & 0xC0) != 0x80) ++cp;",
                "    }",
                "    return cp;",
                "}",
                "inline std::string _meme_char_at(const std::string& s, long long idx) {",
                "    if (idx >= 0) {",
                "        long long cp_idx = 0;",
                "        std::size_t byte_start = 0;",
                "        std::size_t byte_end = s.size();",
                "        bool found = false;",
                "        for (std::size_t i = 0; i < s.size(); ++i) {",
                "            unsigned char c = static_cast<unsigned char>(s[i]);",
                "            if ((c & 0xC0) != 0x80) {",
                "                if (found) {",
                "                    byte_end = i;",
                "                    break;",
                "                }",
                "                if (cp_idx == idx) {",
                "                    byte_start = i;",
                "                    found = true;",
                "                }",
                "                ++cp_idx;",
                "            }",
                "        }",
                "        if (found && byte_end > byte_start) {",
                "            return s.substr(byte_start, byte_end - byte_start);",
                "        }",
                "    }",
                "    std::cout << \"Error: string index \" << idx << \" out of range\\n\";",
                "    std::exit(1);",
                "}",
                "inline long long _meme_number_of(const std::string& s) {",
                "    if (s.empty()) {",
                "        std::cout << \"Error: empty string in number of\\n\";",
                "        std::exit(1);",
                "    }",
                "    const unsigned char* p = reinterpret_cast<const unsigned char*>(s.data());",
                "    unsigned char c = p[0];",
                "    if (c < 0x80) return c;",
                "    if ((c & 0xE0) == 0xC0 && s.size() >= 2) {",
                "        return ((c & 0x1F) << 6) | (p[1] & 0x3F);",
                "    }",
                "    if ((c & 0xF0) == 0xE0 && s.size() >= 3) {",
                "        return ((c & 0x0F) << 12) | ((p[1] & 0x3F) << 6) | (p[2] & 0x3F);",
                "    }",
                "    if ((c & 0xF8) == 0xF0 && s.size() >= 4) {",
                "        return ((c & 0x07) << 18) | ((p[1] & 0x3F) << 12) | ((p[2] & 0x3F) << 6) | (p[3] & 0x3F);",
                "    }",
                "    return c;",
                "}",
                "inline std::string _meme_character_of(long long cp) {",
                "    if (cp < 0 || cp > 0x10FFFF || (cp >= 0xD800 && cp <= 0xDFFF)) {",
                "        std::cout << \"Error: invalid codepoint \" << cp << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    std::string res;",
                "    if (cp <= 0x7F) {",
                "        res.push_back(static_cast<char>(cp));",
                "    } else if (cp <= 0x7FF) {",
                "        res.push_back(static_cast<char>(0xC0 | (cp >> 6)));",
                "        res.push_back(static_cast<char>(0x80 | (cp & 0x3F)));",
                "    } else if (cp <= 0xFFFF) {",
                "        res.push_back(static_cast<char>(0xE0 | (cp >> 12)));",
                "        res.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));",
                "        res.push_back(static_cast<char>(0x80 | (cp & 0x3F)));",
                "    } else {",
                "        res.push_back(static_cast<char>(0xF0 | (cp >> 18)));",
                "        res.push_back(static_cast<char>(0x80 | ((cp >> 12) & 0x3F)));",
                "        res.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));",
                "        res.push_back(static_cast<char>(0x80 | (cp & 0x3F)));",
                "    }",
                "    return res;",
                "}",
                "",
            ]
        )

    if gen.uses_json_io or gen.uses_file_io or gen.uses_json_records:
        helpers.extend(
            [
                "inline std::filesystem::path _meme_resolve_path(const std::string& path) {",
                "    std::string p_str = _meme_trim(path);",
                "    if (p_str.find('\\0') != std::string::npos) {",
                "        return std::filesystem::path(p_str);",
                "    }",
                "    std::filesystem::path p(p_str);",
                "    std::error_code ec;",
                "    if (std::filesystem::exists(p, ec) || p.is_absolute()) return p;",
                "    if (const char* sd = std::getenv(\"MEME_SOURCE_DIR\")) {",
                "        std::string sds = _meme_trim(sd);",
                "        if (!sds.empty() && sds.find('\\0') == std::string::npos) {",
                "            std::filesystem::path cand = std::filesystem::path(sds) / p;",
                "            if (std::filesystem::exists(cand, ec)) return cand;",
                "        }",
                "    }",
                "    return p;",
                "}",
                "inline bool _meme_try_read_file_raw(const std::filesystem::path& rp, std::string& out) {",
                "    if (rp.native().find('\\0') != std::string::npos) return false;",
                "    int fd = ::open(rp.c_str(), O_RDONLY | O_NONBLOCK);",
                "    if (fd < 0) return false;",
                "    struct stat st{};",
                "    if (::fstat(fd, &st) != 0 || !S_ISREG(st.st_mode)) {",
                "        ::close(fd);",
                "        return false;",
                "    }",
                "    int fl = ::fcntl(fd, F_GETFL, 0);",
                "    if (fl >= 0) ::fcntl(fd, F_SETFL, fl & ~O_NONBLOCK);",
                "    out.clear();",
                "    if (st.st_size > 0) {",
                "        out.reserve(static_cast<std::size_t>(st.st_size));",
                "    }",
                "    char buf[8192];",
                "    for (;;) {",
                "        ssize_t n = ::read(fd, buf, sizeof(buf));",
                "        if (n < 0) {",
                "            if (errno == EINTR) continue;",
                "            ::close(fd);",
                "            out.clear();",
                "            return false;",
                "        }",
                "        if (n == 0) break;",
                "        out.append(buf, static_cast<std::size_t>(n));",
                "    }",
                "    ::close(fd);",
                "    return true;",
                "}",
            ]
        )

    if gen.uses_json_records or gen.uses_json_list_opt:
        helpers.extend(_CPP_JSON_PARSER_HELPERS)

    if gen.uses_file_io:
        helpers.extend(
            [
                "inline bool _meme_has_symlink_ancestor(const std::string& p) {",
                "    if (p.empty()) return false;",
                "    for (std::size_t i = 1; i < p.size(); ++i) {",
                "        if (p[i] == '/' && p[i - 1] != '/') {",
                "            std::string prefix = p.substr(0, i);",
                "            struct stat lst{};",
                "            if (::lstat(prefix.c_str(), &lst) == 0 && S_ISLNK(lst.st_mode)) {",
                "                return true;",
                "            }",
                "        }",
                "    }",
                "    return false;",
                "}",
                "inline bool _meme_file_exists(const std::string& path) {",
                "    std::filesystem::path rp = _meme_resolve_path(path);",
                "    if (rp.native().find('\\0') != std::string::npos) return false;",
                "    struct stat st{};",
                "    return ::stat(rp.c_str(), &st) == 0 && S_ISREG(st.st_mode);",
                "}",
                "inline std::string _meme_read_file_string(const std::string& path) {",
                "    std::string out;",
                "    if (!_meme_try_read_file_raw(_meme_resolve_path(path), out)) {",
                "        std::cout << \"Error reading file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    return out;",
                "}",
                "inline _MemeCow<std::vector<std::string>> _meme_read_file_lines(const std::string& path) {",
                "    std::string raw = _meme_read_file_string(path);",
                "    if (raw.empty()) {",
                "        return _MemeCow<std::vector<std::string>>{};",
                "    }",
                "    if (raw.back() == '\\n') {",
                "        raw.pop_back();",
                "    }",
                "    std::vector<std::string> res;",
                "    size_t start = 0;",
                "    while (start <= raw.size()) {",
                "        size_t pos = raw.find('\\n', start);",
                "        if (pos == std::string::npos) {",
                "            res.push_back(raw.substr(start));",
                "            break;",
                "        }",
                "        res.push_back(raw.substr(start, pos - start));",
                "        start = pos + 1;",
                "    }",
                "    return _MemeCow<std::vector<std::string>>(std::move(res));",
                "}",
                "inline std::optional<std::string> _meme_read_file_string_opt(const std::string& path) {",
                "    std::string out;",
                "    if (!_meme_try_read_file_raw(_meme_resolve_path(path), out)) {",
                "        return std::nullopt;",
                "    }",
                "    return std::make_optional(std::move(out));",
                "}",
                "inline std::optional<_MemeCow<std::vector<std::string>>> _meme_read_file_lines_opt(const std::string& path) {",
                "    auto raw_opt = _meme_read_file_string_opt(path);",
                "    if (!raw_opt.has_value()) {",
                "        return std::nullopt;",
                "    }",
                "    std::string raw = *raw_opt;",
                "    if (raw.empty()) {",
                "        return std::make_optional(_MemeCow<std::vector<std::string>>{});",
                "    }",
                "    if (raw.back() == '\\n') {",
                "        raw.pop_back();",
                "    }",
                "    std::vector<std::string> res;",
                "    size_t start = 0;",
                "    while (start <= raw.size()) {",
                "        size_t pos = raw.find('\\n', start);",
                "        if (pos == std::string::npos) {",
                "            res.push_back(raw.substr(start));",
                "            break;",
                "        }",
                "        res.push_back(raw.substr(start, pos - start));",
                "        start = pos + 1;",
                "    }",
                "    return std::make_optional(_MemeCow<std::vector<std::string>>(std::move(res)));",
                "}",
                "inline void _meme_write_file(const std::string& path, const std::string& content) {",
                "    std::string p = _meme_trim(path);",
                "    if (p.empty() || p.back() == '/' || p.find('\\0') != std::string::npos || _meme_has_symlink_ancestor(p)) {",
                "        std::cout << \"Error writing file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    struct stat lst{};",
                "    if (::lstat(p.c_str(), &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode))) {",
                "        std::cout << \"Error writing file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    std::size_t slash = p.rfind('/');",
                "    std::string dir_prefix = (slash != std::string::npos) ? p.substr(0, slash + 1) : std::string();",
                "    std::string tmpl = dir_prefix + \".meme_tmp_XXXXXX\";",
                "    std::vector<char> tmp_buf(tmpl.begin(), tmpl.end());",
                "    tmp_buf.push_back('\\0');",
                "    int fd = ::mkstemp(tmp_buf.data());",
                "    if (fd >= 0) {",
                "        mode_t _m = ::umask(0); ::umask(_m);",
                "        if (::fchmod(fd, 0666 & ~_m) != 0) {",
                "            ::close(fd);",
                "            ::unlink(tmp_buf.data());",
                "            fd = -1;",
                "        }",
                "    }",
                "    if (fd < 0) {",
                "        std::cout << \"Error writing file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    std::size_t off = 0;",
                "    while (off < content.size()) {",
                "        ssize_t w = ::write(fd, content.data() + off, content.size() - off);",
                "        if (w <= 0) {",
                "            if (w < 0 && errno == EINTR) continue;",
                "            ::close(fd);",
                "            ::unlink(tmp_buf.data());",
                "            std::cout << \"Error writing file: \" << path << \"\\n\";",
                "            std::exit(1);",
                "        }",
                "        off += static_cast<std::size_t>(w);",
                "    }",
                "    if (::close(fd) != 0) {",
                "        ::unlink(tmp_buf.data());",
                "        std::cout << \"Error writing file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    if ((::lstat(p.c_str(), &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode))) || ::rename(tmp_buf.data(), p.c_str()) != 0) {",
                "        ::unlink(tmp_buf.data());",
                "        std::cout << \"Error writing file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "}",
                "inline void _meme_append_file(const std::string& path, const std::string& content) {",
                "    std::string p = _meme_trim(path);",
                "    if (p.empty() || p.back() == '/' || p.find('\\0') != std::string::npos || _meme_has_symlink_ancestor(p)) {",
                "        std::cout << \"Error writing file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    struct stat lst{};",
                "    if (::lstat(p.c_str(), &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode))) {",
                "        std::cout << \"Error writing file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    int fd = ::open(p.c_str(), O_WRONLY | O_CREAT | O_APPEND | O_NOFOLLOW | O_NONBLOCK, 0644);",
                "    if (fd < 0) {",
                "        std::cout << \"Error writing file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    struct stat fst{};",
                "    if (::fstat(fd, &fst) != 0 || !S_ISREG(fst.st_mode)) {",
                "        ::close(fd);",
                "        std::cout << \"Error writing file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    int fl = ::fcntl(fd, F_GETFL, 0);",
                "    if (fl >= 0) ::fcntl(fd, F_SETFL, fl & ~O_NONBLOCK);",
                "    std::size_t off = 0;",
                "    while (off < content.size()) {",
                "        ssize_t w = ::write(fd, content.data() + off, content.size() - off);",
                "        if (w <= 0) {",
                "            if (w < 0 && errno == EINTR) continue;",
                "            ::close(fd);",
                "            std::cout << \"Error writing file: \" << path << \"\\n\";",
                "            std::exit(1);",
                "        }",
                "        off += static_cast<std::size_t>(w);",
                "    }",
                "    if (::close(fd) != 0) {",
                "        std::cout << \"Error writing file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "}",
                "inline bool _meme_safe_copy_bytes(const std::string& rsrc, const std::string& dst_raw) {",
                "    if (rsrc.find('\\0') != std::string::npos) return false;",
                "    std::string p = _meme_trim(dst_raw);",
                "    if (p.empty() || p.back() == '/' || p.find('\\0') != std::string::npos || _meme_has_symlink_ancestor(p)) {",
                "        return false;",
                "    }",
                "    struct stat lst{};",
                "    if (::lstat(p.c_str(), &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode))) {",
                "        return false;",
                "    }",
                "    int fin_fd = ::open(rsrc.c_str(), O_RDONLY | O_NONBLOCK);",
                "    if (fin_fd < 0) return false;",
                "    struct stat st{};",
                "    if (::fstat(fin_fd, &st) != 0 || !S_ISREG(st.st_mode)) {",
                "        ::close(fin_fd);",
                "        return false;",
                "    }",
                "    int fl = ::fcntl(fin_fd, F_GETFL, 0);",
                "    if (fl >= 0) ::fcntl(fin_fd, F_SETFL, fl & ~O_NONBLOCK);",
                "    std::size_t slash = p.rfind('/');",
                "    std::string dir_prefix = (slash != std::string::npos) ? p.substr(0, slash + 1) : std::string();",
                "    std::string tmpl = dir_prefix + \".meme_tmp_XXXXXX\";",
                "    std::vector<char> tmp_buf(tmpl.begin(), tmpl.end());",
                "    tmp_buf.push_back('\\0');",
                "    int fd = ::mkstemp(tmp_buf.data());",
                "    if (fd >= 0) {",
                "        mode_t _m = ::umask(0); ::umask(_m);",
                "        if (::fchmod(fd, 0666 & ~_m) != 0) {",
                "            ::close(fd);",
                "            ::unlink(tmp_buf.data());",
                "            fd = -1;",
                "        }",
                "    }",
                "    if (fd < 0) {",
                "        ::close(fin_fd);",
                "        return false;",
                "    }",
                "    char buf[8192];",
                "    bool read_err = false;",
                "    for (;;) {",
                "        ssize_t nr = ::read(fin_fd, buf, sizeof(buf));",
                "        if (nr < 0) {",
                "            if (errno == EINTR) continue;",
                "            read_err = true;",
                "            break;",
                "        }",
                "        if (nr == 0) break;",
                "        std::size_t chunk = static_cast<std::size_t>(nr);",
                "        std::size_t off = 0;",
                "        while (off < chunk) {",
                "            ssize_t w = ::write(fd, buf + off, chunk - off);",
                "            if (w <= 0) {",
                "                if (w < 0 && errno == EINTR) continue;",
                "                ::close(fin_fd);",
                "                ::close(fd);",
                "                ::unlink(tmp_buf.data());",
                "                return false;",
                "            }",
                "            off += static_cast<std::size_t>(w);",
                "        }",
                "    }",
                "    ::close(fin_fd);",
                "    if (read_err || ::close(fd) != 0) {",
                "        ::unlink(tmp_buf.data());",
                "        return false;",
                "    }",
                "    if ((::lstat(p.c_str(), &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode))) || ::rename(tmp_buf.data(), p.c_str()) != 0) {",
                "        ::unlink(tmp_buf.data());",
                "        return false;",
                "    }",
                "    return true;",
                "}",
                "inline void _meme_copy_file(const std::string& src, const std::string& dst) {",
                "    std::string rsrc = _meme_resolve_path(src).string();",
                "    if (!_meme_safe_copy_bytes(rsrc, dst)) {",
                "        std::cout << \"Error copying file: \" << src << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "}",
                "inline void _meme_move_file(const std::string& src, const std::string& dst) {",
                "    std::string rsrc = _meme_trim(src);",
                "    if (rsrc.empty() || rsrc.back() == '/' || rsrc.find('\\0') != std::string::npos || _meme_has_symlink_ancestor(rsrc)) {",
                "        std::cout << \"Error moving file: \" << src << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    struct stat st{};",
                "    if (::lstat(rsrc.c_str(), &st) != 0 || S_ISLNK(st.st_mode) || !S_ISREG(st.st_mode)) {",
                "        std::cout << \"Error moving file: \" << src << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    std::string target = _meme_trim(dst);",
                "    struct stat lst{};",
                "    if (target.empty() || target.back() == '/' || target.find('\\0') != std::string::npos || _meme_has_symlink_ancestor(target) || (::lstat(target.c_str(), &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode)))) {",
                "        std::cout << \"Error moving file: \" << src << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    if (::rename(rsrc.c_str(), target.c_str()) != 0) {",
                "        if (errno != EXDEV || !_meme_safe_copy_bytes(rsrc, target) || ::unlink(rsrc.c_str()) != 0) {",
                "            std::cout << \"Error moving file: \" << src << \"\\n\";",
                "            std::exit(1);",
                "        }",
                "    }",
                "}",
                "inline void _meme_rename_file(const std::string& path, const std::string& new_name) {",
                "    std::string p = _meme_trim(path);",
                "    if (p.empty() || p.back() == '/' || p.find('\\0') != std::string::npos || _meme_has_symlink_ancestor(p)) {",
                "        std::cout << \"Error renaming file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    struct stat st{};",
                "    if (::lstat(p.c_str(), &st) != 0 || S_ISLNK(st.st_mode) || !S_ISREG(st.st_mode)) {",
                "        std::cout << \"Error renaming file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    std::string nn = _meme_trim(new_name);",
                "    if (nn.empty() || nn == \".\" || nn == \"..\" || nn.find('/') != std::string::npos || nn.find('\\\\') != std::string::npos || nn.find('\\0') != std::string::npos) {",
                "        std::cout << \"Error renaming file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    std::size_t slash = p.rfind('/');",
                "    std::string target = (slash != std::string::npos) ? (p.substr(0, slash + 1) + nn) : nn;",
                "    struct stat lst{};",
                "    if (target.empty() || (::lstat(target.c_str(), &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode)))) {",
                "        std::cout << \"Error renaming file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    if (::rename(p.c_str(), target.c_str()) != 0) {",
                "        if (errno != EXDEV || !_meme_safe_copy_bytes(p, target) || ::unlink(p.c_str()) != 0) {",
                "            std::cout << \"Error renaming file: \" << path << \"\\n\";",
                "            std::exit(1);",
                "        }",
                "    }",
                "}",
            ]
        )
        if gen.uses_sha256_file or gen.uses_bytes:
            helpers.extend(
                [
                    "inline int _meme_open_readonly_nofollow(const std::string& p) {",
                    "    if (p.empty() || p.back() == '/' || p.find('\\0') != std::string::npos || _meme_has_symlink_ancestor(p)) return -1;",
                    "    int fd = ::open(p.c_str(), O_RDONLY | O_NOFOLLOW | O_NONBLOCK);",
                    "    if (fd < 0) return -1;",
                    "    struct stat st{};",
                    "    if (::fstat(fd, &st) != 0 || !S_ISREG(st.st_mode)) { ::close(fd); return -1; }",
                    "    int fl = ::fcntl(fd, F_GETFL, 0);",
                    "    if (fl >= 0) ::fcntl(fd, F_SETFL, fl & ~O_NONBLOCK);",
                    "    return fd;",
                    "}",
                ]
            )
        if gen.uses_sha256_file:
            helpers.extend(
                [
                    "inline std::optional<std::string> _meme_sha256_file(const std::string& path) {",
                    "    std::string p = _meme_trim(path);",
                    "    int fd = _meme_open_readonly_nofollow(p);",
                    "    if (fd < 0) return std::nullopt;",
                    "    _MemeSha256Ctx ctx;",
                    "    uint8_t buf[65536];",
                    "    for (;;) {",
                    "        ssize_t n = ::read(fd, buf, sizeof(buf));",
                    "        if (n > 0) { ctx.update(buf, static_cast<std::size_t>(n)); continue; }",
                    "        if (n == 0) break;",
                    "        if (errno == EINTR) continue;",
                    "        ::close(fd); return std::nullopt;",
                    "    }",
                    "    ::close(fd);",
                    "    return ctx.finalize();",
                    "}",
                ]
            )
        if gen.uses_bytes:
            helpers.extend(
                [
                    "inline std::optional<std::vector<uint8_t>> _meme_read_file_bytes(const std::string& path) {",
                    "    std::string p = _meme_trim(path);",
                    "    int fd = _meme_open_readonly_nofollow(p);",
                    "    if (fd < 0) return std::nullopt;",
                    "    struct stat st{};",
                    "    if (::fstat(fd, &st) != 0 || st.st_size < 0 || st.st_size > 268435456LL) { ::close(fd); return std::nullopt; }",
                    "    std::vector<uint8_t> out;",
                    "    out.reserve(static_cast<std::size_t>(st.st_size));",
                    "    uint8_t buf[65536];",
                    "    for (;;) {",
                    "        ssize_t n = ::read(fd, buf, sizeof(buf));",
                    "        if (n > 0) {",
                    "            if (out.size() + static_cast<std::size_t>(n) > 268435456ULL) { ::close(fd); return std::nullopt; }",
                    "            out.insert(out.end(), buf, buf + n);",
                    "            continue;",
                    "        }",
                    "        if (n == 0) break;",
                    "        if (errno == EINTR) continue;",
                    "        ::close(fd); return std::nullopt;",
                    "    }",
                    "    ::close(fd);",
                    "    return out;",
                    "}",
                    "inline std::optional<std::vector<uint8_t>> _meme_read_file_bytes_chunk(long long count, const std::string& path, long long offset) {",
                    "    if (count < 0 || count > 268435456LL || offset < 0) return std::nullopt;",
                    "    std::string p = _meme_trim(path);",
                    "    int fd = _meme_open_readonly_nofollow(p);",
                    "    if (fd < 0) return std::nullopt;",
                    "    struct stat st{};",
                    "    if (::fstat(fd, &st) != 0) { ::close(fd); return std::nullopt; }",
                    "    if (count == 0 || offset >= static_cast<long long>(st.st_size)) { ::close(fd); return std::vector<uint8_t>{}; }",
                    "    long long rem = static_cast<long long>(st.st_size) - offset;",
                    "    std::size_t want = static_cast<std::size_t>(count < rem ? count : rem);",
                    "    std::vector<uint8_t> out(want);",
                    "    std::size_t got = 0;",
                    "    while (got < want) {",
                    "        std::size_t need = (want - got) < 65536 ? (want - got) : 65536;",
                    "        ssize_t n = ::pread(fd, out.data() + got, need, static_cast<off_t>(offset + static_cast<long long>(got)));",
                    "        if (n > 0) { got += static_cast<std::size_t>(n); continue; }",
                    "        if (n == 0) break;",
                    "        if (errno == EINTR) continue;",
                    "        ::close(fd); return std::nullopt;",
                    "    }",
                    "    ::close(fd);",
                    "    out.resize(got);",
                    "    return out;",
                    "}",
                    "inline void _meme_write_file_bytes(const std::string& path, const std::vector<uint8_t>& data) {",
                    "    std::string p = _meme_trim(path);",
                    "    struct stat lst{};",
                    "    if (p.empty() || p.back() == '/' || p.find('\\0') != std::string::npos || _meme_has_symlink_ancestor(p) || (::lstat(p.c_str(), &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode)))) {",
                    "        std::cout << \"Error writing file: \" << path << \"\\n\";",
                    "        std::exit(1);",
                    "    }",
                    "    std::size_t slash = p.rfind('/');",
                    "    std::string dir = (slash != std::string::npos) ? p.substr(0, slash + 1) : \"\";",
                    "    std::string tmp = dir + \".meme_tmp_XXXXXX\";",
                    "    int fd = ::mkstemp(tmp.data());",
                    "    if (fd >= 0) {",
                    "        mode_t m = ::umask(0); ::umask(m);",
                    "        if (::fchmod(fd, 0666 & ~m) != 0) { ::close(fd); ::unlink(tmp.c_str()); fd = -1; }",
                    "    }",
                    "    if (fd < 0) {",
                    "        std::cout << \"Error writing file: \" << path << \"\\n\";",
                    "        std::exit(1);",
                    "    }",
                    "    std::size_t off = 0;",
                    "    while (off < data.size()) {",
                    "        ssize_t n = ::write(fd, data.data() + off, data.size() - off);",
                    "        if (n > 0) { off += static_cast<std::size_t>(n); continue; }",
                    "        if (n < 0 && errno == EINTR) continue;",
                    "        ::close(fd); ::unlink(tmp.c_str());",
                    "        std::cout << \"Error writing file: \" << path << \"\\n\";",
                    "        std::exit(1);",
                    "    }",
                    "    if (::close(fd) != 0 || (::lstat(p.c_str(), &lst) == 0 && (S_ISLNK(lst.st_mode) || !S_ISREG(lst.st_mode))) || ::rename(tmp.c_str(), p.c_str()) != 0) {",
                    "        ::unlink(tmp.c_str());",
                    "        std::cout << \"Error writing file: \" << path << \"\\n\";",
                    "        std::exit(1);",
                    "    }",
                    "}",
                ]
            )
        helpers.extend(
            [
                "inline void _meme_delete_file(const std::string& path) {",
                "    std::string p = _meme_trim(path);",
                "    if (p.empty() || p.back() == '/' || p.find('\\0') != std::string::npos || _meme_has_symlink_ancestor(p)) {",
                "        std::cout << \"Error deleting file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    struct stat lst{};",
                "    if (::lstat(p.c_str(), &lst) != 0 || !S_ISREG(lst.st_mode)) {",
                "        std::cout << \"Error deleting file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    if (::unlink(p.c_str()) != 0) {",
                "        std::cout << \"Error deleting file: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "}",
                "inline bool _meme_ensure_dir_seg(const std::string& seg) {",
                "    if (::mkdir(seg.c_str(), 0755) == 0) return true;",
                "    struct stat lst{};",
                "    return errno == EEXIST && ::lstat(seg.c_str(), &lst) == 0 && S_ISDIR(lst.st_mode);",
                "}",
                "inline void _meme_create_directory(const std::string& path) {",
                "    std::string p = _meme_trim(path);",
                "    if (p.empty()) return;",
                "    if (p.find('\\0') != std::string::npos || _meme_has_symlink_ancestor(p)) {",
                "        std::cout << \"Error creating directory: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    while (p.size() > 1 && p.back() == '/') {",
                "        p.pop_back();",
                "    }",
                "    for (std::size_t i = 1; i < p.size(); ++i) {",
                "        if (p[i] == '/' && p[i - 1] != '/') {",
                "            if (!_meme_ensure_dir_seg(p.substr(0, i))) {",
                "                std::cout << \"Error creating directory: \" << path << \"\\n\";",
                "                std::exit(1);",
                "            }",
                "        }",
                "    }",
                "    if (!_meme_ensure_dir_seg(p)) {",
                "        std::cout << \"Error creating directory: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "}",
                "inline _MemeCow<std::vector<std::string>> _meme_list_files(const std::string& path) {",
                "    std::string rpath = _meme_resolve_path(path).string();",
                "    std::error_code ec;",
                "    if (rpath.find('\\0') != std::string::npos || !std::filesystem::is_directory(rpath, ec)) {",
                "        std::cout << \"Error listing directory: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    std::vector<std::string> res;",
                "    for (const auto& entry : std::filesystem::directory_iterator(rpath, ec)) {",
                "        if (ec) break;",
                "        res.push_back(entry.path().filename().string());",
                "    }",
                "    if (ec) {",
                "        std::cout << \"Error listing directory: \" << path << \"\\n\";",
                "        std::exit(1);",
                "    }",
                "    std::sort(res.begin(), res.end());",
                "    return _MemeCow<std::vector<std::string>>(std::move(res));",
                "}",
                "",
            ]
        )

    if gen.uses_json_io:
        helpers.extend(
            [
                "struct _MemeJsonTok {",
                "    enum Kind { Str, Bool, Num } kind;",
                "    std::string s;",
                "    bool b = false;",
                "};",
                "[[noreturn]] inline void _meme_json_fail(const std::string& msg) {",
                "    std::cerr << \"Error reading JSON file: \" << msg << \"\\n\";",
                "    std::exit(1);",
                "}",
                "inline void _meme_append_utf8(std::string& out, unsigned int cp) {",
                "    if (cp <= 0x7F) {",
                "        out.push_back(static_cast<char>(cp));",
                "    } else if (cp <= 0x7FF) {",
                "        out.push_back(static_cast<char>(0xC0 | (cp >> 6)));",
                "        out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));",
                "    } else if (cp <= 0xFFFF) {",
                "        out.push_back(static_cast<char>(0xE0 | (cp >> 12)));",
                "        out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));",
                "        out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));",
                "    } else if (cp <= 0x10FFFF) {",
                "        out.push_back(static_cast<char>(0xF0 | (cp >> 18)));",
                "        out.push_back(static_cast<char>(0x80 | ((cp >> 12) & 0x3F)));",
                "        out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));",
                "        out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));",
                "    }",
                "}",
                "inline std::vector<_MemeJsonTok> _meme_parse_json_tokens(const std::string& path) {",
                "    std::string raw;",
                "    if (!_meme_try_read_file_raw(_meme_resolve_path(path), raw)) {",
                "        _meme_json_fail(\"cannot open \" + path);",
                "    }",
                "    std::size_t n = raw.size();",
                "    std::size_t i = 0;",
                "    auto is_ws = [&](std::size_t k) { return std::isspace(static_cast<unsigned char>(raw[k])) != 0; };",
                "    while (i < n && is_ws(i)) ++i;",
                "    if (i >= n || raw[i] != '[') _meme_json_fail(\"expected JSON array\");",
                "    ++i;",
                "    while (i < n && is_ws(i)) ++i;",
                "    std::vector<_MemeJsonTok> out;",
                "    if (i < n && raw[i] == ']') {",
                "        ++i;",
                "        while (i < n && is_ws(i)) ++i;",
                "        if (i != n) _meme_json_fail(\"trailing data after JSON array\");",
                "        return out;",
                "    }",
                "    while (true) {",
                "        while (i < n && is_ws(i)) ++i;",
                "        if (i >= n) _meme_json_fail(\"unterminated JSON array\");",
                "        if (raw[i] == '\"') {",
                "            ++i;",
                "            std::string s;",
                "            while (i < n && raw[i] != '\"') {",
                "                if (raw[i] == '\\\\') {",
                "                    ++i;",
                "                    if (i >= n) _meme_json_fail(\"unterminated string escape\");",
                "                    switch (raw[i]) {",
                "                        case '\"': s.push_back('\"'); break;",
                "                        case '\\\\': s.push_back('\\\\'); break;",
                "                        case '/': s.push_back('/'); break;",
                "                        case 'b': s.push_back('\\b'); break;",
                "                        case 'f': s.push_back('\\f'); break;",
                "                        case 'n': s.push_back('\\n'); break;",
                "                        case 'r': s.push_back('\\r'); break;",
                "                        case 't': s.push_back('\\t'); break;",
                "                        case 'u': {",
                "                            if (i + 4 >= n) _meme_json_fail(\"invalid unicode escape\");",
                "                            std::string hex = raw.substr(i + 1, 4);",
                "                            try {",
                "                                std::size_t hidx = 0;",
                "                                unsigned long cp = std::stoul(hex, &hidx, 16);",
                "                                if (hidx != 4) _meme_json_fail(\"invalid unicode escape\");",
                "                                _meme_append_utf8(s, static_cast<unsigned int>(cp));",
                "                            } catch (...) {",
                "                                _meme_json_fail(\"invalid unicode escape\");",
                "                            }",
                "                            i += 4;",
                "                            break;",
                "                        }",
                "                        default: _meme_json_fail(\"invalid escape sequence\");",
                "                    }",
                "                } else {",
                "                    s.push_back(raw[i]);",
                "                }",
                "                ++i;",
                "            }",
                "            if (i >= n || raw[i] != '\"') _meme_json_fail(\"unterminated string literal\");",
                "            ++i;",
                "            out.push_back({_MemeJsonTok::Str, s, false});",
                "        } else {",
                "            std::size_t start = i;",
                "            while (i < n && !is_ws(i) && raw[i] != ',' && raw[i] != ']') {",
                "                if (raw[i] == '[' || raw[i] == '{' || raw[i] == '}' || raw[i] == '\"') {",
                "                    _meme_json_fail(\"unexpected nested or malformed token\");",
                "                }",
                "                ++i;",
                "            }",
                "            if (i == start) _meme_json_fail(\"expected element\");",
                "            std::string tok = raw.substr(start, i - start);",
                "            if (tok == \"true\") {",
                "                out.push_back({_MemeJsonTok::Bool, \"\", true});",
                "            } else if (tok == \"false\") {",
                "                out.push_back({_MemeJsonTok::Bool, \"\", false});",
                "            } else if (tok == \"null\") {",
                "                _meme_json_fail(\"JSON null is not allowed\");",
                "            } else {",
                "                out.push_back({_MemeJsonTok::Num, tok, false});",
                "            }",
                "        }",
                "        while (i < n && is_ws(i)) ++i;",
                "        if (i < n && raw[i] == ',') {",
                "            ++i;",
                "            continue;",
                "        } else if (i < n && raw[i] == ']') {",
                "            ++i;",
                "            break;",
                "        } else {",
                "            _meme_json_fail(\"expected `,` or `]`\");",
                "        }",
                "    }",
                "    while (i < n && is_ws(i)) ++i;",
                "    if (i != n) _meme_json_fail(\"trailing data after JSON array\");",
                "    return out;",
                "}",
                "inline _MemeCow<std::vector<long long>> _meme_read_json_list_int(const std::string& path) {",
                "    std::vector<long long> out;",
                "    for (const auto& t : _meme_parse_json_tokens(path)) {",
                "        if (t.kind != _MemeJsonTok::Num) _meme_json_fail(\"expected Int element\");",
                "        try {",
                "            std::size_t idx = 0;",
                "            long long v = std::stoll(t.s, &idx, 10);",
                "            if (idx != t.s.size()) _meme_json_fail(\"expected Int, got `\" + t.s + \"`\");",
                "            out.push_back(v);",
                "        } catch (...) {",
                "            _meme_json_fail(\"expected Int, got `\" + t.s + \"`\");",
                "        }",
                "    }",
                "    return _MemeCow<std::vector<long long>>(std::move(out));",
                "}",
                "inline _MemeCow<std::vector<double>> _meme_read_json_list_float(const std::string& path) {",
                "    std::vector<double> out;",
                "    for (const auto& t : _meme_parse_json_tokens(path)) {",
                "        if (t.kind != _MemeJsonTok::Num) _meme_json_fail(\"expected Float element\");",
                "        try {",
                "            std::size_t idx = 0;",
                "            double v = std::stod(t.s, &idx);",
                "            if (idx != t.s.size() || !std::isfinite(v)) _meme_json_fail(\"expected Float, got `\" + t.s + \"`\");",
                "            out.push_back(v);",
                "        } catch (...) {",
                "            _meme_json_fail(\"expected Float, got `\" + t.s + \"`\");",
                "        }",
                "    }",
                "    return _MemeCow<std::vector<double>>(std::move(out));",
                "}",
                "inline _MemeCow<std::vector<std::string>> _meme_read_json_list_string(const std::string& path) {",
                "    std::vector<std::string> out;",
                "    for (const auto& t : _meme_parse_json_tokens(path)) {",
                "        if (t.kind != _MemeJsonTok::Str) _meme_json_fail(\"expected String element\");",
                "        out.push_back(t.s);",
                "    }",
                "    return _MemeCow<std::vector<std::string>>(std::move(out));",
                "}",
                "inline _MemeCow<std::vector<bool>> _meme_read_json_list_bool(const std::string& path) {",
                "    std::vector<bool> out;",
                "    for (const auto& t : _meme_parse_json_tokens(path)) {",
                "        if (t.kind != _MemeJsonTok::Bool) _meme_json_fail(\"expected Bool element\");",
                "        out.push_back(t.b);",
                "    }",
                "    return _MemeCow<std::vector<bool>>(std::move(out));",
                "}",
                "",
            ]
        )

    if gen.uses_json_list_opt:
        helpers.extend(
            [
                "inline std::optional<_MemeCow<std::vector<long long>>> _meme_read_json_list_int_opt(const std::string& path) {",
                "    auto jv = _meme_read_json_file(path);",
                "    if (!jv || jv->kind != _MemeJK::Arr) return std::nullopt;",
                "    std::vector<long long> out;",
                "    for (const auto& item : jv->arr) {",
                "        if (item.kind != _MemeJK::Num || !item.is_int) return std::nullopt;",
                "        out.push_back(item.i_val);",
                "    }",
                "    return std::make_optional(_MemeCow<std::vector<long long>>(std::move(out)));",
                "}",
                "inline std::optional<_MemeCow<std::vector<double>>> _meme_read_json_list_float_opt(const std::string& path) {",
                "    auto jv = _meme_read_json_file(path);",
                "    if (!jv || jv->kind != _MemeJK::Arr) return std::nullopt;",
                "    std::vector<double> out;",
                "    for (const auto& item : jv->arr) {",
                "        if (item.kind != _MemeJK::Num) return std::nullopt;",
                "        out.push_back(item.num);",
                "    }",
                "    return std::make_optional(_MemeCow<std::vector<double>>(std::move(out)));",
                "}",
                "inline std::optional<_MemeCow<std::vector<std::string>>> _meme_read_json_list_string_opt(const std::string& path) {",
                "    auto jv = _meme_read_json_file(path);",
                "    if (!jv || jv->kind != _MemeJK::Arr) return std::nullopt;",
                "    std::vector<std::string> out;",
                "    for (const auto& item : jv->arr) {",
                "        if (item.kind != _MemeJK::Str) return std::nullopt;",
                "        out.push_back(item.s);",
                "    }",
                "    return std::make_optional(_MemeCow<std::vector<std::string>>(std::move(out)));",
                "}",
                "inline std::optional<_MemeCow<std::vector<bool>>> _meme_read_json_list_bool_opt(const std::string& path) {",
                "    auto jv = _meme_read_json_file(path);",
                "    if (!jv || jv->kind != _MemeJK::Arr) return std::nullopt;",
                "    std::vector<bool> out;",
                "    for (const auto& item : jv->arr) {",
                "        if (item.kind != _MemeJK::Bool) return std::nullopt;",
                "        out.push_back(item.b);",
                "    }",
                "    return std::make_optional(_MemeCow<std::vector<bool>>(std::move(out)));",
                "}",
                "",
            ]
        )

    reader_record_blocks: list[str] = []
    if gen.uses_json_records:
        all_read = _get_transitive_json_records(gen.json_records_read | gen.json_record_lists_read, gen.records)
        for r_name in sorted(all_read):
            ident = _cpp_ident(r_name)
            reader_record_blocks.append(f"inline std::optional<{ident}> _meme_parse_record_{ident}(const _MemeJV& _jv);")
        for r_name in sorted(all_read):
            r_fields = gen.records.get(r_name, {})
            reader_record_blocks.extend(_emit_cpp_json_record_reader(r_name, r_fields))

    writer_record_blocks: list[str] = []
    if gen.uses_json_write:
        gen.uses_format_float = True
        helpers.extend([
            "inline std::string _meme_format_json_float(double v) {",
            "    std::string s = _meme_format_float(v, 6);",
            "    if (s.find('.') != std::string::npos) {",
            "        while (!s.empty() && s.back() == '0') {",
            "            s.pop_back();",
            "        }",
            "        if (!s.empty() && s.back() == '.') {",
            "            s.push_back('0');",
            "        }",
            "    }",
            "    return s;",
            "}",
            "",
            "inline std::string _meme_escape_json_str(const std::string& s) {",
            "    std::string out = \"\\\"\";",
            "    for (unsigned char c : s) {",
            "        if (c == '\"') out += \"\\\\\\\"\";",
            "        else if (c == '\\\\') out += \"\\\\\\\\\";",
            "        else if (c == '\\n') out += \"\\\\n\";",
            "        else if (c == '\\r') out += \"\\\\r\";",
            "        else if (c == '\\t') out += \"\\\\t\";",
            "        else if (c < 0x20) {",
            "            char buf[8];",
            "            snprintf(buf, sizeof(buf), \"\\\\u%04x\", c);",
            "            out += buf;",
            "        } else {",
            "            out += static_cast<char>(c);",
            "        }",
            "    }",
            "    out += \"\\\"\";",
            "    return out;",
            "}",
            "",
        ])
        all_write = _get_transitive_json_records(gen.json_records_write, gen.records)
        for r_name in sorted(all_write):
            ident = _cpp_ident(r_name)
            writer_record_blocks.append(f"inline std::string _meme_serialize_json_record_{ident}(const {ident}& rec);")
        for r_name in sorted(all_write):
            r_fields = gen.records.get(r_name, {})
            writer_record_blocks.extend(_emit_cpp_json_record_writer(r_name, r_fields))

    process_helpers: list[str] = []
    if gen.uses_run_command or gen.uses_run_interactive:
        process_helpers.extend([
            "inline bool _meme_prepare_c_argv(",
            "    const _MemeCow<std::vector<std::string>>& argv,",
            "    std::vector<std::string>& storage,",
            "    std::vector<char*>& c_argv",
            ") {",
            "    const auto& vec = argv.read();",
            "    if (vec.empty() || vec[0].empty()) return false;",
            "    for (const auto& s : vec) {",
            "        if (s.find('\\0') != std::string::npos) return false;",
            "    }",
            "    storage = vec;",
            "    c_argv.clear();",
            "    c_argv.reserve(storage.size() + 1);",
            "    for (auto& s : storage) {",
            "        c_argv.push_back(s.data());",
            "    }",
            "    c_argv.push_back(nullptr);",
            "    return true;",
            "}",
            "",
            "inline bool _meme_set_cloexec(int fd) {",
            "    int fl = ::fcntl(fd, F_GETFD, 0);",
            "    if (fl < 0) return false;",
            "    return ::fcntl(fd, F_SETFD, fl | FD_CLOEXEC) == 0;",
            "}",
            "",
            "inline bool _meme_pipe_cloexec(int p[2]) {",
            "    if (::pipe(p) != 0) return false;",
            "    if (!_meme_set_cloexec(p[0]) || !_meme_set_cloexec(p[1])) {",
            "        ::close(p[0]); ::close(p[1]);",
            "        return false;",
            "    }",
            "    return true;",
            "}",
            "",
            "[[noreturn]] inline void _meme_child_fail_exec(int exec_fd, int err_val) {",
            "    std::size_t woff = 0;",
            "    const char* ep = reinterpret_cast<const char*>(&err_val);",
            "    while (woff < sizeof(err_val)) {",
            "        ssize_t w = ::write(exec_fd, ep + woff, sizeof(err_val) - woff);",
            "        if (w < 0) { if (errno == EINTR) continue; break; }",
            "        if (w == 0) break;",
            "        woff += static_cast<std::size_t>(w);",
            "    }",
            "    ::close(exec_fd);",
            "    ::_exit(127);",
            "}",
            "",
            "inline int _meme_dup_above_stdio(int fd, bool cloexec) {",
            "    if (fd > STDERR_FILENO) return fd;",
            "#ifdef F_DUPFD_CLOEXEC",
            "    int nfd = cloexec ? ::fcntl(fd, F_DUPFD_CLOEXEC, 3) : ::fcntl(fd, F_DUPFD, 3);",
            "#else",
            "    int nfd = ::fcntl(fd, F_DUPFD, 3);",
            "    if (nfd >= 0 && cloexec && ::fcntl(nfd, F_SETFD, FD_CLOEXEC) != 0) { ::close(nfd); return -1; }",
            "#endif",
            "    if (nfd < 0) return -1;",
            "    ::close(fd);",
            "    return nfd;",
            "}",
            "",
            "inline bool _meme_spawn_exec(",
            "    const _MemeCow<std::vector<std::string>>& argv,",
            "    bool capture_stdio,",
            "    int* out_pipe,",
            "    int* err_pipe,",
            "    int* exec_pipe,",
            "    const struct sigaction* old_int,",
            "    const struct sigaction* old_quit,",
            "    pid_t& out_pid",
            ") {",
            "    std::vector<std::string> storage;",
            "    std::vector<char*> c_argv;",
            "    if (!_meme_prepare_c_argv(argv, storage, c_argv)) return false;",
            "    if (capture_stdio) {",
            "        if (!_meme_pipe_cloexec(out_pipe)) return false;",
            "        if (!_meme_pipe_cloexec(err_pipe)) {",
            "            ::close(out_pipe[0]); ::close(out_pipe[1]);",
            "            return false;",
            "        }",
            "    }",
            "    if (!_meme_pipe_cloexec(exec_pipe)) {",
            "        if (capture_stdio) {",
            "            ::close(out_pipe[0]); ::close(out_pipe[1]);",
            "            ::close(err_pipe[0]); ::close(err_pipe[1]);",
            "        }",
            "        return false;",
            "    }",
            "    std::cout.flush();",
            "    std::cerr.flush();",
            "    std::fflush(nullptr);",
            "    pid_t pid = ::fork();",
            "    if (pid < 0) {",
            "        if (capture_stdio) {",
            "            ::close(out_pipe[0]); ::close(out_pipe[1]);",
            "            ::close(err_pipe[0]); ::close(err_pipe[1]);",
            "        }",
            "        ::close(exec_pipe[0]); ::close(exec_pipe[1]);",
            "        return false;",
            "    }",
            "    if (pid == 0) {",
            "        ::close(exec_pipe[0]);",
            "        if (old_int) ::sigaction(SIGINT, old_int, nullptr);",
            "        if (old_quit) ::sigaction(SIGQUIT, old_quit, nullptr);",
            "        if (capture_stdio) {",
            "            ::close(out_pipe[0]);",
            "            ::close(err_pipe[0]);",
            "            exec_pipe[1] = _meme_dup_above_stdio(exec_pipe[1], true);",
            "            if (exec_pipe[1] < 0) ::_exit(127);",
            "            out_pipe[1] = _meme_dup_above_stdio(out_pipe[1], false);",
            "            if (out_pipe[1] < 0) _meme_child_fail_exec(exec_pipe[1], errno);",
            "            err_pipe[1] = _meme_dup_above_stdio(err_pipe[1], false);",
            "            if (err_pipe[1] < 0) _meme_child_fail_exec(exec_pipe[1], errno);",
            "            int devnull = ::open(\"/dev/null\", O_RDONLY);",
            "            if (devnull >= 0) {",
            "                if (devnull != STDIN_FILENO) {",
            "                    while (::dup2(devnull, STDIN_FILENO) < 0) {",
            "                        if (errno == EINTR) continue;",
            "                        _meme_child_fail_exec(exec_pipe[1], errno);",
            "                    }",
            "                    ::close(devnull);",
            "                }",
            "            } else {",
            "                ::close(STDIN_FILENO);",
            "            }",
            "            while (::dup2(out_pipe[1], STDOUT_FILENO) < 0) {",
            "                if (errno == EINTR) continue;",
            "                _meme_child_fail_exec(exec_pipe[1], errno);",
            "            }",
            "            while (::dup2(err_pipe[1], STDERR_FILENO) < 0) {",
            "                if (errno == EINTR) continue;",
            "                _meme_child_fail_exec(exec_pipe[1], errno);",
            "            }",
            "            if (out_pipe[1] > STDERR_FILENO) ::close(out_pipe[1]);",
            "            if (err_pipe[1] > STDERR_FILENO && err_pipe[1] != out_pipe[1]) ::close(err_pipe[1]);",
            "        }",
            "        ::execvp(c_argv[0], c_argv.data());",
            "        _meme_child_fail_exec(exec_pipe[1], errno);",
            "    }",
            "    if (capture_stdio) {",
            "        ::close(out_pipe[1]);",
            "        ::close(err_pipe[1]);",
            "    }",
            "    ::close(exec_pipe[1]);",
            "    out_pid = pid;",
            "    return true;",
            "}",
            "",
            "inline bool _meme_finish_exec(pid_t pid, int exec_read_fd, long long& out_exit_code) {",
            "    int child_exec_errno = 0;",
            "    std::size_t exec_bytes = 0;",
            "    char* ep_dst = reinterpret_cast<char*>(&child_exec_errno);",
            "    while (exec_bytes < sizeof(child_exec_errno)) {",
            "        ssize_t er = ::read(exec_read_fd, ep_dst + exec_bytes, sizeof(child_exec_errno) - exec_bytes);",
            "        if (er < 0) { if (errno == EINTR) continue; break; }",
            "        if (er == 0) break;",
            "        exec_bytes += static_cast<std::size_t>(er);",
            "    }",
            "    ::close(exec_read_fd);",
            "    int status = 0;",
            "    pid_t wp;",
            "    do { wp = ::waitpid(pid, &status, 0); } while (wp < 0 && errno == EINTR);",
            "    if (exec_bytes > 0 || wp < 0) return false;",
            "    long long exit_code = 1;",
            "    if (WIFEXITED(status)) exit_code = static_cast<long long>(WEXITSTATUS(status));",
            "    else if (WIFSIGNALED(status)) exit_code = 128LL + static_cast<long long>(WTERMSIG(status));",
            "    out_exit_code = exit_code;",
            "    return true;",
            "}",
            "",
        ])

    if gen.uses_run_command:
        pr_ec = _cpp_ident("exit_code")
        pr_out = _cpp_ident("stdout")
        pr_err = _cpp_ident("stderr")
        process_helpers.extend([
            "inline std::optional<ProcessResult> _meme_run_command(const _MemeCow<std::vector<std::string>>& argv) {",
            "    int out_pipe[2], err_pipe[2], exec_pipe[2];",
            "    pid_t pid = 0;",
            "    if (!_meme_spawn_exec(argv, true, out_pipe, err_pipe, exec_pipe, nullptr, nullptr, pid)) {",
            "        return std::nullopt;",
            "    }",
            "    std::string out_str;",
            "    std::string err_str;",
            "    struct pollfd pfds[2] = {};",
            "    pfds[0].fd = out_pipe[0]; pfds[0].events = POLLIN;",
            "    pfds[1].fd = err_pipe[0]; pfds[1].events = POLLIN;",
            "    int open_count = 2;",
            "    try {",
            "        while (open_count > 0) {",
            "            int pr = ::poll(pfds, 2, -1);",
            "            if (pr < 0) {",
            "                if (errno == EINTR) continue;",
            "                break;",
            "            }",
            "            for (int k = 0; k < 2; ++k) {",
            "                if (pfds[k].fd < 0) continue;",
            "                if (pfds[k].revents & (POLLIN | POLLHUP | POLLERR | POLLNVAL)) {",
            "                    char tmp[8192];",
            "                    ssize_t nr;",
            "                    do { nr = ::read(pfds[k].fd, tmp, sizeof(tmp)); } while (nr < 0 && errno == EINTR);",
            "                    if (nr > 0) {",
            "                        if (k == 0) out_str.append(tmp, static_cast<std::size_t>(nr));",
            "                        else err_str.append(tmp, static_cast<std::size_t>(nr));",
            "                    } else {",
            "                        ::close(pfds[k].fd);",
            "                        pfds[k].fd = -1;",
            "                        --open_count;",
            "                    }",
            "                }",
            "            }",
            "        }",
            "    } catch (const std::bad_alloc&) {",
            "        if (pfds[0].fd >= 0) ::close(pfds[0].fd);",
            "        if (pfds[1].fd >= 0) ::close(pfds[1].fd);",
            "        ::close(exec_pipe[0]);",
            "        ::kill(pid, SIGKILL);",
            "        int st_oom = 0;",
            "        while (::waitpid(pid, &st_oom, 0) < 0 && errno == EINTR) {}",
            "        std::cout << \"Error: out of memory\\n\";",
            "        std::exit(1);",
            "    }",
            "    if (pfds[0].fd >= 0) ::close(pfds[0].fd);",
            "    if (pfds[1].fd >= 0) ::close(pfds[1].fd);",
            "    long long exit_code = 1;",
            "    if (!_meme_finish_exec(pid, exec_pipe[0], exit_code)) {",
            "        return std::nullopt;",
            "    }",
            "    ProcessResult pr{};",
            f"    pr.{pr_ec} = exit_code;",
            f"    pr.{pr_out} = std::move(out_str);",
            f"    pr.{pr_err} = std::move(err_str);",
            "    return std::make_optional(std::move(pr));",
            "}",
            "",
        ])

    if gen.uses_run_interactive:
        process_helpers.extend([
            "inline std::optional<long long> _meme_run_interactive(const _MemeCow<std::vector<std::string>>& argv) {",
            "    int exec_pipe[2];",
            "    pid_t pid = 0;",
            "    struct sigaction sa_ign{};",
            "    sa_ign.sa_handler = SIG_IGN;",
            "    ::sigemptyset(&sa_ign.sa_mask);",
            "    struct sigaction old_int{}, old_quit{};",
            "    bool has_int = (::sigaction(SIGINT, &sa_ign, &old_int) == 0);",
            "    bool has_quit = (::sigaction(SIGQUIT, &sa_ign, &old_quit) == 0);",
            "    if (!_meme_spawn_exec(argv, false, nullptr, nullptr, exec_pipe, has_int ? &old_int : nullptr, has_quit ? &old_quit : nullptr, pid)) {",
            "        if (has_int) ::sigaction(SIGINT, &old_int, nullptr);",
            "        if (has_quit) ::sigaction(SIGQUIT, &old_quit, nullptr);",
            "        return std::nullopt;",
            "    }",
            "    long long exit_code = 1;",
            "    bool ok = _meme_finish_exec(pid, exec_pipe[0], exit_code);",
            "    if (has_int) ::sigaction(SIGINT, &old_int, nullptr);",
            "    if (has_quit) ::sigaction(SIGQUIT, &old_quit, nullptr);",
            "    if (!ok) {",
            "        return std::nullopt;",
            "    }",
            "    return std::make_optional(exit_code);",
            "}",
            "",
        ])

    if gen.uses_current_dir:
        process_helpers.extend([
            "inline std::string _meme_current_dir() {",
            "    std::error_code ec;",
            "    auto p = std::filesystem::current_path(ec);",
            "    if (ec) {",
            "        std::cout << \"Error getting current directory\\n\";",
            "        std::exit(1);",
            "    }",
            "    return p.string();",
            "}",
            "",
        ])

    if gen.uses_change_dir:
        process_helpers.extend([
            "inline bool _meme_try_change_dir(const std::string& path) {",
            "    std::string p = _meme_trim(path);",
            "    if (p.empty() || p.find('\\0') != std::string::npos) return false;",
            "    return ::chdir(p.c_str()) == 0;",
            "}",
            "",
            "inline void _meme_change_dir(const std::string& path) {",
            "    if (!_meme_try_change_dir(path)) {",
            "        std::cout << \"Error changing directory: \" << path << \"\\n\";",
            "        std::exit(1);",
            "    }",
            "}",
            "",
        ])

    if gen.uses_set_env_var:
        process_helpers.extend([
            "inline void _meme_set_env_var(const std::string& name, const std::string& val) {",
            "    if (name.empty() || name.find('=') != std::string::npos ||",
            "        name.find('\\0') != std::string::npos || val.find('\\0') != std::string::npos) {",
            "        std::cout << \"Error setting environment variable: \" << name << \"\\n\";",
            "        std::exit(1);",
            "    }",
            "    if (::setenv(name.c_str(), val.c_str(), 1) != 0) {",
            "        std::cout << \"Error setting environment variable: \" << name << \"\\n\";",
            "        std::exit(1);",
            "    }",
            "}",
            "",
        ])

    terminal_helpers: list[str] = []
    if gen.uses_raw_mode:
        terminal_helpers.extend([
            "static struct termios _meme_orig_termios;",
            "static bool _meme_raw_mode_active = false;",
            "static bool _meme_raw_atexit_registered = false;",
            "static std::terminate_handler _meme_prev_terminate = nullptr;",
            "",
            "static void _meme_exit_raw_mode() {",
            "    if (!_meme_raw_mode_active) return;",
            "    _meme_raw_mode_active = false;",
            "    if (::isatty(STDIN_FILENO)) {",
            "        (void)::tcsetattr(STDIN_FILENO, TCSAFLUSH, &_meme_orig_termios);",
            "    }",
            "}",
            "",
            "[[noreturn]] static void _meme_raw_terminate_handler() {",
            "    _meme_exit_raw_mode();",
            "    if (_meme_prev_terminate != nullptr) {",
            "        _meme_prev_terminate();",
            "    }",
            "    std::abort();",
            "}",
            "",
            "inline void _meme_enter_raw_mode() {",
            "    if (_meme_raw_mode_active) return;",
            "    if (!::isatty(STDIN_FILENO)) return;",
            "    struct termios orig{};",
            "    if (::tcgetattr(STDIN_FILENO, &orig) != 0) return;",
            "    struct termios raw = orig;",
            "    raw.c_iflag &= static_cast<tcflag_t>(~(BRKINT | ICRNL | INPCK | ISTRIP | IXON));",
            "    raw.c_cflag |= static_cast<tcflag_t>(CS8);",
            "    raw.c_lflag &= static_cast<tcflag_t>(~(ECHO | ICANON | IEXTEN | ISIG));",
            "    raw.c_cc[VMIN] = 1;",
            "    raw.c_cc[VTIME] = 0;",
            "    if (::tcsetattr(STDIN_FILENO, TCSAFLUSH, &raw) != 0) return;",
            "    _meme_orig_termios = orig;",
            "    _meme_raw_mode_active = true;",
            "    if (!_meme_raw_atexit_registered) {",
            "        std::atexit(_meme_exit_raw_mode);",
            "        _meme_prev_terminate = std::set_terminate(_meme_raw_terminate_handler);",
            "        _meme_raw_atexit_registered = true;",
            "    }",
            "}",
            "",
        ])

    if gen.uses_terminal_size:
        ts_rows = _cpp_ident("rows")
        ts_cols = _cpp_ident("cols")
        terminal_helpers.extend([
            "inline std::optional<TerminalSize> _meme_terminal_size() {",
            "    struct winsize ws{};",
            "    bool ok = false;",
            "    if (::isatty(STDOUT_FILENO) && ::ioctl(STDOUT_FILENO, TIOCGWINSZ, &ws) == 0 && ws.ws_row > 0 && ws.ws_col > 0) {",
            "        ok = true;",
            "    } else {",
            "        ws = {};",
            "        if (::isatty(STDIN_FILENO) && ::ioctl(STDIN_FILENO, TIOCGWINSZ, &ws) == 0 && ws.ws_row > 0 && ws.ws_col > 0) {",
            "            ok = true;",
            "        }",
            "    }",
            "    if (!ok) return std::nullopt;",
            "    TerminalSize ts{};",
            f"    ts.{ts_rows} = static_cast<long long>(ws.ws_row);",
            f"    ts.{ts_cols} = static_cast<long long>(ws.ws_col);",
            "    return ts;",
            "}",
            "",
        ])

    if gen.uses_file_stat:
        fs_size = _cpp_ident("size")
        fs_mtime = _cpp_ident("mtime")
        fs_ctime = _cpp_ident("ctime")
        fs_is_file = _cpp_ident("is_file")
        fs_is_dir = _cpp_ident("is_dir")
        fs_is_symlink = _cpp_ident("is_symlink")
        terminal_helpers.extend([
            "inline std::optional<FileStat> _meme_file_stat(const std::string& path) {",
            "    size_t a = 0;",
            "    while (a < path.size() && (path[a] == ' ' || path[a] == '\\t' || path[a] == '\\r' || path[a] == '\\n')) a++;",
            "    size_t b = path.size();",
            "    while (b > a && (path[b - 1] == ' ' || path[b - 1] == '\\t' || path[b - 1] == '\\r' || path[b - 1] == '\\n')) b--;",
            "    std::string p = path.substr(a, b - a);",
            "    if (p.empty() || p.find('\\0') != std::string::npos) return std::nullopt;",
            "    struct stat st{};",
            "    if (::lstat(p.c_str(), &st) != 0) return std::nullopt;",
            "    FileStat fs{};",
            f"    fs.{fs_size} = static_cast<long long>(st.st_size);",
            f"    fs.{fs_mtime} = static_cast<long long>(st.st_mtime);",
            f"    fs.{fs_ctime} = static_cast<long long>(st.st_ctime);",
            f"    fs.{fs_is_file} = S_ISREG(st.st_mode);",
            f"    fs.{fs_is_dir} = S_ISDIR(st.st_mode);",
            f"    fs.{fs_is_symlink} = S_ISLNK(st.st_mode);",
            "    return fs;",
            "}",
            "",
        ])

    if gen.uses_realpath or gen.uses_path_within:
        terminal_helpers.extend([
            "inline std::optional<std::string> _meme_realpath(const std::string& path) {",
            "    size_t a = 0;",
            "    while (a < path.size() && (path[a] == ' ' || path[a] == '\\t' || path[a] == '\\r' || path[a] == '\\n')) a++;",
            "    size_t b = path.size();",
            "    while (b > a && (path[b - 1] == ' ' || path[b - 1] == '\\t' || path[b - 1] == '\\r' || path[b - 1] == '\\n')) b--;",
            "    std::string p = path.substr(a, b - a);",
            "    if (p.empty() || p.find('\\0') != std::string::npos) return std::nullopt;",
            "    char* rp = ::realpath(p.c_str(), nullptr);",
            "    if (!rp) return std::nullopt;",
            "    std::string out(rp);",
            "    std::free(rp);",
            "    return out;",
            "}",
            "",
        ])

    if gen.uses_path_within:
        terminal_helpers.extend([
            "inline bool _meme_path_within(const std::string& path, const std::string& root) {",
            "    auto rp = _meme_realpath(path);",
            "    auto rr = _meme_realpath(root);",
            "    if (!rp.has_value() || !rr.has_value()) return false;",
            "    if (*rp == *rr) return true;",
            '    if (*rr == "/") return !rp->empty() && (*rp)[0] == \'/\';',
            "    return rp->size() > rr->size() && rp->compare(0, rr->size(), *rr) == 0 && (*rp)[rr->size()] == '/';",
            "}",
            "",
        ])

    if gen.uses_monotonic_ms:
        terminal_helpers.extend([
            "inline long long _meme_monotonic_ms() {",
            "    return static_cast<long long>(std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now().time_since_epoch()).count());",
            "}",
            "",
        ])

    if gen.uses_read_key:
        terminal_helpers.extend([
            "inline int64_t _meme_now_ns() {",
            "    struct timespec ts{};",
            "    if (::clock_gettime(CLOCK_MONOTONIC, &ts) != 0) return 0;",
            "    return static_cast<int64_t>(ts.tv_sec) * 1000000000LL + static_cast<int64_t>(ts.tv_nsec);",
            "}",
            "",
            "inline int _meme_read_byte(bool has_timeout, int64_t timeout_ms, unsigned char* out) {",
            "    int64_t deadline_ns = 0;",
            "    if (has_timeout) {",
            "        if (timeout_ms < 0) timeout_ms = 0;",
            "        int64_t now_ns = _meme_now_ns();",
            "        if (timeout_ms > INT64_MAX / 1000000LL || (now_ns > 0 && timeout_ms > (INT64_MAX - now_ns) / 1000000LL)) {",
            "            deadline_ns = INT64_MAX;",
            "        } else {",
            "            deadline_ns = now_ns + timeout_ms * 1000000LL;",
            "        }",
            "    }",
            "    for (;;) {",
            "        int wait_ms = -1;",
            "        if (has_timeout) {",
            "            int64_t rem_ns = deadline_ns - _meme_now_ns();",
            "            if (rem_ns <= 0) {",
            "                wait_ms = 0;",
            "            } else {",
            "                int64_t rem_ms = rem_ns / 1000000LL + ((rem_ns % 1000000LL) != 0 ? 1LL : 0LL);",
            "                wait_ms = rem_ms > static_cast<int64_t>(INT_MAX) ? INT_MAX : static_cast<int>(rem_ms);",
            "            }",
            "        }",
            "        struct pollfd pfd{};",
            "        pfd.fd = STDIN_FILENO;",
            "        pfd.events = POLLIN;",
            "        pfd.revents = 0;",
            "        int pr = ::poll(&pfd, 1, wait_ms);",
            "        if (pr < 0) {",
            "            if (errno == EINTR) {",
            "                if (has_timeout && _meme_now_ns() >= deadline_ns) return 0;",
            "                continue;",
            "            }",
            "            return -1;",
            "        }",
            "        if (pr == 0) {",
            "            if (has_timeout && _meme_now_ns() < deadline_ns) continue;",
            "            return 0;",
            "        }",
            "        if ((pfd.revents & (POLLERR | POLLNVAL)) || ((pfd.revents & POLLHUP) && !(pfd.revents & POLLIN))) {",
            "            return -1;",
            "        }",
            "        unsigned char b = 0;",
            "        ssize_t n = ::read(STDIN_FILENO, &b, 1);",
            "        if (n == 1) {",
            "            *out = b;",
            "            return 1;",
            "        }",
            "        if (n == 0) return -1;",
            "        if (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK) {",
            "            if (has_timeout && _meme_now_ns() >= deadline_ns) return 0;",
            "            continue;",
            "        }",
            "        return -1;",
            "    }",
            "}",
            "",
            "inline bool _meme_csi_eq(const unsigned char* seq, std::size_t len, const char* pat) {",
            "    std::size_t plen = std::strlen(pat);",
            "    return len == plen && std::memcmp(seq, pat, plen) == 0;",
            "}",
            "",
            "inline std::optional<std::string> _meme_read_key(bool has_timeout, long long timeout_ms) {",
            "    unsigned char b0 = 0;",
            "    if (_meme_read_byte(has_timeout, static_cast<int64_t>(timeout_ms), &b0) <= 0) {",
            "        return std::nullopt;",
            "    }",
            "    if (b0 == 0x0D || b0 == 0x0A) return std::string(\"enter\");",
            "    if (b0 == 0x09) return std::string(\"tab\");",
            "    if (b0 == 0x7F || b0 == 0x08) return std::string(\"backspace\");",
            "    if (b0 == 0x00) return std::string(\"ctrl+space\");",
            "    if (b0 >= 0x01 && b0 <= 0x1A) {",
            "        std::string s(\"ctrl+\");",
            "        s.push_back(static_cast<char>(b0 + 0x60));",
            "        return s;",
            "    }",
            "    if (b0 == 0x1B) {",
            "        unsigned char b1 = 0;",
            f"        if (_meme_read_byte(true, {READ_KEY_ESC_TIMEOUT_MS}LL, &b1) <= 0) {{",
            "            return std::string(\"escape\");",
            "        }",
            "        if (b1 == 0x5B) {",
            f"            unsigned char seq[{READ_KEY_CSI_MAX_LEN}];",
            "            std::size_t slen = 0;",
            "            seq[slen++] = 0x5B;",
            f"            while (slen < {READ_KEY_CSI_MAX_LEN}) {{",
            "                unsigned char nb = 0;",
            f"                if (_meme_read_byte(true, {READ_KEY_ESC_TIMEOUT_MS}LL, &nb) <= 0) break;",
            "                seq[slen++] = nb;",
            "                if (nb >= 0x40 && nb <= 0x7E) break;",
            "            }",
            "            if (slen == 1) return std::string(\"alt+[\");",
            *[f'            if (_meme_csi_eq(seq, slen, "{seq}")) return std::string("{name}");' for seq, name in CSI_KEY_TABLE],
            "            return std::string(\"unknown\");",
            "        }",
            "        if (b1 == 0x4F) {",
            "            unsigned char b2 = 0;",
            f"            if (_meme_read_byte(true, {READ_KEY_ESC_TIMEOUT_MS}LL, &b2) <= 0) {{",
            "                return std::string(\"alt+O\");",
            "            }",
            *[f"            if (b2 == '{ch}') return std::string(\"{name}\");" for ch, name in SS3_KEY_TABLE],
            "            return std::string(\"unknown\");",
            "        }",
            "        if (b1 >= 0x20 && b1 <= 0x7E) {",
            "            std::string s(\"alt+\");",
            "            s.push_back(static_cast<char>(b1));",
            "            return s;",
            "        }",
            "        return std::string(\"unknown\");",
            "    }",
            "    if (b0 >= 0x20 && b0 <= 0x7E) {",
            "        return std::string(1, static_cast<char>(b0));",
            "    }",
            "    if (b0 >= 0xC2 && b0 <= 0xF4) {",
            "        std::size_t need = (b0 <= 0xDF) ? 2 : ((b0 <= 0xEF) ? 3 : 4);",
            "        unsigned char ubuf[4];",
            "        ubuf[0] = b0;",
            "        for (std::size_t i = 1; i < need; ++i) {",
            "            unsigned char nb = 0;",
            "            if (_meme_read_byte(true, 25LL, &nb) <= 0 || (nb & 0xC0) != 0x80) {",
            "                return std::string(\"unknown\");",
            "            }",
            "            ubuf[i] = nb;",
            "        }",
            "        uint32_t cp = 0;",
            "        if (need == 2) {",
            "            cp = (static_cast<uint32_t>(ubuf[0] & 0x1F) << 6) | static_cast<uint32_t>(ubuf[1] & 0x3F);",
            "            if (cp < 0x80 || cp > 0x7FF) return std::string(\"unknown\");",
            "        } else if (need == 3) {",
            "            cp = (static_cast<uint32_t>(ubuf[0] & 0x0F) << 12) | (static_cast<uint32_t>(ubuf[1] & 0x3F) << 6) | static_cast<uint32_t>(ubuf[2] & 0x3F);",
            "            if (cp < 0x800 || cp > 0xFFFF || (cp >= 0xD800 && cp <= 0xDFFF)) return std::string(\"unknown\");",
            "        } else {",
            "            cp = (static_cast<uint32_t>(ubuf[0] & 0x07) << 18) | (static_cast<uint32_t>(ubuf[1] & 0x3F) << 12) | (static_cast<uint32_t>(ubuf[2] & 0x3F) << 6) | static_cast<uint32_t>(ubuf[3] & 0x3F);",
            "            if (cp < 0x10000 || cp > 0x10FFFF) return std::string(\"unknown\");",
            "        }",
            "        return std::string(reinterpret_cast<const char*>(ubuf), need);",
            "    }",
            "    return std::string(\"unknown\");",
            "}",
            "",
        ])

    if gen.uses_sleep_ms:
        terminal_helpers.extend([
            "inline void _meme_sleep_ms(long long ms) {",
            "    if (ms <= 0) return;",
            "    struct timespec req{};",
            "    struct timespec rem{};",
            "    req.tv_sec = static_cast<time_t>(ms / 1000LL);",
            "    req.tv_nsec = static_cast<long>((ms % 1000LL) * 1000000LL);",
            "    while (::nanosleep(&req, &rem) < 0 && errno == EINTR) {",
            "        req = rem;",
            "    }",
            "}",
            "",
        ])

    if gen.uses_math_helpers:
        terminal_helpers.extend([
            "inline long long _meme_check_i64(double r, const char* name) {",
            "    if (!std::isfinite(r) || r < -9223372036854775808.0 || r >= 9223372036854775808.0) {",
            "        std::printf(\"Error: %s requires finite value in Int range\\n\", name);",
            "        std::exit(1);",
            "    }",
            "    return static_cast<long long>(r);",
            "}",
            "inline long long _meme_int_of(double x) { return _meme_check_i64(x, \"int of\"); }",
            "inline long long _meme_floor(double x) { return _meme_check_i64(std::floor(x), \"floor\"); }",
            "inline long long _meme_ceil(double x) { return _meme_check_i64(std::ceil(x), \"ceil\"); }",
            "inline long long _meme_round(double x) { return _meme_check_i64(std::round(x), \"round\"); }",
            "inline long long _meme_abs_int(long long x) {",
            "    if (x == INT64_MIN) { std::printf(\"Error: integer overflow in abs\\n\"); std::exit(1); }",
            "    return x < 0 ? -x : x;",
            "}",
            "inline long long _meme_min_int(long long a, long long b) { return a < b ? a : b; }",
            "inline long long _meme_max_int(long long a, long long b) { return a > b ? a : b; }",
            "inline double _meme_min_float(double a, double b) {",
            "    if (std::isnan(a)) return a;",
            "    if (std::isnan(b)) return b;",
            "    if (a == 0.0 && b == 0.0) return std::signbit(a) ? a : b;",
            "    return a < b ? a : b;",
            "}",
            "inline double _meme_max_float(double a, double b) {",
            "    if (std::isnan(a)) return a;",
            "    if (std::isnan(b)) return b;",
            "    if (a == 0.0 && b == 0.0) return std::signbit(a) ? b : a;",
            "    return a > b ? a : b;",
            "}",
            "inline long long _meme_clamp_int(long long x, long long lo, long long hi) {",
            "    if (lo > hi) { std::printf(\"Error: clamp requires low <= high\\n\"); std::exit(1); }",
            "    if (x < lo) return lo;",
            "    if (x > hi) return hi;",
            "    return x;",
            "}",
            "inline double _meme_clamp_float(double x, double lo, double hi) {",
            "    if (std::isnan(lo) || std::isnan(hi) || lo > hi) { std::printf(\"Error: clamp requires low <= high\\n\"); std::exit(1); }",
            "    if (x < lo) return lo;",
            "    if (x > hi) return hi;",
            "    return x;",
            "}",
            "inline double _meme_sqrt(double x) {",
            "    if (std::isnan(x) || x < 0.0) { std::printf(\"Error: sqrt requires non-negative value\\n\"); std::exit(1); }",
            "    return std::sqrt(x);",
            "}",
            "inline double _meme_log(double x) {",
            "    if (std::isnan(x) || x <= 0.0) { std::printf(\"Error: log requires positive value\\n\"); std::exit(1); }",
            "    return std::log(x);",
            "}",
            "inline double _meme_pow(double a, double b) {",
            "    if (std::isnan(a) || std::isnan(b) || (a == 0.0 && b < 0.0) || (a < 0.0 && (std::isinf(b) || std::floor(b) != b))) {",
            "        std::printf(\"Error: pow domain or range error\\n\"); std::exit(1);",
            "    }",
            "    double r = std::pow(a, b);",
            "    if (!std::isfinite(r)) { std::printf(\"Error: pow domain or range error\\n\"); std::exit(1); }",
            "    return r;",
            "}",
            "inline double _meme_exp(double x) {",
            "    if (std::isnan(x)) { std::printf(\"Error: exp overflow or domain error\\n\"); std::exit(1); }",
            "    double r = std::exp(x);",
            "    if (!std::isfinite(r)) { std::printf(\"Error: exp overflow or domain error\\n\"); std::exit(1); }",
            "    return r;",
            "}",
            "inline double _meme_hypot(double a, double b) {",
            "    double r = std::hypot(a, b);",
            "    if (!std::isfinite(r)) { std::printf(\"Error: hypot overflow\\n\"); std::exit(1); }",
            "    return r;",
            "}",
            "",
        ])

    main_header = (
        ["int main(int meme_argc, char** meme_argv) {", "    _meme_argv().assign(meme_argv, meme_argv + meme_argc);"]
        if gen.uses_argv or test_blocks
        else ["int main() {"]
    )
    out = (
        headers
        + helpers
        + record_fwd_decls
        + record_blocks
        + reader_record_blocks
        + writer_record_blocks
        + process_helpers
        + terminal_helpers
        + fn_fwd_decls
        + fn_blocks
        + main_header
        + main_lines
        + ["    return 0;", "}", ""]
    )
    return "\n".join(out)
