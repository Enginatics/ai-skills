---
name: coding-standards
description: SQL and PL/SQL coding standards for Blitz Report content: report SQL, LOV queries, upload packages. Use whenever writing or reviewing SQL or PL/SQL for a Blitz Report or Blitz Upload.
user-invocable: false
---

# Coding Standards

Self-audit every SQL / PL-SQL / VBA edit against these rules before presenting or deploying it, including one-off operator, migration and test scripts, which are written standards-compliant from the first draft (never "functional first, restyle later"). Most-missed: alias every table including the `delete`/`update`/`insert` target and qualify every column (#5/#6); a space around `=`; a redundant `nvl`; `!=` instead of `<>`.

Rule numbers are fixed: the linter and other files refer to them. Examples, exceptions and reasons are in `coding-standards-examples` skill; the rules of the last section are explained in `coding-standards-traps` skill. Read the rule there before departing from it or when a line below is not enough. A new rule gets one line here and its detail there.

## Layout

- **#1** No redundant brackets or code: `and` binds tighter than `or`.
- **#3** No `else null` in a `case`.
- **#4** One `when` per line, with its `then` when it fits. A space between a closing bracket and a keyword: `) loop`.
- **#7** Two blank lines before and after each top-level procedure of a package body; one blank line inside procedures and between spec declarations; none between `procedure x is` and its first declaration.
- **#8** No comment lines as separators.
- **#9** No spaces around `:=`, `=`, `<>` and the other comparison operators.
- **#16** SQL and PL/SQL files have CRLF line endings and no UTF-8 BOM.
- **#19** All code lowercase, arguments included (`userenv('lang')`). String literals that are data keep their case (`'Date'`, `'<multiple_values>'`).
- **#24** Everything between `declare` or `is` and `begin` is flat; everything between `begin` and `end` is indented by 2 spaces per level. Parameters align with the procedure name or the call. No alignment padding.
- **#28** No `as` before a column alias.
- **#31** One select column, from table, where condition, insert column and inserted value per line; the table restricted first comes first in `from`. A single line only for a very small query.
- **#33** One space between an expression and its alias; no alias that equals the column name.
- **#34** `<>`, never `!=` (`&lt;&gt;` in XML).
- **#44** Wrap a line only beyond about 200 characters; `and`/`or` stand at the end of a line, never at the start.

## SQL

- **#2 / #30** No redundant `nvl` or conversion: `nvl(col,'N')='Y'` is `col='Y'`, and `l_count>0` is already false for null. Keep the `nvl` only in a negation whose sentinel differs from the literal (`nvl(col,'X')<>'VALID'`) when null rows exist and must be flagged.
- **#5** Alias every table, also in a single-table query, and qualify every column. Exception: `dual`.
- **#6** The alias is the first letter of each part of the table name (`xxen_report_parameters` is `xrp`), with the `v` of a view; never a reserved word (`ap_suppliers` is `aps`). A table joined twice gets a suffix (`hcsua_ship`, `hcsua_bill`).
- **#10** Bind variables, not literals, in dynamic SQL.
- **#21** Traditional Oracle joins, not ANSI. Exception: a genuine `full join` in its own inline view.
- **#22** `xxen_util.meaning(code,type,application_id)` and `xxen_util.lookup_code(meaning,type,application_id)` instead of joins to lookup tables. An LOV on an FND lookup reads `fnd_lookup_values_vl` with `security_group_id=0` and `enabled_flag='Y'`.
- **#23** Joins flow left to right in `from` order with `(+)` on the right (`xu.header_id=ooha.header_id(+)`); only a constant keeps it on the left (`rtt.language(+)=userenv('lang')`). In a correlated subquery the outer value is on the left.
- **#25** No `is not null` on a value already used in an equality.
- **#26** No `rownum=1` when the filter is a unique key, also in scalar subqueries.
- **#27** Nested subqueries with the aliases `x`, `y`, `z` and `select x.*`, not `with ... as`. A subquery of several lines has its `(` on its own line.
- **#32** No hardcoded translatable text: compare lookup codes, show meanings. Error messages come from the Oracle message dictionary wherever a seeded message fits.
- **#35** `coalesce` for three or more fallbacks, and always when a fallback is a subquery or function call (`nvl` evaluates it for every row).
- **#41** Never show raw Y/N: `xxen_util.yes(col)` gives Yes or blank. New flag columns of our own tables store `Y` or null.
- **#42** Never wrap an indexed date column: `col>=:date_from` and `col<:date_to+1`.
- **#45** `_vl` views instead of `_b` and `_tl` joins. Items come from `mtl_system_items_vl` (translated description, has `concatenated_segments`), not `mtl_system_items_b_kfv`.
- **#46** Users see display values, never ids or codes: `xu.status_` and `xu.action_`, the LOV's `value`, translated lookups. A Date parameter is bound as a date: never `to_date(:p,...)`.
- **#49** Generate rows or split a list with `table(xxen_util.rowgen(n)) rowgen`, never `connect by level`.
- **#55** Every identifier has at most 30 bytes, SQL column aliases and index names included. 19c accepts longer ones; 11g and 12.1 fail with `ORA-00972` or `PLS-00114`.
- **#57** `in (subquery)` for a membership test, not `exists`; `not exists` when the subquery column can be null.
- **#70** Test for the value you mean (`flag='N'`), not for the absence of another (`flag<>'Y'`).

## PL/SQL and general

- **#11** Package spec and body have the same procedure order.
- **#12** Combine nested loops into one query where possible.
- **#13** No code duplication: search for an existing implementation, then extend it or move it to a shared place.
- **#14** A helper used by one procedure is declared inside it; no unnecessary package globals.
- **#15** EBS standard types (`fnd_table_of_varchar2_4000`) instead of custom record types.
- **#17** No exception handling unless required. A needed `when others` logs `dbms_utility.format_error_stack||dbms_utility.format_error_backtrace`, never only `sqlerrm`.
- **#18** Log and error messages in consistent, proper English: `write_log('p_line_id: '||p_line_id)`.
- **#20** No `get_` prefix in function names.
- **#29** A cursor `for` loop instead of `select into` with exception handling, its SQL at the indentation of the `for`.
- **#37** Minimalistic code: no unnecessary variables, queries or logic.
- **#38** Use the highest-level Oracle interface: public API, then standard utility (`FNDGFU`, `FNDLOAD`), then table handler, before any direct DML.
- **#40** The product is "Blitz Report", not "Blitz".
- **#50** No guard that cannot fire: check whether the case can occur, and leave the guard out when it cannot.
- **#52** No support for a superseded format: migrate the data once and read only the new format.
- **#53** Initialise a variable in its declaration when the value is a simple expression.
- **#54** Comments are one or two short lines saying why; never describe the change or the previous behaviour.

## Read `coding-standards-traps` skill before you write one of these

- **#36** truncating a string: `substrb` to a variable's byte limit, `substr` to a processing limit
- **#36a** `||`, `concat` or `listagg` on long values (`ORA-01489` beyond 4000 bytes)
- **#43** a cached id used in a `not in` list: default it to `-99`, not null
- **#47** a query on the data dictionary: `user_*` before `all_*` before `dba_*`
- **#48** an API call with `fnd_api.g_miss_*` values: they are not null
- **#51** date validation against `sysdate`: `trunc` both sides
- **#56** code that parses SQL text: scan it left to right, no greedy regular expression
- **#60** a filter on an outer-joined table: without `(+)` it drops the driving row
- **#61** a delimited list built in a loop: separator by position, not by the list being non-null
- **#62** an `xmltable` subquery in an update, delete or join with a real table
- **#65** `decode(x,0,null,x)`: it returns text, use `nullif(x,0)`
- **#66** `xxen_util.clob_replace` with a replacement that contains the search text
- **#67** a PL/SQL function in a subquery's predicate: wrap it in `(select f(...) from dual)`
- **#68** a routine that accepts an id or a display value: it must be told which one it gets
- **#69** a `result_cache` function
- **#71** a correlated subquery inside an `or` of a join filter
- **#73** a temporary table's LOB passed to an autonomous transaction
- **#74** a comparison with `substr` that can run past the end of the string
- **#75** a `regexp_*` function on a CLOB column
- **#76** an assignment to a field of a cursor `for` loop record
- **#77** a number or a date joined to a CLOB with `||`
