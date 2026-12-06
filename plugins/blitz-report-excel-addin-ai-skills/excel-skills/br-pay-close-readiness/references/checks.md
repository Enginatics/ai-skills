# br-pay-close-readiness — check formulas and scorecard layout

Every figure on the scorecard is an Excel formula on the report sheets, never a value computed
outside the workbook: Copilot in Excel works with formulas only, and the scorecard then follows a
re-run of the reports.

## Notation
`<P:Column>` is the data range of a column on a report sheet: from row 2 to the sheet's last data
row, located by its heading in row 1 (never by position, since a template or a later version can
move a column). Sheets: **P** `PAY Payroll Process Summary`, **T** `PAY Hire to Retire Tracker`,
**R** `PAY Payroll to GL Reconciliation` (sheet name cut at 31 characters), **B**
`PAY Batch Element Entry`, **A** `PER Employee Assignments`.

A report without rows leaves only its heading row: every formula below then returns 0.

Put the stage action types of CONFIG on the scorecard as a small table (stage in one column, action
type in the next, one row per action type) and name the ranges in the formulas from it:
`<types>` = all action types of the five stages, `<run>`, `<prepay>`, `<payment>`, `<costing>`,
`<transfer>` = the action types of one stage. Editing that table then changes the scoring.

## Checks
| # | Count | Amount |
|---|---|---|
| 1 | `=SUMPRODUCT((<P:Action Status><>"Complete")*(<P:Action Status><>"")*ISNUMBER(MATCH(<P:Action Type>,<types>,0)))` | |
| 2 | `=SUM(SUMIFS(<P:In Error>,<P:Action Type>,<types>))+SUM(SUMIFS(<P:Marked For Retry>,<P:Action Type>,<types>))+SUM(SUMIFS(<P:Unprocessed>,<P:Action Type>,<types>))` | |
| 3 | the number of `Missing` cells in the stage grid below: `=COUNTIF(<grid>,"Missing")` | |
| 4 | `=SUMPRODUCT(--(<T:Missed Run Date><>""))` | |
| 5 | `=SUMPRODUCT(--(<T:Unpaid Prepayment Date><>""))` | `=SUM(<T:Unpaid Amount>)` |
| 6 | `=SUMPRODUCT((<R:Status><>"Reconciled")*(<R:Status><>"Nothing to transfer")*(<R:Status><>"Unposted")*(<R:Status><>""))` | costed debit on those accounts: `=SUMPRODUCT((<R:Status><>"Reconciled")*(<R:Status><>"Nothing to transfer")*(<R:Status><>"Unposted")*(<R:Status><>""),<R:Costed Debit>)` |
| 7 | `=COUNTIF(<R:Status>,"Unposted")` | `=SUMIFS(<R:Journal Debit>,<R:Status>,"Unposted")` |
| 8 | `=SUMPRODUCT(--(<T:Run After Termination><>""))` | |
| 9 | `=SUMPRODUCT(--(<T:Retro Pending Date><>""))` | |
| 10 | `=IFERROR(ROWS(UNIQUE(FILTER(<B:Batch Name>,(<B:Batch Status><>"Transfer")*(<B:Batch Name><>"")))),0)` batches | lines: `=SUMPRODUCT((<B:Batch Status><>"Transfer")*(<B:Batch Name><>""))` |
| 11 | `=IFERROR(ROWS(UNIQUE(FILTER(HSTACK(<A:Employee Number>,<A:Assignment Number>),(<A:Total Proportion Percent><>"")*(<A:Total Proportion Percent><>100)))),0)` assignments | |
| 12 | `=SUMPRODUCT(--(<R:Suspense Account><>""))` | `=SUMPRODUCT(--(<R:Suspense Account><>""),<R:Costed Debit>)-SUMPRODUCT(--(<R:Suspense Account><>""),<R:Costed Credit>)` |

A blank cell compares as an empty string, so `<>""` is the test for "filled" on date and text
columns alike. Never test a date column with `>0` alone: a text cell ranks above every number.

The reconciliation's difference columns (`Not Transferred`, `Not In Journals`, `Unposted`) are net
amounts per account, debit less credit, so they add up to zero over the accounts of a balanced
payroll run: never total them for an amount. Check 6 therefore totals the costed debits of the
accounts that are not reconciled, and the amount cells pass the amount column to `SUMPRODUCT` as an
argument of its own, which counts a blank cell as zero.

The assignments sheet has one row per cost allocation, so check 11 counts each assignment once. A
blank `Total Proportion Percent` is an assignment without assignment costing: its cost takes the
account of the organization, the element link or the payroll, which is no finding, and where none
of them gives an account the cost shows under check 12.

Check 2 counts assignment actions, check 4 and 5 count employees' periods of service: an employee
can appear under both, so the blocking-items list names the check with each figure and the
scorecard shows no grand total of blocked employees.

## Stage grid (check 3)
One row per payroll that has a process in the period, one column per stage:

- payrolls, spilled from the first grid row: `=SORT(UNIQUE(FILTER(<P:Payroll>,<P:Payroll><>"")))`
- completed processes of a stage for the payroll in `$A7`:
  `=SUM(COUNTIFS(<P:Payroll>,$A7,<P:Action Status>,"Complete",<P:Action Type>,<run>))`
- the Costing column adds the costing processes run without a payroll, for a consolidation set:
  `+COUNTIFS(<P:Payroll>,"",<P:Action Status>,"Complete",<P:Action Type>,"Costing")`
- shown value of a Pre-payments, Payment or Costing cell: the count, or `Missing` when the payroll's
  Run count is above zero and the stage count is zero: `=IF(AND(<run cell>>0,<count>=0),"Missing",<count>)`
- **Transfer** is one cell for the business group, not a column per payroll, because a transfer
  takes every costing of its consolidation set and dates:
  `=IF(AND(SUM(COUNTIFS(<P:Action Status>,"Complete",<P:Action Type>,<costing>))>0,SUM(COUNTIFS(<P:Action Status>,"Complete",<P:Action Type>,<transfer>))=0),"Missing",SUM(COUNTIFS(<P:Action Status>,"Complete",<P:Action Type>,<transfer>)))`

A count of one against several runs is not a finding: one pre-payments, costing or transfer process
can take several runs. Whether each run was costed and each cost transferred is what check 6 reads
from the reconciliation.

Write the grid's formulas row by row for the spilled payroll list (no multi-row copy of a formula
block), or as one `BYROW` formula per stage column over the spill.

## Scorecard layout (`Payroll Close Readiness`, new sheet at position 0)
Cells that share a format sit next to each other, one write per block:

1. **Banner** (rows 1 to 3): RAG status, business group, period, payroll or `All payrolls`, the
   number of Run processes, and the cost in GL: costed `=SUM(<R:Costed Debit>)` against journals
   `=SUM(<R:Journal Debit>)`.
2. **Stage grid** (from row 6): payroll, Run, Pre-payments, Payment, Costing; the Transfer cell
   under it.
3. **Checks**: one row per check of CONFIG with number, check, class, count, amount, remediation.
   RAG cell: `=IF(<runs>=0,"Not assessed",IF(SUM(<blocker counts>)>0,"Red",IF(SUM(<review counts>)>0,"Amber","Green")))`.
4. **Blocking items**: for each check above zero, its rows from the report sheet, the largest first
   where the check has an amount, as a `FILTER` spill limited with `TAKE` to 20 rows, with the sheet
   name to open for the rest:
   - check 1: payroll, action type, action status, effective date, first message
   - check 4, 5, 8, 9: employee number, employee name, payroll and the check's date and amount column
   - check 6, 7, 12: `Ledger`, `Payroll`, `Payroll Run Date`, `Gl Account`, `Status`, `Costed Debit`,
     `Costed Credit`, `Not Transferred`, `Not In Journals`, `Unposted`, `Journal Name`
5. **Stage action types**: the CONFIG table the formulas read, to the right of the checks.

Amount cells `#,##0.00`, date cells as dates, headings bold, columns wide enough that nothing shows
`######`. Never apply the text format to a formula cell.
