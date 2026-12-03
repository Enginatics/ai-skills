---
name: br-ifrs18-statements
description: Build an IFRS 18 statement of profit or loss from Oracle EBS General Ledger balances with Blitz FSG in Excel - map every income and expense account to the IFRS 18 categories (operating, investing, financing, income taxes, discontinued operations) for the accountant to confirm, present operating profit and profit before financing and income taxes with the restated comparative period, and add the expenses-by-nature note, the management-defined performance measure reconciliation and the first-year bridge from the IAS 1 layout. Use for IFRS 18 (also AASB 18 and HKFRS 18), the new income statement format, IFRS 18 transition, restating comparatives, operating profit under IFRS 18 or management performance measures. Read-only - never writes to Oracle EBS.
---

# IFRS 18 statement of profit or loss (br-ifrs18-statements)

Every balance, refresh and drill runs through the **br-run-fsg** skill: read its
`references/fsg-mechanics.md` before writing any balance formula. The IFRS 18 rules behind each
proposal: `references/ifrs18-rules.md`. Sheets, formulas and checks: `references/workbook-layout.md`.

The skill builds the statement and proves it complete; it does not make the IFRS 18 judgements.
Each account's category and line is a proposal with its reason until the accountant confirms it,
and whether the statement complies with IFRS 18 is the accountant's and the auditor's decision.

## Op 0 — One question message, up front
Skip what the request already answers, take the default for the rest and name it in the reply. A
workbook that already holds the `IFRS 18 Mapping` sheet is not rebuilt: a new period is Op 6,
explaining a line is Op 7. Otherwise ask in ONE message, with the default for each:
- **Ledger**, and the entity: one balancing segment value, or the whole ledger (default).
- **Period**: the year-end period, year to date (default), or an interim period (year to date, or
  quarter to date for the quarter). The comparative is the same period of the prior year.
- **Operating expenses**: by nature (default), by function, or mixed. By function: does the
  function come from the accounts (cost of sales accounts, selling expense accounts) or from a
  segment such as Department (name it)?
- **Main business activity**: none of the special ones (default), investing in assets (investment
  entity, insurer, property investor) or providing finance to customers (bank, finance company).
  The special ones change the classification (rules).
- **Starting mapping**: propose one from the accounts (default), the user's own mapping (sheet and
  columns), or GL parent values that already stand for the lines (name them).
- **Optional parts**: the management-defined performance measures (each measure's name and how the
  company defines it) and the first-year bridge from the current layout (the sheet holding the
  IAS 1 statement, or the published figures). The expenses-by-nature note is built whenever an
  operating line is by function.

## Op 1 — The mapping sheet and its control totals
Ledger profile and period check through br-run-fsg, together with the check that the server offers
account types (layout). Make the sheet `IFRS 18 Mapping` a statement of the ledger, write the
criteria block and the control totals (revenue and expense accounts,
current and comparative) in ONE operation and refresh. Continue only on `DONE` with no cell left
without an answer. Read the comparative period back: it must be the same period of the prior year
(a calendar with 13 regular periods needs `-13`).

## Op 2 — Find every income and expense account
Drill the two revenue control cells together to `Balances`, then the two expense control cells
together: two drills, one at a time. On `blitz_`, list the distinct accounts of each drill sheet
with their descriptions (and the function segment value, when the function comes from a segment),
leaving out blank values (the total row). Write them as values into the mapping from row 10,
sorted by account, with the account type of the drill they came from. An account found in both
drills is one row: type `Revenue / Expense`, and a Basis note.

## Op 3 — Propose the mapping
Fill Category, Line, Nature, Basis and Status for every row from `references/ifrs18-rules.md`, the
account's description and type, or the user's own mapping or parent values. Never classify
silently and never leave a row out: a row no rule fits gets `Accountant decides` and a provisional
operating line, so the totals stay complete. Write every column and the balance formulas in ONE
operation and refresh the mapping sheet.

## Op 4 — The statement
Sheet `IFRS 18 Statement`, a plain sheet: the lines in IFRS 18 order, each summed from the
mapping, the subtotals by category, and the checks (layout), in ONE operation. Its title says
draft while any mapping row is not `Confirmed`. A Line or Category the accountant changes in the
mapping moves the amount at once, without a refresh.

## Op 5 — Notes, as agreed in Op 0
- **Expenses by nature**, whenever an operating line is by function: from the Nature column.
- **Management-defined performance measures**: the user names the adjustments; tag their accounts
  in the MPM Adjustment column. Never invent an amount: an adjustment that is not a whole account,
  and the income tax and non-controlling interest effects, are input cells for the accountant.
- **First-year bridge**: give each account its IAS 1 line from the old statement's row criteria
  (values, ranges, lists, exclusions, wildcards, parent values, account types), as values, then
  prove it: each IAS 1 line's total must equal the previously presented figure. A difference names
  the line to correct; never report around it.

## Op 6 — Check and reply (also: a later period)
Read every check of the layout's *Before you report*. A later period: change the Period cell and
refresh the mapping sheet with `force` TRUE; a difference in the control totals means new accounts:
run Op 2 again and add only the accounts the mapping lacks, as `Proposed`.
Reply with: ledger, entity, periods, amount type, currency and sign convention; operating profit,
profit before financing and income taxes and profit for both periods; the check results; every
`Accountant decides` row with its amount, largest first, and the largest lines to confirm; the
sheets built. Close by saying that the classification is a proposal for the accountant and that
compliance with IFRS 18 is for the accountant and the auditor to decide.

## Op 7 — Explain a line
Drill the line's account cells on the mapping sheet (Current and Comparative together) to
`Journals` in one request, then analyse per br-run-fsg `drill-and-detail.md`.

## Core rules
- Numbers come only from cells the add-in calculated or Excel formulas over them; never type in a
  computed number.
- One mapping row per account (or account and function value), on one line, in one category. Every
  account with a balance is on the mapping, and every mapping row is on a line.
- Build on new sheets only. Ask before writing over cells the user already has; never delete a
  sheet.
- Talk about accounts, lines, categories and periods in the user's terms; never name the add-in's
  functions, `blitz_` or the status name.
- Read-only: nothing is written to Oracle EBS.
