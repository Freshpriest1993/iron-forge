# Diagnostic details

## Review exclusions

Three exact game-date messages for the unexpected token `context_type` are excluded from the desktop review list and plain-text report. The locations under `common/scripted_guis/` are `02_conditional_peace_deals_scripted_gui.txt` at lines 8 and 155 and `COLDWAR_EB_contracts_scripted_gui.txt` at line 6. Matching applies to all projects. Inspect the JSON fields `exclusion_reason` and `review_counts` to audit these decisions.

## CLI output

Use `--output` with a new filename. The command returns 0 for a completed audit even when the log contains errors, 1 for input or output failures and 2 for invalid arguments.

## How to interpret a report

- **Raw evidence.** Both supported headers begin with a 24-hour clock. An engine-source header ends with a bracketed filename and line number and may contain extra context tags. A game-date header has a second bracket containing no_game_date or a date such as 2042.03.11.06, followed by a colon. The four date fields give the game year, month, day and hour. The parser also accepts fractional seconds. Each occurrence keeps its raw record, context fields in order, timestamp, and starting log line (counted from 1).
- **Severity.** A recognized header establishes an engine-formatted record. The explicit error count includes only records with an E or ERROR tag, or a message starting with Error: (case-insensitive). W/WARNING and I/INFO work the same way. The first recognized severity tag takes precedence over the message prefix. An unmarked record has unspecified severity.
- **Inferred categories.** An unexpected token with a referenced .mod file indicates a descriptor parse diagnostic. Other named unexpected tokens, explicit wording about localisation key collisions, and attempts to set an unowned capital state have their own categories. Broader localisation, asset and script rules cover other messages. Other diagnostics and all unparsed material get unclassified. These labels help triage and do not establish a root cause or a responsible mod.
- **Locations.** The engine source comes from the header. A content reference comes from a message containing file: PATH line: N or file: PATH near line: N, with support for quoted paths and a comma before the line field. Neither location is the physical input log line.
- **Repeats.** The grouping key consists of record kind, declared severity, engine source and line, and exact multiline message. Only line endings are normalized in the message. Timestamps and other context can vary between repeats. Groups follow first appearance. Occurrences remain in input order within each group. To reconstruct chronological file order across groups, sort occurrences by log_line.
- **JSON.** Schema version 1 retains input, encoding, summary, and groups. The additive header_counts object gives recognized, engine_source, and game_date totals. The existing summary.engine_records field counts engine-source headers. The category_counts object totals occurrences by inferred category across exact groups. New reports can include game_date_record alongside engine_record and unparsed. Each occurrence includes game_date as the original date string or null when unavailable. Readers of older reports can calculate the recognized total as summary.records minus summary.unparsed. Each group has a count and an occurrences array. Missing scalar metadata appears as null. The text report prints the original record for each occurrence.

## Input handling and limits

UTF-8 is the default for unmarked text. A byte-order mark (BOM) identifies UTF-8, UTF-16, or UTF-32. If unmarked UTF-8 decoding fails, the parser tries Windows-1252. A legacy encoding can decode to incorrect characters without an error. Pass an explicit codec using --encoding when the file's encoding is known. Unmarked input containing a zero byte requires explicit encoding, for example --encoding utf-16-le. Undecodable bytes cause a failure. Files with only whitespace produce zero records.

A line starting with a left bracket in column one starts a new record, even if its header is malformed. Other lines continue the current record. Leading blank lines are ignored. This preserves indented and unindented stack traces, but a bracketed continuation can split a message, and unrelated unprefixed prose can attach to the previous entry. Unsupported headers and orphan text remain visible as unparsed records. Raw text preserves characters and internal whitespace after decoding. CRLF and CR become LF, and file terminators are excluded from the final record.

The engine reads the entire file into memory and retains every occurrence. The reports cover one snapshot of one log. Validation used synthetic logs and one 20-record MDCW snapshot. Date recognition checks field widths and ranges without simulating a game calendar. Coverage of game versions, mods, unusual header formats and very large logs requires representative runtime samples.
