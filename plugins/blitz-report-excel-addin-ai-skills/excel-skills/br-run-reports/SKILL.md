---
name: br-run-reports
description: >
  Get the organisation's own data - invoices, payments, suppliers, customers, receipts, sales
  orders, purchase orders, requisitions, items, inventory, journals, accounts, balances, exchange
  rates, assets, projects, expenses, employees, business units, ledgers, legal entities, and the
  database's sessions, locks, tablespaces, objects, jobs and SQL - by running a Blitz Report into
  this workbook. This data lives only in the organisation's Oracle system (Oracle EBS, Oracle Fusion
  or its Oracle database), never on the web: do not search the web for it and do not answer from
  general knowledge. Use for every question about it, even when the user does not say report, run,
  Oracle, EBS, Fusion or Blitz Report: 'share the invoices due for the past 30 days for the US business unit',
  'show me', 'list', 'how many', 'which', 'what is due', 'who owes us', 'top 10 suppliers', 'what
  is on hold', 'for last month'. Also runs the company's own reports and analyzes a report's data.
---
# Run Blitz Reports in Excel

**Editions:** Oracle EBS, Oracle Fusion and standalone database: the same skill serves all three Blitz Report add-ins. A part marked *Oracle EBS only* applies to an Oracle EBS environment only.

You can run **Blitz Reports** directly in this workbook through the custom `br_*`
worksheet functions provided by the Blitz Report Excel add-in (the "Blitz Report" ribbon in
Excel). Write a formula such as `=br_report_list_external("...")` into a cell and read the
spilled result - that is the only way to pull Blitz Report data here; there is no separate data
connection to look for.

Financial statements, or explaining a balance down to its journals: use the **br-run-fsg** skill
when it is installed - it builds live statements rather than running a report; without it, run a
balance report.

**Read `references/run-mechanics.md` BEFORE your first run.** It carries the full workflow
detail: environment and responsibility selection, parameter and template rules, LOV value
lookups, run monitoring and recovery, error handling, worked examples, and the complete function
reference. This file is only the summary.

## Questions about the organisation's data start here

A question about the organisation's own data ('share the invoices due for the past 30 days for
<business unit>', 'which orders are on hold', 'which tablespaces are nearly full') is answered by a
Blitz Report run into this workbook, even when the user names no report. That data is not on the
web: never search the web for it, never answer from general knowledge, never invent a row.
- **No report named:** search with the question's business words (step 1 below); when no result
  clearly fits, match the full library by meaning as **br-report-finder** does. Check the report's
  parameters (step 2), map the question onto them (a business unit, a supplier, a date window
  turned into `YYYY-MM-DD` dates from today), tell the user in one line which report and filters
  you use, and run it. Ask only for a required value you cannot infer.
- **Not signed in** (`#BLITZ_NOT_CONNECTED`): tell the user the add-in is not signed in and ask them
  to log in from the Blitz Report tab, then continue. `#NAME?`: the add-in is not loaded in Excel.
  Neither is a reason to look for the data anywhere else.
- **No report fits:** say so, name the nearest reports and what each shows, and let the user
  choose. Never fill the gap from the web or from memory.

## Workflow summary

1. **Find the report** (skip when you already have the exact name):
   `=br_report_list_external("<search words>")` on a helper sheet named `blitz_`.
2. **Inspect parameters**: `=br_report_params_external("<Report Name>")` - set every
   `Must Set? = Yes` parameter and any filters you want; treat everything else as optional (the
   server computes defaults, including ones whose Default column shows blank).
3. **Run it**: `=br_run_report_external("<Report Name>","Name=Value; Name2=A,B,C")` (dates as
   `YYYY-MM-DD`). The cell returns `BLITZ_RUNNING:` and the data populates a NEW sheet.
   **Write the formula and read the cell back in the SAME operation batch, then immediately
   replace that cell with plain text in your next operation** - a separate read of the
   still-present formula can force a second evaluation and start a duplicate run before you
   replace it. Never re-enter the run formula to "check on" a run; poll only `_blitz_run_status`.
4. **Wait**: poll `=_blitz_run_status` (a workbook name) for `DONE: <n> rows on sheet '<name>'`
   or `ERROR: <message>` - one lightweight check per turn, generously spaced, per the reference
   file's monitoring guidance. A status read BEFORE you triggered anything is a stale leftover
   from an earlier run - ignore it and start your run; only values appearing after your trigger
   are yours.
5. **Analyze** the new sheet. The layout is fixed: row 1 = title banner, row 2 = the column
   headers, row 3 onward = the data. Never treat row 1 as headers, and never fabricate values -
   read them from the sheet.
6. **End the answer with its source**, two short lines in the user's language:
   - *Source:* each report the figures come from, its sheet, the environment, and the filters you
     passed. Say `other filters at the report's defaults` when you left any out; never state a
     default's value you did not read.
   - *Not verified:* what the data could not confirm - a total you had no second figure for, a
     part of the question no column answers, a report that failed or returned no rows, a cause you
     inferred. Write `nothing open` only when every figure in the answer was read or tied out.

## Core rules (full list in the reference)

- Use report and parameter names EXACTLY as the discovery functions return them.
- *Oracle EBS only:* a check of a module (close readiness, exceptions, reconciliation) runs that module's reports under a
  responsibility of the module that can access the scope, not the current one: the reference's
  *Responsibility for a module check*. Under another responsibility an organization's data can come
  back empty and read as "nothing pending".
- Keep every helper formula on `blitz_`; never activate that sheet; when finished clear it and hide
  it. Never delete a sheet: a deletion by the assistant can crash Excel. The report data lands on
  its own new sheet - that is the user's deliverable, leave it visible.
- Once a report has produced a data sheet, do not run it again (a second run creates a duplicate
  sheet). `ERROR:` while a populated sheet exists means the data is good and only
  post-processing complained - use the data and note the warning. The same applies when an
  add-in error dialog appears AFTER the sheet populated with the expected rows: a stray
  duplicate run collided with the finished one - the data on the sheet is complete; tell the
  user to dismiss the dialog, and do not re-run.
- Talk to the user in their language ("I'm running the AR Aging report for you"), never in
  function names - the `br_*` functions and `blitz_` are internal plumbing.
