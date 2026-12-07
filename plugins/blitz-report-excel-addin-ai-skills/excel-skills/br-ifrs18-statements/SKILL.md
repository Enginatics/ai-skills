---
name: br-ifrs18-statements
description: Build an IFRS 18 statement of profit or loss from Oracle EBS General Ledger balances with Blitz FSG in Excel - map every income and expense account to the IFRS 18 categories (operating, investing, financing, income taxes, discontinued operations) for the accountant to confirm, present operating profit and profit before financing and income taxes with the restated comparative period, and add the expenses-by-nature note, the management-defined performance measure reconciliation and the first-year bridge from the IAS 1 layout. Use for IFRS 18 (also AASB 18 and HKFRS 18), the new income statement format, IFRS 18 transition, restating comparatives, operating profit under IFRS 18 or management performance measures. Read-only - never writes to Oracle EBS.
---

# IFRS 18 statement of profit or loss (br-ifrs18-statements)

**Editions:** Oracle EBS and Oracle Fusion. Not a standalone database, which has no general ledger: there, say so and stop. Responsibilities exist on Oracle EBS only; on Oracle Fusion pass none.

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
- **Ledger**, and the entity: one balancing segment value, or the whole ledger (default). When
  the user names no ledger, list the ledgers and let the user pick.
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
without an answer.
- A literal period such as `Dec-08` is written as Text with a leading apostrophe, or Excel turns it
  into a date (and a script that writes it without the apostrophe is blocked).
- Read the comparative period back: it must be the same period of the prior year. A calendar with
  13 regular periods needs `-13`. A calendar with adjustment periods (for example `Adj-07`, dated
  31-Dec) can make `-12` with `"Exclude"` land on the adjustment period: look the prior-year period
  up with the period list (search the two-digit year) and use the offset that returns the regular
  period of the same month. Refresh again after changing the offset.

## Op 2 — Find every income and expense account
Drill the two revenue control cells together to `Balances`, then the two expense control cells
together: two drills, one at a time (the first drill sheet is the revenue one, the next the expense
one). Read each drill sheet's accounts from the sheet; list the distinct accounts of each drill
with their descriptions (and the function segment value, when the function comes from a segment),
leaving out blank values (the total row). Write them as values into the mapping from row 10,
sorted by account, with the account type of the drill they came from. An account found in both
drills is one row: type `Revenue / Expense`, and a Basis note.

## Op 3 — Propose the mapping
Fill Category, Line, Nature, Basis and Status for every row from `references/ifrs18-rules.md`, the
account's description and type, or the user's own mapping or parent values. Never classify
silently and never leave a row out: a row no rule fits gets `Accountant decides` and a provisional
operating line, so the totals stay complete. When the function comes from the account
descriptions: cost of sales and its variance accounts go to Cost of sales, advertising,
commissions and distribution accounts to Selling and distribution expenses, general expense
accounts to Administrative expenses; an account whose function cannot be told from its
description (salaries and other employee costs, depreciation, labour, absorption and recovery
accounts, miscellaneous, exchange differences) gets a provisional line and `Accountant decides`.
Write every column and the balance formulas in ONE operation and refresh the mapping sheet.

## Op 4 — The statement, with the natural accounts
Sheet `IFRS 18 Statement`: the user wants to see the natural accounts and descriptions, and every
balance calculated by the ledger, so the statement sheet is itself a statement of the ledger (made
with br-run-fsg like the mapping sheet) with its own criteria block. Under each line it lists the
mapped accounts with their description, and each account amount is a balance formula. The line
total is the sum of its account rows, the subtotals sum the line rows by category, and the checks
(layout) include that every mapped account is listed once, under its mapped line. Its title says
draft while any mapping row is not `Confirmed`. The mapping stays the source of each account's
Category, Line and Status and of the control totals; moving an account to another line is done by
moving its row, and the Misplaced column and check flag the row to move. Write the sheet in ONE
operation, then refresh it.

## Op 5 — Notes, as agreed in Op 0
- **Expenses by nature**, whenever an operating line is by function: from the Nature column. The
  sheet is a statement of the ledger too: the tagged accounts are listed with balance formulas and
  the nature-by-line matrix sums that list (layout).
- **Management-defined performance measures**: the user names the adjustments; tag their accounts
  in the MPM Adjustment column. Never invent an amount: an adjustment that is not a whole account,
  and the income tax and non-controlling interest effects, are input cells for the accountant.
- **First-year bridge**: give each account its IAS 1 line from the old statement's row criteria
  (values, ranges, lists, exclusions, wildcards, parent values, account types), as values, then
  prove it: each IAS 1 line's total must equal the previously presented figure. A difference names
  the line to correct; never report around it.

## Op 6 — Check and reply (also: a later period)
Read every check of the layout's *Before you report*. A later period: change the Period cell on
the mapping sheet (and on the statement and nature sheets) and refresh each with `force` TRUE; a
difference in the control totals means new accounts: run Op 2 again and add only the accounts the
mapping lacks, as `Proposed`, and add their rows to the statement (and, when tagged with a nature,
the nature list).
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
  computed number. Balances on the mapping, statement and nature sheets are always balance
  formulas of the ledger, never links to another sheet's balance cells.
- One mapping row per account (or account and function value), on one line, in one category. Every
  account with a balance is on the mapping, and every mapping row is on a line.
- Build on new sheets only. Ask before writing over cells the user already has; never delete a
  sheet. Clear and hide the helper sheet when done.
- Talk about accounts, lines, categories and periods in the user's terms; never name the add-in's
  functions, `blitz_` or the status name.
- Read-only: nothing is written to Oracle EBS.

## Refining the layout
When the user refines or corrects the result and wants later runs to start from it, offer to save
the refinement as the user's own skill with the br-skill-author skill, under its own name: an
update of the shipped skills replaces this skill's folder, and a change saved into it is lost.
