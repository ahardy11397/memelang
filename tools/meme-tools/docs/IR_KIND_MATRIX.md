# IR Kind Matrix (`meme-tools` native lock writer)

Generated from `src/memelang/ir/schema.py` and mapped to `projects/meme-tools/`
parse-tree `Node` kinds (`stmt.meme` / `expr.meme`). Every JSON field order
matches Pydantic `model_dump_json(indent=2)` declaration order.

Summary: **50 statement kinds**, **103 expression kinds**, **8 helper nodes**.

## Statement Kinds (`op`)

| `op` | Pydantic Class | Field Order | `meme-tools` Node | Status |
| :--- | :--- | :--- | :--- | :--- |
| `ambiguity` | `AmbiguityDiagnostic` | `op, statement_id, source_line, source_text, reason, candidates` | (LLM/ambiguity only) | refuse-list |
| `append_file` | `AppendFileStmt` | `op, filepath, content, source_line` | append-file | lowered |
| `assert_stmt` | `AssertStmt` | `op, condition, source_line, source_text` | assert | lowered |
| `assign` | `AssignStmt` | `op, name, value, source_line` | assign / compound | lowered |
| `call_stmt` | `CallStmt` | `op, func_name, args, source_line` | call | lowered |
| `change_dir` | `ChangeDirStmt` | `op, path, source_line` | change_dir | lowered |
| `clamp_collection` | `ClampCollectionStmt` | `op, target, min_val, max_val, source_line` | (LLM-only / no parser stmt) | refuse-list |
| `compound_assign` | `CompoundAssignStmt` | `op, target, operator, value, source_line` | add / subtract / multiply / divide | lowered |
| `copy_file` | `CopyFileStmt` | `op, src, dst, source_line` | copy-file | refuse-list |
| `create_directory` | `CreateDirectoryStmt` | `op, path, source_line` | create-dir | lowered |
| `delete_file` | `DeleteFileStmt` | `op, path, source_line` | delete-file | lowered |
| `enter_raw_mode` | `EnterRawModeStmt` | `op, source_line` | enter_raw_mode | lowered |
| `exit_raw_mode` | `ExitRawModeStmt` | `op, source_line` | exit_raw_mode | lowered |
| `exit_stmt` | `ExitStmt` | `op, code, source_line` | exit | lowered |
| `fail_stmt` | `FailStmt` | `op, message, source_line` | fail | lowered |
| `fill_float_buffer` | `FillFloatBufferStmt` | `op, target, value, source_line` | fill_fbuf | lowered |
| `filter_collection` | `FilterCollectionStmt` | `op, target, item_var, predicate, source_line` | filter | lowered |
| `for_each` | `ForEachStmt` | `op, item_var, index_var, collection, collection_expr, body, source_line` | for-each | lowered |
| `for_range` | `ForRangeStmt` | `op, loop_var, start, end, body, source_line` | for-range | lowered |
| `func_def` | `FuncDefStmt` | `op, name, params, return_type, body, source_line` | function | lowered |
| `if_stmt` | `IfStmt` | `op, condition, then_body, else_body, source_line` | if / branch | lowered |
| `import_stmt` | `ImportStmt` | `op, module, source_line` | use | lowered |
| `list_append` | `ListAppendStmt` | `op, target, value, source_line` | add (List target) | lowered |
| `list_insert` | `ListInsertStmt` | `op, target, index, value, source_line` | (LLM-only / no parser stmt) | refuse-list |
| `list_remove` | `ListRemoveStmt` | `op, target, index, source_line` | remove (List target) | lowered |
| `list_set_index` | `ListSetIndexStmt` | `op, target, index, nested_index, value, source_line` | assign (List[i] target) | lowered |
| `loop_break` | `BreakStmt` | `op, source_line` | break | lowered |
| `loop_continue` | `ContinueStmt` | `op, source_line` | continue | lowered |
| `map_set` | `MapSetStmt` | `op, target, key, value, source_line` | assign (Map[k] target) | lowered |
| `move_file` | `MoveFileStmt` | `op, src, dst, source_line` | move-file | refuse-list |
| `print_error_stmt` | `PrintErrorStmt` | `op, expressions, source_line` | print-err | lowered |
| `print_raw` | `PrintRawStmt` | `op, expressions, source_line` | print-raw | lowered |
| `print_stmt` | `PrintStmt` | `op, expressions, source_line` | print | lowered |
| `record_def` | `RecordDefStmt` | `op, name, fields, source_line` | record | lowered |
| `record_set_field` | `RecordSetFieldStmt` | `op, target, field_name, value, source_line` | assign (rec.field target) | lowered |
| `rename_file` | `RenameFileStmt` | `op, path, new_name, source_line` | rename-file | refuse-list |
| `return_stmt` | `ReturnStmt` | `op, value, source_line` | return | lowered |
| `seed_random` | `SeedRandomStmt` | `op, seed, source_line` | seed_random | lowered |
| `set_add` | `SetAddStmt` | `op, target, value, source_line` | add (Set target) | lowered |
| `set_env_var` | `SetEnvVarStmt` | `op, var_name, value, source_line` | set_env_var | lowered |
| `set_remove` | `SetRemoveStmt` | `op, target, value, source_line` | remove (Set target) | lowered |
| `sleep_ms` | `SleepMsStmt` | `op, duration_ms, source_line` | sleep_ms | lowered |
| `sort_collection` | `SortCollectionStmt` | `op, target, direction, source_line` | sort | lowered |
| `switch_stmt` | `SwitchStmt` | `op, target, cases, default_body, source_line` | match / case | lowered |
| `test_block_stmt` | `TestBlockStmt` | `op, name, body, source_line` | test | lowered |
| `var_decl` | `VarDeclStmt` | `op, name, var_type, value, source_line` | define | lowered |
| `while_loop` | `WhileStmt` | `op, condition, body, source_line` | while | lowered |
| `write_file` | `WriteFileStmt` | `op, filepath, content, source_line` | write (file) | lowered |
| `write_file_bytes` | `WriteFileBytesStmt` | `op, data, filepath, source_line` | write_bytes | lowered |
| `write_json` | `WriteJsonStmt` | `op, target, filepath, source_line` | write (json) | lowered |

## Expression Kinds (`expr_type`)

| `expr_type` | Pydantic Class | Field Order | `meme-tools` Node | Status |
| :--- | :--- | :--- | :--- | :--- |
| `arg_at` | `ArgAtExpr` | `expr_type, index` | builtin:argument | lowered |
| `arg_count` | `ArgCountExpr` | `expr_type` | builtin:argument_count | lowered |
| `base64_decode` | `Base64DecodeExpr` | `expr_type, target` | builtin:base64_decode | lowered |
| `base64_encode` | `Base64EncodeExpr` | `expr_type, target` | builtin:base64_encode | lowered |
| `binary_op` | `BinaryOpExpr` | `expr_type, op, left, right` | binary_op | lowered |
| `bytes_from_float_buffer` | `BytesFromFloatBufferExpr` | `expr_type, target` | builtin:bytes_from_fbuf | lowered |
| `bytes_from_list` | `BytesFromListExpr` | `expr_type, target` | builtin:bytes_from_list | lowered |
| `bytes_from_string` | `BytesFromStringExpr` | `expr_type, target` | builtin:bytes_from_string | lowered |
| `bytes_length` | `BytesLengthExpr` | `expr_type, target` | builtin:length (Bytes target) | lowered |
| `bytes_of_size` | `BytesOfSizeExpr` | `expr_type, size` | builtin:bytes_of_size | lowered |
| `bytes_slice` | `BytesSliceExpr` | `expr_type, target, start, end` | builtin:bytes_slice | lowered |
| `bytes_to_hex` | `BytesToHexExpr` | `expr_type, target` | builtin:bytes_to_hex | lowered |
| `call` | `CallExpr` | `expr_type, func_name, args` | call | lowered |
| `character_of` | `CharacterOfExpr` | `expr_type, target` | builtin:character_of | lowered |
| `current_dir` | `CurrentDirExpr` | `expr_type` | builtin:current_dir | lowered |
| `current_epoch` | `CurrentEpochExpr` | `expr_type` | builtin:current_epoch | lowered |
| `empty_bytes` | `EmptyBytesExpr` | `expr_type` | builtin:empty_bytes | lowered |
| `empty_float_buffer` | `EmptyFloatBufferExpr` | `expr_type` | builtin:empty_fbuf | lowered |
| `empty_set` | `EmptySetExpr` | `expr_type, element_type` | empty_collection (Set<T>) | lowered |
| `env_var` | `EnvVarExpr` | `expr_type, var_name, default_val` | builtin:env_var | lowered |
| `file_exists` | `FileExistsExpr` | `expr_type, filepath` | builtin:file_exists | lowered |
| `file_stat` | `FileStatExpr` | `expr_type, filepath` | builtin:file_stat | lowered |
| `float_buffer_dot` | `FloatBufferDotExpr` | `expr_type, left, right` | builtin:fbuf_dot | lowered |
| `float_buffer_from_bytes` | `FloatBufferFromBytesExpr` | `expr_type, target` | builtin:fbuf_from_bytes | lowered |
| `float_buffer_from_list` | `FloatBufferFromListExpr` | `expr_type, target` | builtin:fbuf_from_list | lowered |
| `float_buffer_length` | `FloatBufferLengthExpr` | `expr_type, target` | builtin:length (FloatBuffer target) | lowered |
| `float_buffer_of_size` | `FloatBufferOfSizeExpr` | `expr_type, size` | builtin:fbuf_of_size | lowered |
| `float_buffer_slice` | `FloatBufferSliceExpr` | `expr_type, target, start, end` | builtin:fbuf_slice | lowered |
| `float_buffer_sum` | `FloatBufferSumExpr` | `expr_type, target` | builtin:fbuf_sum | lowered |
| `float_of` | `FloatOfExpr` | `expr_type, target` | builtin:float_of | lowered |
| `format_float` | `FormatFloatExpr` | `expr_type, target, decimals` | builtin:format_decimals | lowered |
| `format_int` | `FormatIntExpr` | `expr_type, target` | text_of | lowered |
| `int_of` | `IntOfExpr` | `expr_type, target` | builtin:int_of | lowered |
| `is_digit` | `IsDigitExpr` | `expr_type, target` | is_digit | lowered |
| `is_letter` | `IsLetterExpr` | `expr_type, target` | is_letter | lowered |
| `is_lower` | `IsLowerExpr` | `expr_type, target` | is_lower | lowered |
| `is_terminal` | `IsTerminalExpr` | `expr_type` | builtin:is_terminal | lowered |
| `is_upper` | `IsUpperExpr` | `expr_type, target` | is_upper | lowered |
| `list_files` | `ListFilesExpr` | `expr_type, path` | builtin:list_files | lowered |
| `list_from_float_buffer` | `ListFromFloatBufferExpr` | `expr_type, target` | builtin:list_from_fbuf | lowered |
| `list_index` | `ListIndexExpr` | `expr_type, target, index` | index (List target) | lowered |
| `list_length` | `ListLengthExpr` | `expr_type, target` | builtin:length (List target) | lowered |
| `list_literal` | `ListLiteralExpr` | `expr_type, elements, element_type` | list / empty_collection (List<T>) | lowered |
| `literal` | `LiteralExpr` | `expr_type, value, data_type` | int / float / string / identifier(true|false) | lowered |
| `map_get` | `MapGetExpr` | `expr_type, target, key, default_val` | index (Map target) / map_get_default | lowered |
| `map_has_key` | `MapHasKeyExpr` | `expr_type, target, key` | binary_op(has key) | lowered |
| `map_literal` | `MapLiteralExpr` | `expr_type, key_type, value_type, entries` | map / empty_collection (Map<K, V>) | lowered |
| `math_const` | `MathConstExpr` | `expr_type, name` | builtin:math_pi | lowered |
| `math_func` | `MathFuncExpr` | `expr_type, func, args` | builtin:math_* | lowered |
| `monotonic_ms` | `MonotonicMsExpr` | `expr_type` | builtin:monotonic_ms | lowered |
| `number_of` | `NumberOfExpr` | `expr_type, target` | builtin:number_of | lowered |
| `optional_is_nothing` | `OptionalIsNothingExpr` | `expr_type, target, negated` | comparison (is [not] nothing) | lowered |
| `optional_none` | `OptionalNoneExpr` | `expr_type` | nothing | lowered |
| `optional_unwrap` | `OptionalUnwrapExpr` | `expr_type, target` | value_of | lowered |
| `optional_unwrap_or_default` | `OptionalUnwrapOrDefaultExpr` | `expr_type, target, default_val` | binary_op(or else) | lowered |
| `optional_wrap` | `OptionalWrapExpr` | `expr_type, value` | optional | lowered |
| `parse_int` | `ParseIntExpr` | `expr_type, target` | builtin:parse_int | lowered |
| `parse_int_or_default` | `ParseIntOrDefaultExpr` | `expr_type, target, default_val` | binary_op(or else on parse_int) | lowered |
| `path_within` | `PathWithinExpr` | `expr_type, filepath, root` | binary_op(is within) | lowered |
| `random_float` | `RandomFloatExpr` | `expr_type, min_val, max_val` | builtin:random_float / builtin:random_float_range | lowered |
| `random_int` | `RandomIntExpr` | `expr_type, min_val, max_val` | builtin:random_int | lowered |
| `random_list` | `RandomListExpr` | `expr_type, count, min_val, max_val, implicit_bounds` | (LLM-only / unreachable) | refuse-list |
| `random_uuid` | `RandomUuidExpr` | `expr_type` | builtin:random_uuid | lowered |
| `read_file_bytes` | `ReadFileBytesExpr` | `expr_type, filepath` | builtin:read_file_bytes | lowered |
| `read_file_bytes_chunk` | `ReadFileBytesChunkExpr` | `expr_type, count, filepath, offset` | builtin:read_file_bytes_chunk | lowered |
| `read_file_lines` | `ReadFileLinesExpr` | `expr_type, filepath, default_val` | builtin:read_file_lines | lowered |
| `read_file_string` | `ReadFileStringExpr` | `expr_type, filepath, default_val` | builtin:read_file | lowered |
| `read_input` | `ReadInputExpr` | `expr_type, prompt, target_type` | builtin:read <T> | lowered |
| `read_json_list` | `ReadJsonListExpr` | `expr_type, filepath, element_type, explicit_type, default_val` | builtin:read_json_file: List<T> | lowered |
| `read_json_record` | `ReadJsonRecordExpr` | `expr_type, record_name, filepath, default_val` | builtin:read_json_record: <R> | lowered |
| `read_json_records` | `ReadJsonRecordsExpr` | `expr_type, record_name, filepath, default_val` | builtin:read_json_records: <R> | lowered |
| `read_key` | `ReadKeyExpr` | `expr_type, timeout_ms` | builtin:read_key | lowered |
| `read_line_opt` | `ReadLineOptExpr` | `expr_type, prompt, default_val` | builtin:read_line_opt | lowered |
| `realpath` | `RealpathExpr` | `expr_type, filepath` | builtin:realpath | lowered |
| `record_field` | `RecordFieldExpr` | `expr_type, target, field_name` | field_access | lowered |
| `record_literal` | `RecordLiteralExpr` | `expr_type, record_name, fields` | record_init | lowered |
| `run_command` | `RunCommandExpr` | `expr_type, argv` | builtin:run_command | lowered |
| `run_interactive` | `RunInteractiveExpr` | `expr_type, argv` | builtin:run_interactive | lowered |
| `secure_random_hex` | `SecureRandomHexExpr` | `expr_type, num_bytes` | builtin:secure_random_hex | lowered |
| `secure_random_int` | `SecureRandomIntExpr` | `expr_type, min_val, max_val` | builtin:secure_random_int | lowered |
| `set_contains` | `SetContainsExpr` | `expr_type, target, value` | binary_op(contains on Set) | lowered |
| `set_length` | `SetLengthExpr` | `expr_type, target` | builtin:length (Set target) | lowered |
| `set_literal` | `SetLiteralExpr` | `expr_type, elements, element_type` | set | lowered |
| `sha256` | `Sha256Expr` | `expr_type, target` | builtin:sha256 | lowered |
| `sha256_file` | `Sha256FileExpr` | `expr_type, filepath` | builtin:sha256_file | lowered |
| `str_contains` | `StrContainsExpr` | `expr_type, target, substring` | binary_op(contains on String) | lowered |
| `str_ends_with` | `StrEndsWithExpr` | `expr_type, target, suffix` | binary_op(ends with) | lowered |
| `str_starts_with` | `StrStartsWithExpr` | `expr_type, target, prefix` | binary_op(starts with) | lowered |
| `string_char_at` | `StringCharAtExpr` | `expr_type, target, index` | builtin:char_at | lowered |
| `string_from_bytes` | `StringFromBytesExpr` | `expr_type, target` | builtin:string_from_bytes | lowered |
| `string_index_of` | `StringIndexOfExpr` | `expr_type, target, substring` | builtin:index_of | lowered |
| `string_join` | `StringJoinExpr` | `expr_type, items, separator` | builtin:join | lowered |
| `string_length` | `StringLengthExpr` | `expr_type, target` | builtin:length (String target) | lowered |
| `string_lower` | `StringLowerExpr` | `expr_type, target` | builtin:lower | lowered |
| `string_replace` | `StringReplaceExpr` | `expr_type, target, old, new` | builtin:replace | lowered |
| `string_slice` | `StringSliceExpr` | `expr_type, target, start, end` | builtin:slice | lowered |
| `string_split` | `StringSplitExpr` | `expr_type, target, separator` | builtin:split | lowered |
| `string_trim` | `StringTrimExpr` | `expr_type, target` | builtin:trim | lowered |
| `string_upper` | `StringUpperExpr` | `expr_type, target` | builtin:upper | lowered |
| `terminal_size` | `TerminalSizeExpr` | `expr_type` | builtin:terminal_size | lowered |
| `try_change_dir` | `TryChangeDirExpr` | `expr_type, path` | builtin:try_change_dir | lowered |
| `unary_op` | `UnaryOpExpr` | `expr_type, op, operand` | unary_op (- / not) | lowered |
| `var_ref` | `VarRefExpr` | `expr_type, name` | identifier | lowered |

## Helper Structures

| Pydantic Class | Field Order |
| :--- | :--- |
| `AmbiguityCandidate` | `option, description, canonical_meme, replacement_ir, replaces_whole_program` |
| `FuncParam` | `name, param_type` |
| `MapEntry` | `key, value` |
| `ProgramIR` | `statements, imported_definitions, module_files` |
| `RecordFieldDef` | `name, field_type` |
| `RecordFieldInit` | `name, value` |
| `SwitchCase` | `value, body` |
| `SynthesisResult` | `items` |

## Explicit Refusal Contract

Any `opaque` node, unsupported statement/expression kind, or parse/type error
refuses to write a lockfile and exits with code `1`:

```
<file>: Error: <kind> is outside the native lock subset (line <L>)
```

LLM-only or parser-unreachable IR kinds (`ambiguity`,
`random_list`, `clamp_collection`, `list_insert`) and parsed/type-checked but
unlowered `copy-file`, `move-file`, `rename-file` statements are outside the
native lock subset.

Additional explicit refusals:
- **Invalid, NUL (`\u0000`), and lone-surrogate string escapes:** refused with
  `invalid/NUL/surrogate string escape is outside the native lock subset`
  (C-compiled Memelang runtime strings are NUL-terminated; valid UTF-16
  surrogate pairs such as `\ud83d\ude00` decode cleanly to their Unicode scalar
  value).
- **2D / nested indexed assignments (`set grid[i][j] to v`,
  `set a[b[0]] to v`):** outside the native lock subset (`nested_index` is not
  lowered and `verifier.meme` rejects nested bracket targets).
