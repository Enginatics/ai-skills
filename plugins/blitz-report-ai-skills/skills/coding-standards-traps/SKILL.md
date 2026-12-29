---
name: coding-standards-traps
description: Oracle SQL and PL/SQL traps: outer-join filters, CLOB and XMLTABLE handling, result cache, data dictionary queries, SQL parsing. Use before writing one of the constructs the coding-standards skill lists.
user-invocable: false
---

# Coding Standards: Traps

Oracle and engine behaviour that a test on one instance does not show. Numbers as in `coding-standards` skill.

36. **PL/SQL string truncation — substr vs substrb**
    - Use `substrb` only when truncating to a variable's byte limit (e.g. 32767 for varchar2). With AL32UTF8, 32767 chars can be 131068 bytes → ORA-06502. Use `substrb(text,1,32767)` instead.
    - Use `substr` when truncating to an arbitrary processing limit (e.g. 4000). You want N characters of content, not bytes.
    - Rule of thumb: Is the limit the target variable's max size? → `substrb`. Is it a "good enough" processing limit? → `substr`.

36a. **`ORA-01489: result of string concatenation is too long` is raised only by `||` / `concat` / `listagg`** — under `max_string_size=STANDARD` (the EBS default, 4000-byte SQL varchar2) the other string functions (`replace`, `regexp_replace`, `rpad`, `lpad`, `substr`) silently truncate at 4000 instead. Corollaries:
    - A PL/SQL function returning `varchar2` is treated as `varchar2(4000)` when called from SQL: a longer result raises `ORA-06502` at the call site, so any value that comes back is already ≤4000 bytes.
    - The classic trap is `'|'||some_function(...)||'|' like '%|FOO|%'` on a value near 4000 bytes: the two extra characters overflow. Rewrite the pipe-anchored `like` as bare patterns (`x like '%|FOO|%' or x like 'FOO|%' or x like '%|FOO' or x='FOO'`), or `substrb(value,1,3900)` before any `||`.
    - Signature in a report log: `ERROR fetching data` with a stack `ORA-01489 → SYS.DBMS_SQL → APPS.XXEN_REPORT (dbms_sql.fetch_rows)` — the framework is only the messenger, the offending `||` is in the report/upload SQL, and it fails only on the rows whose value is that long (a filtered test run passes).

43. **Default cached id-lookup variables to an impossible sentinel (e.g. `-99`), not null**, when they will be used in `NOT IN` clauses
    - When replacing a `user_name`/`name`→id subquery with a cached variable (e.g. `l_enginatics_user_id`), initialize to `-99` rather than leaving nullable
    - Reason: `col not in (-1, null)` evaluates to null → filters ALL rows out. The original `user_name not in ('ANONYMOUS','ENGINATICS')` correctly returned rows when the user didn't exist — a null variable would silently break that semantic on instances where the lookup returns no row.
    ```sql
    -- Bad (breaks NOT IN on instances where ENGINATICS user doesn't exist):
    l_enginatics_user_id number;
    for c in (select fu.user_id from fnd_user fu where fu.user_name='ENGINATICS') loop
      l_enginatics_user_id:=c.user_id;
    end loop;
    -- ...
    where xrp.created_by not in (-1,l_enginatics_user_id) -- null → no rows pass

    -- Good (sentinel default):
    l_enginatics_user_id pls_integer:=-99;
    ```

47. **Use the most restrictive Oracle data-dictionary view possible.** Narrower views are faster and convey intent — `user_objects` says "my own schema", `all_objects` "any object I can see", `dba_objects` "the whole database, needs SELECT ANY DICTIONARY". The choice follows the OWNER of the object (the EBS custom-development storage split):
    - **`user_*`** — objects owned by the schema running the script (`apps` for our install/upgrade flow): APPS-owned packages, views, types, synonyms, our customized Oracle bodies (`FND_WEBFILE`), APPS' own privileges (`user_sys_privs`, `user_tab_privs`), the schema's ORDS objects (`user_ords_*`). Drop redundant `owner='APPS'` / `grantee='APPS'` predicates.
    - **`all_*`** — objects in another schema visible to APPS: the storage objects (`TABLE`, `INDEX`, `SEQUENCE`, their triggers) of the custom schema (`XXEN` by default, customers may choose another — from APPS `user_tables` returns nothing for them), JA, APPLSYS, SYS via SELECT ANY DICTIONARY, ECC, ORDS_METADATA.
    - **`dba_*`** — only when there is no narrower alternative: DB-wide scope (`dba_objects do where do.status<>'VALID'` after an install), tablespace metadata (`dba_tablespaces` — `user_tablespaces` shows only quota'd ones), foreign admin-user lookups (`dba_users du where du.username in ('EBS_SYSTEM','SYSTEM')`).
    ```sql
    -- Bad (XXEN_SCHUB is an APPS-owned package):
    select 'Y' from dba_objects do where do.object_name='XXEN_SCHUB' and do.object_type='PACKAGE' and rownum=1
    -- Good:
    select 'Y' from user_objects uo where uo.object_name='XXEN_SCHUB' and uo.object_type='PACKAGE' and rownum=1

    -- Bad (XXEN_REPORTS lives in the custom schema — user_tables from APPS returns nothing):
    select ut.tablespace_name from user_tables ut where ut.table_name='XXEN_REPORTS' and rownum=1
    -- Good:
    select at.tablespace_name from all_tables at where at.table_name='XXEN_REPORTS' and rownum=1

    -- Bad (checking APPS' own system privilege):
    select dsp.privilege from dba_sys_privs dsp where dsp.grantee='APPS' and dsp.privilege='SELECT ANY DICTIONARY'
    -- Good:
    select usp.privilege from user_sys_privs usp where usp.privilege='SELECT ANY DICTIONARY'
    ```
    - `user_arguments`/`all_arguments` filtered by `package_name` scan every argument of the schema (over 4 minutes on an EBS APPS schema); filter by `object_id` from `user_objects`, which uses the index (0.2 s). Never query them in code that runs per row of a report: on a 12.2 instance a lookup joined from `user_objects` by `object_id` took half a minute. To test whether a procedure takes an argument, call `dbms_describe.describe_procedure`, which resolves the name as the call does, and cache the answer per session (`event_id_argument` in `XXEN_FSG.view_transaction_`).
    - **Column-availability trap — `all_*` is not `dba_*` minus a filter.** `all_users` lacks `default_tablespace`, `temporary_tablespace`, `created`, `account_status`, `profile` (they exist only on `dba_users`/`user_users`); `select au.default_tablespace from all_users au` parses on its own but fails at runtime with `ORA-00904`, which inside an embedded cursor cascades into `PLS-00364: loop index variable 'C' use is invalid` on every reference. Before tightening `dba_X` → `all_X`, `desc all_X` and confirm every selected column exists; foreign admin-user metadata always stays on `dba_users`.

48. **`fnd_api.g_miss_*` sentinels are NOT null.** The Oracle FND API "no-change" sentinels are real values masquerading as missing:
    - `fnd_api.g_miss_char` = `chr(0)`
    - `fnd_api.g_miss_num`  = `9.99e125`
    - `fnd_api.g_miss_date` = `'01-JAN-4712'`

    Never assume `is null` will detect them. When calling an Oracle API that uses these as "no change" markers, watch for two failure modes:
    - **Wrapping the value yourself**: `if l_value is not null then ...` skips logic that should run for g_miss; use `if l_value <> fnd_api.g_miss_*` (with type-matched comparison) or `nvl(l_value,sentinel)=sentinel` instead.
    - **API-side `is not null` checks that misfire on the sentinel**: some Oracle public APIs gate work on `if p_date is not null` and use g_miss_date as no-change concurrently. Passing g_miss_date trips the `is not null` check and triggers the work as if you'd supplied a real value. Known case: `inv_loc_wms_pub.update_locator` (bug 7297065) — see `upload-api-patterns` skill § INV Stock Locator Upload for the documented workaround pattern.

51. **Trunc both sides of date comparisons in validation logic — calendar-day semantics, not instant-in-time.** When PL/SQL validation logic compares a date value (column, bind variable, or user-supplied parameter) against `sysdate` for correctness purposes (e.g. "must be ≥ today", "no more than N years in the future", "cannot be in the past"), apply `trunc` to BOTH sides of the comparison. Calendar-day semantics: a "today" check must accept any time during today, not just midnight; a "yesterday" check must reject yesterday regardless of clock time.
    - The canonical pattern: `trunc(p_date)<trunc(sysdate)` for "must be ≥ today" rejection.
    - An asymmetric form like `p_date<trunc(sysdate)` silently lets "yesterday at 11pm" through whenever `sysdate` has elapsed past midnight, because `trunc` strips time on one side only — the bind still carries `23:00:00`, the right side is `00:00:00`, and the comparison says "false, accept" when it should say "true, reject".
    - For "N years from today" caps: use `trunc(p_date)>trunc(sysdate)+N*365` (calendar-day arithmetic with both sides truncated).
    - **Pairs with — does not conflict with — rule #42** (which forbids `trunc` on indexed date columns in WHERE clauses for performance). Rule #42 is about SQL queries against base tables (kills index access → full table scan). This rule is about PL/SQL validation logic comparing user-supplied dates to `sysdate` (correctness — no index involved). The two rules apply in different contexts and have different goals.
    ```sql
    -- Good (trunc both sides — calendar-day semantics, "today" accepted any time of day):
    if trunc(p_effective_date)<trunc(sysdate) then
      message_:='Effective date cannot be in the past.';
      raise le_validation_exception;
    end if;
    if trunc(p_end_date)>trunc(sysdate)+300*365 then
      message_:='End date cannot be more than 300 years in the future.';
      raise le_validation_exception;
    end if;

    -- Bad (no trunc — time-of-day discriminates within a single calendar day, "today 09:00" rejected at 10:00):
    if p_effective_date<sysdate then
      message_:='Effective date cannot be in the past.';
      raise le_validation_exception;
    end if;

    -- Bad (asymmetric — lets yesterday-late-evening through):
    -- p_date holds e.g. yesterday 23:00:00; trunc(sysdate) is today 00:00:00; 23:00<00:00 is false → row accepted as "today"
    if p_effective_date<trunc(sysdate) then
      message_:='Effective date cannot be in the past.';
      raise le_validation_exception;
    end if;
    ```

56. **Never parse SQL text with a greedy `.+` regex under the `n` flag — scan it left to right instead.** `regexp_substr` patterns chaining several unbounded `.+` over a whole statement (dot matches newline under `'n'`) backtrack combinatorially AND pick the wrong text: `.+` latches onto the LAST `id`/`value` alias anywhere in the statement (scalar subqueries, inline views, later `union all` branches), whereas Oracle names result columns from the FIRST select. `xxen_api.value_equal_to_id` is the reference scanner.
    - Symptom: pure CPU inside the regex engine — ASH shows `ON CPU` against whatever SQL called it and no slow SQL is findable; read the ASH `Procedure`/`Code` column instead of hunting for a statement.
    - Scanner shape: strip comments preserving literals; track string literals, quoted identifiers and bracket depth; split the select list on depth-0 commas up to the depth-0 `from`; take the trailing identifier as the alias (`as` optional, a bare/qualified column is named after itself, `"Quoted"` honoured); descend into the inline view or `with` block for `select x.* from (..) x`. Bracket depth is what keeps a scalar subquery's inner `from` from ending the select list.
    - PL/SQL `trim`/`rtrim`/`ltrim` strip only SPACES, not newlines or tabs: trim with an explicit set, `ltrim(rtrim(s,g_ws),g_ws)` where `g_ws:=' '||chr(9)||chr(10)||chr(13)||chr(12)`.
    - Package-body constants must precede every subprogram body (`PLS-00103` otherwise).
    - If a regex must stay, gate it behind a cheap linear `regexp_instr` for a literal token it requires (a non-matching regex still pays full backtracking), and `\s` is NOT whitespace inside a bracket expression — Oracle follows POSIX, so `[\s.]` matches backslash, `s` and dot; use `[[:space:].]`.
    - Validate a parser against the whole LOV population AND synthetic cases (id-last select lists), comparing captured groups, not just the boolean result.

60. **A predicate on an OUTER-JOINED table written without `(+)` silently DROPS the driving row — it does not "keep the row and null the column".** With `(+)` syntax only predicates carrying `(+)` are join conditions; everything else is a post-join filter. `a.id=b.id(+) and <filter on b without (+)>` therefore behaves like an inner join whenever the driving row HAS matches: rows failing the filter are removed and Oracle does not re-null-extend the driving row, so a driving row disappears when ALL its matched rows fail. Rows with NO match still pass (`null` satisfies `nvl(col,x)=x`), which is exactly what hides the bug in testing — it only bites the entities that have child rows.
    - The shape to watch for is an `nvl(<outer table>.<col>,<sentinel>)=<sentinel>` "parent-level child row" filter. It must carry the `(+)` inside the `nvl`:
      ```sql
      -- Bad: an account whose receipt methods are ALL site-level loses its account row completely
      hca.cust_account_id=rcrm.customer_id(+) and
      nvl(rcrm.site_use_id,0)=0 and
      -- Good: stays a join condition, non-matching rows are null-extended
      hca.cust_account_id=rcrm.customer_id(+) and
      nvl(rcrm.site_use_id(+),0)=0 and
      ```
    - Audit rule: in any `from` list with old-style outer joins, every predicate naming an outer-joined alias must either carry `(+)` or be a deliberate "matched rows only" filter you can justify; sibling child tables joined the same way (profiles / contacts / bank accounts / receipt methods) must all be written the same — an odd one out missing the `(+)` is a typo. Verify by counting parents with vs without children before and after.
    - The remedy is not always `(+)`: a filter on the outer-joined table's OWN column (e.g. `nvl(rcrm.primary_flag,'Y')=decode(:p,'Y',nvl(rcrm.primary_flag,'Y'),'Y')`) belongs in an inline view applied BEFORE the join — `(select /*+ inline */ ... from ra_cust_receipt_methods rcrm where rcrm.primary_flag=decode(:p,'Y',rcrm.primary_flag,'Y')) rcrm` — so non-primary rows never enter the join. Audit heuristic: a predicate line that names an outer-joined alias and contains no `(+)` token at all is a filter, not a join condition.
    - When backporting such a fix to a customer's older build, check which UNION branch that customer's PARAMETERS actually execute (e.g. `Update Level = Site` never runs the account branch); the request log's `Parameters and binds` section prints the deployed SQL, so confirm the predicates there rather than inferring them. `ra_cust_receipt_methods` has no `org_id` (keyed on `customer_id` + `site_use_id` only), so a site use in ANY operating unit can match.
    - Related to #23 (join flow) and #50 (no guard that cannot fire): this is the opposite failure — a predicate that fires when it must not.

61. **Building a delimited list: derive the separator from the POSITION, never from the accumulator being non-null.** `l_list:=l_list||case when l_list is not null then '|' end||<value>` is only correct when `<value>` can never be null: a null FIRST element leaves the accumulator null, the second element is appended with no separator, and the list comes back one element short — every positional consumer is then off by one (a null element in the middle is harmless). Fix: `case when c.column_number>1 then '|' end` (or a counter) — identical for a non-null first element, so a safe drop-in. The API output's column-data-type row in `XXEN_REPORT.pkb` is built this way for exactly this reason (a number column with no registered format has a NULL `c.format`); its sibling accumulators (`l_api_column_headers`, `l_column_width`) are safe only because their values cannot be null — do not "fix" them (#50).

62. **Never put an XMLTABLE-based subquery inside a set-based DML predicate against a real table — the optimizer re-shreds the XML once per row of the target table.** An `in`/`exists` subquery reading `xmltable(... passing <clob/xmltype> ...)` gets unnested into a semi-join; because the optimizer has no cardinality for XMLTABLE (8168 rows by default, cubed across a three-level shred) it drives from the real table and pushes the predicate into the subquery view, so the entire shred re-executes for every target row. The statement looks set-based and its cost is `target_rows × cost_of_one_full_shred`.
    - Symptom: a `VIEW PUSHED PREDICATE VW_NSO_*` (or a `FILTER`) whose subtree contains `XMLTABLE EVALUATION`, on the inner side of a `NESTED LOOPS SEMI` whose outer side scans the DML target; wildly inflated E-Rows for a tiny XML is the tell.
    - Fix: drive a cursor loop from the XML ALONE (no table in the cursor) so it is shredded exactly once, and make the DML body a per-iteration statement keyed on an indexed column (one iteration per entity in the XML, so the loop is not the cost). `import_templates`' template parameter exclusion insert in `XXEN_REPORT.pkb` is the reference. Cost scales with the target table AND the xml, so a batch import or a bigger customer is far worse than the dev measurement — same family as #58.
    - A plain JOIN of xmltables to a table has the same trap: with a nested-loop order driven by the table, the xmltables are re-evaluated per table row (a 34 MB batch file: 0.8 s xml-first, over 10 minutes parameters-first). The dev instances pick the xml-first hash plan, so only a customer shows it. Pin every such statement with `leading(<xml aliases>)`, as `import_templates` does.
    - Testing caveat for xml round trips: `xxen_api.import_xml(<clob>)` does NOT strip CRs, while the real file path (`bin/import_xml` → FNDGFU → `xxen_report_ebs.import_xml_file_name` → `import_xml_file`) does, and `export_file_data` converts every `chr(10)` to `chr(13)||chr(10)` on the way out — feeding an `export_report` clob straight back into `import_xml` adds one `chr(13)` per line on each round trip. Round-trip tests go through a file and `bin/import_xml`.

65. **`decode(x,0,null,x)` returns VARCHAR2, not NUMBER — use `nullif(x,0)`.** Oracle types `decode` from its FIRST result, and a null first result converts the return value to varchar2, so the "blank out a zero" idiom silently turns a number column into text: the report column parses as `varchar2`, Excel writes it as a string, and the user cannot sum or chart it. `nullif(x,0)` is the exact equivalent (both treat NULL input as NULL) and keeps the native type.
    - Do NOT "fix" it with `to_number(decode(...))` — that round-trips number → varchar2 → number and is NLS-dependent. `nullif` is also shorter: `decode(a-b-c,0,null,a-b-c)` → `nullif(a-b-c,0)`.
    - The type leak compounds in an aggregate: `max(decode(x,0,null,x))` is a STRING max (`'9' > '10'`); `sum()` still works via implicit conversion but is NLS-dependent.
    - Detect with `regexp_like(sql_text,'decode\(([A-Za-z0-9_.-]+),0,null,\1\)')`.
    - Verify the swap by re-parsing, not by reading the diff: the affected columns must flip `varchar2` → `number` in `xxen_report_sql_columns` (the flip itself proves every operand was numeric), and the Excel output must write them as numeric cells (no `t="s"`). Identical on 11.2, so no ` 11i` twin is needed.

66. **`xxen_util.clob_replace` loops until nothing matches — never call it when the replacement contains the search text.** It repeats `replace_first_occurrence` while `dbms_lob.instr(result,search)>0`, so an insertion that keeps the searched text inside it (`<anchor>` → `<predicate> and <anchor>`) re-matches its own output and grows the CLOB until temp space is gone; the session shows one UPDATE on `write complete waits` with lob reads in the millions. For a single insertion use `xxen_util.replace_first_occurrence` after proving the text occurs once; `clob_replace` is for replacements that remove or transform the searched text. The trap is data-dependent (only when the character before the anchor makes the search re-match), so a script that passed hundreds of reports can still hang on one — same family as #56 (parsers validated on the whole population).

67. **A PL/SQL function inside a subquery's range or filter predicate is evaluated once per CANDIDATE ROW, not once per subquery execution — wrap it in `(select f(...) from dual)`.** The optimizer cannot prove a non-`deterministic` function is invariant, so a bound such as `between col and mrp_calendar.date_offset(outer.a,outer.b,outer.c,1)-1` lands in the table-access filter and runs for every row the index range returns, although its arguments are constant for that execution. The scalar-subquery form evaluates it once and caches it, for identical output.
    - The call count is the KEY RANGE's row count, not the result's, whenever the bound column is missing from the index (`mrp_forecast_updates.forecast_update_date` is not in `MRP_FORECAST_UPDATES_N1`): every row of the key is fetched and filtered.
    - Signature: ASH shows the top-level statement `ON CPU` with no `sql_plan_line_id` and there is no slow SQL to find; the cost sits in `v$sql` as a recursive cursor belonging to the called package with executions in the hundreds of thousands. Read those recursive cursors' `executions`, not the plan.
    - Do NOT add `deterministic` to someone else's function to get the same effect; and when counting the saving, remember a `select count(*)` wrapper discards the select list, so it measures neither the scalar subqueries nor their function calls.

68. **Never guess whether an input is an id or a display value - a routine is told which one it receives.** Trying `to_number(p_x)` as an id and falling back to a lookup by code, testing `regexp_like(p_x,'^[0-9]+$')`, or accepting `'Y'` and the translated `Yes` alike all misfire as soon as a code or name is numeric: a department code `5101` is taken as department id 5101. Numeric codes are common at customers (departments, lines, organizations, segment values, document numbers), while Vision data is mostly alphabetic, so such code passes every internal test.
    - Give each routine one input form. When the callers hold different forms, convert in the caller (an upload's server-side backstop resolves its ids to the display values the add-in sends, as `upload_std_op` does before calling `validate_std_op_excel_row`).
    - A reusable routine that must accept both takes an explicit indicator of what is passed (`'id'` or `'value'`, as `validate_val`'s `p_bind_column` in `XXEN_REPORT`) and never infers it from the content.
    - The rule is about inputs that are processed or validated. A display column may fall back to the raw code when no translation exists (`nvl(xxen_util.meaning(code,...),code)`): showing the code is better than a blank.

69. **Never give a `result_cache` function a high-cardinality key (code combination, segment value, row id) or have it read a table that transactions change; cache such results per session in a package collection, as Oracle's flex engine does for value security (`fnd_plsql_cache` in `FND_FLEX_SERVER`).** Each result takes at least one 1 KB block of the instance-wide cache, a committed DML on any table the function reads invalidates every result of the function (a new `gl_code_combinations` row flushes all cached code combination results), and once the cache is full every new result scans the LRU chain under the `Result Cache: RC Latch`, which makes a full cache far slower than no cache. Keep `result_cache` for small, stable key spaces such as setup lookups. Store a session cache entry only after its evaluation succeeds: a default stored first stays cached when the evaluation raises, and for security that means access granted.
    - Signature: ASH on the report or LOV SQL dominated by `latch free` (P2 = the `Result Cache: RC Latch` number in `v$latchname`) and `enq: RC - Result Cache: Contention`, or by CPU in the calling PL/SQL frame; `DBA Result Cache Statistics` shows Current Size equal to Maximum Size with `Delete Count Valid` rising as fast as `Create Count Success`; `DBA Result Cache Objects and Dependencies` lists the function with hundreds of thousands of results.
    - Oracle ignores a `/*+ result_cache */` hint on the top query block of an `insert ... select` without an error: put it into an inline view (`insert into t select v.* from (select /*+ result_cache */ ...) v`) and check the plan for a `RESULT CACHE` step. A query that reads `sysdate`, also through a view, is never cached.

71. **Never put a correlated subquery inside an `or` of a join filter - de-duplicate the row source instead.** A filter such as `(sales.org_id=ps.org_id or sales.org_id is null and not exists (select null from ra_salesreps_all rsa where sales.salesrep_id=rsa.salesrep_id and ps.org_id=rsa.org_id))` cannot be unnested, so the optimizer evaluates it as a FILTER above the later joins instead of at the row access: every driving row first joins all candidate rows (one `No Sales Credit` row per operating unit) through the following tables and is filtered afterwards - measured +50% buffer gets on AR Aging with identical output. Resolve the ambiguity where the rows come from, with an uncorrelated predicate the optimizer applies at the table access: `(select rsa.salesrep_id, rsa.org_id from ra_salesreps_all rsa where rsa.org_id is not null union all select rsa.salesrep_id, hou.organization_id from ra_salesreps_all rsa, hr_operating_units hou where rsa.org_id is null and (rsa.salesrep_id,hou.organization_id) not in (select rsa2.salesrep_id, rsa2.org_id from ra_salesreps_all rsa2 where rsa2.org_id is not null)) sales` and join on `nvl(sales.org_id,ps.org_id)=ps.org_id`: the row without an operating unit stands in only for the operating units that have no row of their own, so dropping it outright would lose the transactions of those operating units. The `nvl` is redundant for the result but not for the plan: with a plain `sales.org_id=ps.org_id` the optimizer pushes the join into the `union all` view (`UNION ALL PUSHED PREDICATE`), joins the tables keyed on the view's other columns (`jtf_rs_resource_extns_vl` on `resource_id`) before it as a `MERGE JOIN CARTESIAN`, and AR Aging went from 3 seconds to 4 minutes (163 thousand to 396 million buffer gets) with identical output. Detect with `dbms_xplan.display_cursor`: a predicate of the join alias attached to a FILTER or MERGE JOIN CARTESIAN above the join, rather than to the table access. Same family as #67 (work the optimizer cannot place where it is cheap).

73. **Never hand a session temporary table's LOB locator into an autonomous transaction: copy the value into a session temporary LOB in the caller's transaction first (`dbms_lob.createtemporary` plus `dbms_lob.append`) and pass that.** With `temp_undo_enabled=true` (12c and later, default false; a DBA setting, and forced on an Active Data Guard standby) the autonomous transaction raises `ORA-22922: nonexistent LOB value` when it reads a temporary table row's LOB written in the caller's open transaction; the exact precondition varies by 19c patch level (every read on some, only after an earlier autonomous read and a commit on others). Only the raw column locator fails: an expression such as `nvl(to_clob(x.id),x.value)` passes because it materializes a temporary LOB, which is why a report whose parameters all bind the id never shows it. `insert_run_param_values` in `XXEN_REPORT` is the reference.
    - Signature: `FRM-40735: WHEN-BUTTON-PRESSED trigger raised unhandled exception ORA-22922` on Run for a report with a parameter bound by value (`Id or Value` = Value), and a `xxen_report_runs` row without `request_id` holding the parameter rows saved before the failing one. The customer's database runs with temp undo on; only the 12c+ database reproduces it, never an 11.2 one.

74. **A comparison with `substr` past the end of a string is null, and `if`, `exit when` and `while` all take a null condition as not met.** `exit when substr(p_text,p_position,1)<>'^'` never ends the loop at the end of the text, and `if substr(p_text,p_position,1)<>'(' then` skips its branch there. Give the operand a value: `nvl(substr(p_text,p_position,1),' ')<>'^'`. A `not in` list behaves the same way. Signature of the loop: a session on CPU in one PL/SQL frame with flat memory and no SQL to find.

75. **Apply a `regexp_*` function to a CLOB column in an uncorrelated inline view that first turns the value into a `varchar2` (`to_char(<clob>)` for a value under 4000 bytes), marked `/*+ no_merge */`, never in a correlated subquery.** The optimizer moves such an expression into the innermost probe, where `regexp_substr(<clob>,...)` runs once per candidate row and builds a temporary LOB each time, so a list of values that parses a few small LOV queries reads gigabytes. Test the extracted values with a correlated `not exists`, not a two-column `(a,b) not in`, which ran ten times slower on an 11.2 database. Signature: `direct path read` on the session and gigabytes of physical reads for a query over small in-row LOBs; time such a query on an instance holding the whole report library.

76. **Never assign to a field of a cursor `for` loop record (`c.xml:=...`): Oracle AI Database 26ai (23.26) rejects it with `PLS-00363: expression 'C.XML' cannot be used as an assignment target` and the whole package body fails to compile, while 11.2.0.4 and 19c accept it, wrapped or not, so no development instance shows it.** Compute the value in the cursor's own SQL (a `case` over the alternatives) or copy it into a local variable. A body that fails this way at install leaves every caller with `ORA-04063`.

77. **Convert a number or a date with `to_char` before joining it to a CLOB with `||` in PL/SQL (`l_clob:=l_clob||to_char(l_count)`).** For `<clob>||<number>` and `<clob>||<date>` PL/SQL converts the CLOB to a `varchar2` first, which raises `ORA-06502: PL/SQL: numeric or value error` once the CLOB holds more than 32,767 characters; a shorter one works, so a test on little data passes. A `varchar2` operand keeps the CLOB as it is.
