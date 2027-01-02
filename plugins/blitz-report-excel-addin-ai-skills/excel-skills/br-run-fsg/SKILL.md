---
name: br-run-fsg
description: Build, refresh, read and drill Oracle EBS financial statements in Excel with Blitz FSG through the Blitz Report add-in - income statement, balance sheet, trial balance, account balances by period, actual vs budget - and explain a number by drilling it to account balances, journal lines and subledger transactions, then on to the invoices, purchase orders or payments behind them. Use when the user asks for a financial statement, P&L, balance sheet, a GL or account balance for a period ("what was cash at the end of December"), or to explain, drill, trace or tie out a balance. Read-only - never writes to Oracle EBS.
---

# Financial statements in Excel (br-run-fsg)

**Editions:** Oracle EBS and Oracle Fusion. Not a standalone database, which has no general ledger: there, say so and stop. Responsibilities exist on Oracle EBS only; on Oracle Fusion pass none.

A Blitz FSG statement is an ordinary worksheet whose cells hold balance formulas the Blitz
Report add-in calculates from Oracle General Ledger. You write the statement (labels, account
rows, balance formulas, totals); the add-in's `br_fsg_*` worksheet functions give you the ledger's
structure and lists, make the sheet a statement, refresh it and drill a balance. They are Excel
functions you write into a cell - never tools or connectors. `#BLITZ_NOT_CONNECTED` = ask the user
to connect on the Blitz Report ribbon; `#NAME?` = the add-in is not loaded.

**Read `references/fsg-mechanics.md` before your first statement** (functions, balance formula
arguments, segment syntax, statuses). Recipes for common statements: `references/statement-recipes.md`.
Drilling, analysing drilled lines and running detail reports: `references/drill-and-detail.md`.
An IFRS 18 statement of profit or loss (its categories, operating profit and IFRS 18 notes) is the
**br-ifrs18-statements** skill.

## Workflow summary

1. **Ledger.** When the user names a ledger, go straight to its profile (step 2). List the ledgers
   on a helper sheet `blitz_` with `=br_fsg_ledgers_external()` only when none is named or the
   profile answers `#BLITZ_LEDGER_NOT_FOUND`; if several fit, ask.
2. **Ledger profile, in one operation with the lookups.** `=br_fsg_ledger_external("<Ledger>")` -
   functional currency, latest open period, the segments in display order with the balance formula
   argument each goes into, and the ready balance formula pattern. Write it on `blitz_` together
   with the lookups you can already name - the period the user named
   (`=br_fsg_values_external("<Ledger>","Period","<period>")`), a segment the request names - each
   in its own column so the lists cannot overlap, and read them all in the same operation. Segment
   values: `=br_fsg_values_external("<Ledger>","<Segment>","<search>")`.
3. **Statement sheet.** `=br_fsg_new_statement_external("<Ledger>","<Sheet name>")` - a new sheet,
   or the user's own sheet claimed as it is. Write the formula and read its return in the SAME
   operation; in the next one replace that cell with plain text and read `=_blitz_run_status`
   together - it normally reads `DONE: sheet '<name>' ...` by then. A workbook that already holds
   the user's statement needs no new sheet.
4. **Write the statement** on that sheet, in as few operations as you can: criteria cells (period
   with its list of values, amount type, currency...), one row per account or parent value, balance
   formulas from the pattern referencing those cells, descriptions, totals - per the recipes.
   Nothing is calculated yet: cells show `(pending)`.
5. **Refresh.** `=br_fsg_refresh_external("<Sheet name>")` (the same two operations): the status
   reads `DONE: <n> value(s) refreshed` and names any cell still without an answer; fix those cells
   and refresh again.
6. **Read and answer** from the cells. Never compute a balance yourself or invent one. End the
   answer with two short lines: *Source* - ledger, period, currency, amount type, actual or budget,
   and the statement sheet; *Not verified* - a cell without an answer, a total you did not tie to a
   second figure, a cause you inferred without drilling. Write `nothing open` only when none applies.
7. **Explain a number** on request: `=br_fsg_drill_external("<cell>","Journals","<Sheet name>")`
   puts the journal lines behind it on a new sheet; drill on to the subledger, and from there to the
   documents: follow the links the drill sheet carries where the site defined them, else run a
   detailed Blitz Report of those transactions - both per `references/drill-and-detail.md`.

## Core rules

- One action at a time (statement, refresh, drill): wait for `DONE:` or `ERROR:` before the next.
  Read `_blitz_run_status` in the operation that replaces the action formula with text - an action
  takes seconds - and again, one check per turn, only while it reads `RUNNING:`; never re-enter an
  action formula to check on it. A status read before your own trigger is stale - ignore it.
- Every argument of a balance, period or description formula is a quoted literal or a plain cell
  reference - never an expression. Segment values are text: quote them (`"01"`, never `01`) and
  give a cell holding one the Text format before writing it. A literal period such as `Dec-12`
  goes into a Text-format cell, or Excel turns it into a date; a FORMULA never goes into a
  Text-format cell.
- Ask before writing over cells the user already has; build into empty cells or a new sheet.
- Keep `blitz_` for helper formulas and never activate it. If an earlier run left it hidden, make
  it visible again before you read from it; when done, clear it and hide it. Never delete a sheet:
  a deletion by the assistant can crash Excel. The statement and drill sheets are the user's
  deliverables.
- Talk about ledgers, periods, accounts, balances and journals in the user's terms - never name
  the add-in's functions, `blitz_` or the status name.
- Read-only: this skill never posts or changes anything in Oracle EBS.
