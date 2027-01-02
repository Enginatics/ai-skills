# Value fidelity gate

A converted report is delivered only when it is proven to print what the original prints, for the same data and parameters. Parsing, running, returning rows, matching parameters and matching headings are necessary and prove none of this. The customer's UAT is not the comparison: every defect it finds costs a round.

The gate applies to the first delivery and to every correction. Record each result in the Proof column of the report's field inventory.

## Inputs

- The field inventory, `field_inventory.py <program folder>`, with every row's Blitz expression filled in.
- The Blitz report imported on the conversion instance.
- The customer's reference output: one ERP output of the original program with its parameters (step 1 of the skill). An earlier Blitz output is never a reference.

## Checks

1. **Inventory complete.** Every printed field (section 1), formula (2), row-control item (3) and package output element (5) has a Blitz expression or implementation. The only other acceptable entry is a reason the item never reaches the output, citing the source: a formula the layout does not print, a trigger that returns TRUE for every value the program's parameters allow. An empty cell is an open defect.
2. **Formula port.** The original's formula functions and per-row package code, ported as static PL/SQL with their binds as arguments, run on every row of the Blitz SQL and are compared with the Blitz columns: 0 differences on every column (skeleton A). Where the instance has no data for a path, feed identical stand-in rows to both sides (skeleton D).
3. **Reference output.** Checked against the customer's ERP output:
   - The parsed columns match its columns, order and headings, apart from the rendering limits in the rules.
   - Every relation the file lets you recompute holds on every row: totals equal their components, FC equals IC times rate, ages equal as-of minus due date, bucket sums equal outstanding.
   - Row grain matches: one row per what the ERP prints one row for, with the same row order.
4. **Old against new** (a correction of a delivered report): every column the change does not intend to alter has 0 differences, rows joined on the report's key, and `minus` both ways on the key set (skeleton B). A performance rewrite that replaces correlated sub-queries with aggregates is also checked sub-query by sub-query: each aggregate's key must equal the sub-query's correlation, outer-join `(+)` predicates included, because the instance may hold no row that exercises the difference (an adjustment on an invoice with several instalments).
5. **Full-fetch cost.** Fetch every output column of old and new over the same window, twice, and report elapsed seconds and buffer gets per row from the second run (skeleton C). A `count(*)` is not a measurement, because Oracle prunes the columns it does not reference. A new column that multiplies the cost is tuned before delivery. Fill a stand-in for a customer table to a realistic volume (several hundred thousand rows) before you measure or read the plan: a view on a nearly empty table that is evaluated once per row costs nothing there, and scans the whole table per row at the customer. Read `Starts` and `Buffers` per plan line (`statistics_level=all`, `dbms_xplan.display_cursor(...,'ALLSTATS LAST')`) with test rows that reach the join. A table without a usable index is read once per run with `no_push_pred(<view>) use_hash(<view>)` in the query block that joins the view.
6. **Independent audit** before the first delivery: a second agent, given only the original's files and the Blitz XML, lists every item and its verdict (`fidelity-audit-prompt.md`). Every DIFFERENT or MISSING is fixed or answered from the source before the file goes out.

## Edge behaviour the original prints

Reproduce these exactly. They are where conversions silently diverge.

- **Single-row lookup** (`select ... into` in a formula): 0 or 2+ rows prints what the exception handler returns, usually blank or 0. Write it as `case when count(*)=1 then max(x) end`. When the handler does not reset the variable, PL/SQL leaves an undefined value that is in practice the first fetched row. Measure the shape on the instance before choosing: kept for a group-by and a unique-key join and in the local of an RDF `into` that mixes a local and a bind placeholder, not kept for an `in` list or a plain join into locals only. Find lines that really reach the path, restricted as the original's secured views are, and compare those.
- **RDF placeholders persist across records:** a bind placeholder (`:CP_X`) that a failing `select into` (no row, or several) does not assign keeps the PREVIOUS record's value, not the first fetched row; so does one a formula leaves unassigned on a path. Model it with `last_value(<value> ignore nulls) over (<the report's order>)` over a per-row value that is null where the original assigns nothing.
- **`rownum=1` lookups without `order by`** return the first row of the plan. Measure candidate orders against the original lookup on the instance (the driving table's storage order, then the joined index's order often reproduces it, an id order or `min()` often does not) and say in the notes that the original is plan-dependent there.
- **A cursor `group by` with a column the inner `select into` does not filter on** multiplies the inner sum by the number of that column's groups (null counts as one): `count(distinct x)+max(case when x is null then 1 else 0 end)`.
- **Declared widths:** a `varchar2(n)` placeholder or variable overflows into its handler, so the value prints blank. `number(p,s)` rounds.
- **Null defaults:** `nvl` defaults in the code (`'NA'`, `0`, `'No'`) and the RDF column's `valueIfNull`.
- **Dates:** a date the original prints as text in a fixed mask stays text in that mask. A date it prints as a date stays a date, without time where the original truncates.
- **Row order:** the query's `order by`, else the group break order.
- **Row grain:** group and break keys, and the `union` key, which is the whole select list including ids and rowids the layout never prints. In a query assembled from lexicals, set operators apply left to right, so a `union` inside a later lexical de-duplicates every branch before it; resolve the lexicals (AfterPForm functions returning constant text) before counting set operators, as `field_inventory.py` and `classify_probe.py` read only the data model.
- **Row order without `order by`** (a union whose `order by` is commented out) follows the plan; the testable invariant is the branch order, and the original's own noise level comes from running it under another plan, not twice under the same one.
- **Per-row numbering and running totals** the layout prints: `row_number()` and analytic `sum()` over the report's order.
- **Report modes:** a summary option, sections switched by a parameter, and a group filter that suppresses a whole section each print what the original prints.
- **Header values** printed once (legal entity, customer on a ledger) become a column on every row.
- **Empty and odd parameter values:** with an empty parameter `col=nvl(:p,col)` drops the rows whose column is null; a value equal to the original's `nvl()` stand-in also matches the empty rows; an upper-case-only value set upper-cases free text. Each is a test case of the proof, not only the filled, ordinary value.
- **Whether the test reached the code:** count the rows that took each path before trusting 0 differences. Two zero-row runs match, and data that never takes a branch proves nothing about it (an instance's plan whose shipments never matched left the claiming function unused: 0 claimed rows, 2,636 rows compared). Build stand-in rows for each path and feed them to both sides. Compare under a responsibility the report is assigned to, since secured views return nothing under System Administrator.
- **A position difference is a defect until the rows are shown equal on every sort key.** Resolve a positional `order by` (`ORDER BY 1,2,19,20,4,11`, common on a `union`) against the query's own select list and print each key's value for the rows that changed places; an original that prints the same order on every run proves nothing about a tie. A miscounted position dropped a key (ship-to organization) and its swapped rows were first taken for an undetermined tie.
- **An original that differs from itself:** when it takes rows in an order nothing fixes (no `order by`, a heap table refilled per run), run the original several times, alternating with the conversion, and compare every pair. The original against itself is the noise level, and only a difference above it is a defect. Assume neither way: a difference that looked like that noise was caused by a correction, and it showed only because the original matched itself on the same data. Compare by position as well as by value, so a reordered output cannot read as changed values.
- **What the layout actually reads:** Oracle Reports writes a column under its XML tag, which can differ from the column name, and an RTF field whose name matches no tag prints blank. When the source cannot settle what the original prints, run it: the data template and RTF through the BI Publisher engine on the instance, or the package's own procedure into its session temp table and roll back.

## Skeletons

Upload the Blitz SQL as a file and read it into a clob from the `TMP` directory. Resolve the anchors as a run would: replace each `n=n` with its predicates, and each `:bind` with a literal. Keep `dbms_output` lines under 255 bytes. A script that pastes a data-model query verbatim into SQLcl or SQL*Plus needs `set sqlblanklines on`: a blank line otherwise ends the statement (`ORA-00907` at its last line). A check is only proof when it returns rows: choose filter and security values that exist in the test data, and count the non-zero values per column so a measure that is zero on both sides is visible.

**A. Formula port**, one function per ported formula, compared per row:

```sql
set serveroutput on size 1000000
declare
l_sql clob:=<fread('p_new.sql')>;
l_cur sys_refcursor;
r_invoice_id number;
r_blitz_col varchar2(4000);
l_diff pls_integer:=0;
l_rows pls_integer:=0;
--the original's formula, its binds as parameters, its select into and handler unchanged
function cf_x(p_invoice_id number) return varchar2 is
l_v varchar2(240);
begin
  select ... into l_v from ... where ...=p_invoice_id;
  return l_v;
exception when others then
  return null;
end;
begin
  open l_cur for 'select x.invoice_id, x."Heading" from ('||l_sql||') x';
  loop
    fetch l_cur into r_invoice_id, r_blitz_col;
    exit when l_cur%notfound;
    l_rows:=l_rows+1;
    if nvl(r_blitz_col,'<null>')<>nvl(cf_x(r_invoice_id),'<null>') then
      l_diff:=l_diff+1;
      if l_diff<=3 then
        dbms_output.put_line('DIFF '||r_invoice_id||' blitz ['||r_blitz_col||'] original ['||cf_x(r_invoice_id)||']');
      end if;
    end if;
  end loop;
  dbms_output.put_line('rows '||l_rows||', Heading differences '||l_diff);
end;
/
```

Carry a key column (`invoice_id`) through the Blitz SQL for the harness only when the output does not already have one, and drop it from the delivered report.

**B. Old against new**, per-column difference counts on joined rows:

```sql
select
count(*) joined,
sum(decode(o.col1,n.col1,0,1)) col1,
sum(decode(o.col2,n.col2,0,1)) col2
from
(<old sql>) o,
(<new sql>) n
where
o.key=n.key
```

`decode` treats two nulls as equal. Run `select key from (<old>) minus select key from (<new>)` and the reverse, which must both be empty unless the change intends to add or remove rows.

**C. Full fetch.** Parse with `dbms_sql`, `describe_columns3`, define every column as `varchar2(4000)` (a date and number column converts), fetch every row, and read `session logical reads` from `v$mystat` before and after. Elapsed time comes from `dbms_utility.get_time`. Run old and new alternately, twice each, and report the second run.

**D. Stand-in data**, for a table the instance has no rows for, such as India Localization tax lines or the customer's own tables. Replace the table with the same inline view in both the ported original and the Blitz SQL:

```sql
(
select 101 invoice_id, 'TDS/CM/1' dm_invoice_num from dual union all
select 102, 'TDS/CM/1' from dual union all
select 103, 'TDS/CM/2' from dual
) jati
```

Cover no match, one match, two or more matches with different values, a value in another operating unit, and a boundary such as the length limit or an invalid date. 0 differences on every case.
