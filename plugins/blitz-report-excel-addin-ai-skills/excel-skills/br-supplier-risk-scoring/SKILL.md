---
name: br-supplier-risk-scoring
description: >
  Score suppliers on risk in Excel from Oracle EBS, Oracle Fusion or the organisation's own database
  reports: open invoice holds, price variances against purchase orders, supplier bank account
  changes, credit and debit memos and, optionally, delivery performance become one 0-100 score per
  supplier with the reasons behind it, ranked as a review list. Read-only. Use when the user asks
  which suppliers are risky, for a supplier risk review or vendor scorecard, which suppliers to check
  before a payment run or contract renewal, or to combine holds, variances, deliveries and bank
  changes per supplier.
shared:
  - party-name-normalisation
# Trigger: Slash command + auto
---

# Supplier Risk Scoring (br-supplier-risk-scoring)

**Editions:** Oracle EBS, Oracle Fusion and standalone database: the same skill serves all three Blitz Report add-ins. Oracle EBS and Oracle Fusion run the reports of `references/sources.md`; on a standalone database the section *On a standalone database* finds the organisation's own reports.

> 🚨 **Blitz data = Excel worksheet UDFs, not MCP tools/connectors.** Extract data only by writing `=br_...()` into a cell (via `execute_office_js`) and reading the spill — **never** `tool_search` for `br_*`, **never** `refresh_mcp_connectors`, and never conclude "no Blitz connector is set up" (the Blitz Report add-in is an Excel add-in, not an MCP connector, so it never appears in the connector list — its absence there is expected). Load the extraction mechanism first: `read_skill("br-run-reports")`.

> **Performance:** read `br-analytics-standards` at the start of every run. Target: under 15
> minutes, most of it waiting for the four or five report runs.

Produce a ranked supplier risk list in one workbook. br-run-reports runs the reports; this skill
owns the run order, the scoring model and the output sheets. **Read-and-recommend only**: it never
holds a supplier, changes a site or blocks a payment.

## A score is a review queue, not a verdict
The model sees only transaction history in the organisation's own system: no financials, sanctions,
news or ESG data. A high score means *look at this supplier*, never *this supplier is failing*. Say
so on the dashboard, and never derive an action from the score.

## When to use
"Which suppliers are risky", "supplier risk review", "vendor scorecard", "which suppliers should we
check before the payment run". Holds alone: **br-ap-holds-analysis**; duplicate payments:
**br-ap-duplicate-payments**.

## Inputs
- **Scope**: operating units (Oracle Fusion: business units). Optional: when the user names none,
  the holds run sets it (Step 2).
- **Window**: the 12 months up to today for invoices, price variances, bank account changes and
  deliveries; holds are the ones open today. Use another window only when the user names one.

## Step 0 — Delivery performance  *(one question, only when needed)*
Delivery is an extra run and is empty where receipts are not entered. Ask once, nothing
preselected: **Standard** (holds, invoices, price variances, bank account changes) or
**+ Delivery performance**. Skip the question when the request settles it ("delivery risk" →
include, "quick look" → Standard).

## Step 1 — Edition and earlier runs
1. Sheets `Src_*` from an earlier run of this skill: when the user asks for a refresh, rename every
   sheet of that run (`Src_*`, `Supplier Risk`, `Supplier Metrics`, `Scoring Model`) with the suffix
   `_old` and hide it; the new `Scoring Model` takes over the inputs of `Scoring Model_old`.
   Otherwise reuse the sheets and go to Step 3.
2. `=br_report_params_external("AP Invoice on Hold")`: a `Business Unit` parameter means Oracle
   Fusion, `Operating Unit` Oracle EBS, `#BLITZ_REPORT_NOT_FOUND` a standalone database (section
   below). Read `references/sources.md` for that edition's reports, parameters and columns.

## Step 2 — Run the reports, one at a time
The add-in runs one report at a time: a run started while another is in flight is refused and
starts nothing. Run in this order, each only after the previous one reported `DONE` or `ERROR`:
holds, invoices, price variances, bank account changes, delivery (if chosen).
- Use the exact names and parameters of `references/sources.md`; search only on
  `#BLITZ_REPORT_NOT_FOUND`, and then only for that one source.
- **Holds first, for the scope.** Without a scope from the user, run the holds report across the
  whole access (`references/sources.md`); the operating units or business units in its output are
  the scope of every later run. Tell the user in one line which ones you use. No holds and no scope
  named: ask for the scope.
- After `DONE: <n> rows on sheet '<name>'`, rename that sheet to its `Src_` name at once, so the
  next run cannot collide with it.
- `DONE: 0 rows` can still leave a new sheet with headers only, which the status does not name: it
  is the workbook's last sheet, named after the report. Rename it `<Src name>_empty`, hide it, and
  record the source as *no rows*. Never run the same parameters again.
- `ERROR: <message>`: run once more only when the message names a parameter you can correct;
  otherwise record the source as *not scored (report error)* and go on.

## Step 3 — Build the scorecard with formulas
Build three sheets whose formulas read the `Src_` sheets and the inputs on `Scoring Model`, so an
edited weight re-scores at once (formula patterns: `references/scoring.md`). Write each sheet in one
call; charts in a second.
1. **`Scoring Model`**: the CONFIG below as an input table, the hold codes found in `Src_Holds` with
   their severity, which sources are *scored*, *no rows* or *not scored*, and the reconciliation
   checks (Validation).
2. **`Supplier Metrics`**: one row per supplier, the union of the supplier names of every source
   (a formula, never a typed list), with its measures, the five component scores, the total score,
   the band and the reasons line.
3. **`Supplier Risk`** at position 0, active: suppliers scored, High/Medium/Low counts, the maximum
   score the scored components allow, the 15 highest suppliers with score, band and reasons, a chart
   of the bands, the window and scope, and the review-queue line.

## CONFIG — scoring model (inputs on `Scoring Model`)
Each component scores 0-100 from two or three measures (equal shares unless stated); a measure at
its cap scores 100. Total = Σ weight × component ÷ 100.

| Component | Weight | Measures (cap) |
|---|---|---|
| Holds | 30 | invoices on hold ÷ invoices in the window (25%); hold severity points (10) |
| Price variance | 20 | highest invoice price above PO price, in % (50%); variance lines (10) |
| Bank account changes | 20 | material changes (4); rejected or withdrawn change requests (4) |
| Delivery | 20 | late share of received quantity (50%); past due or undelivered share of ordered quantity (25%); rejected and returned share of received quantity (10%) |
| Credit and debit memos | 10 | credit memos, debit memos and prepayments ÷ invoices (2%) |

- Hold severity per open hold: 3 for supplier, price and quality holds, 2 for supplier site holds and
  quantity ordered or received holds, 1 for the rest (`references/sources.md`, Hold severity).
- Bands: **High ≥ 40, Medium ≥ 20**, else Low. The reasons line names every component scoring 25 or
  more, with its numbers ("4 of 18 invoices on hold, 2 price holds").
- A rate needs at least **5 invoices** in the window; below that its measure scores 0 and the reasons
  line says "few invoices".
- Expense reports are left out of every count. Amounts are not scored: invoices come in several
  currencies, so counts and ratios only.
- A component whose source is *no rows* or *not scored* reads so on every supplier, and the total is
  out of the weights scored ("out of 80"): say so, never rescale silently. A supplier absent from a
  scored source scores 0 there; absence of data is not low risk, and the dashboard says so.

## On a standalone database
There are no Oracle EBS or Oracle Fusion reports: use the organisation's own.
1. Find a report per source with **br-report-finder** (library loaded once): supplier invoices with
   their type, invoices held from payment, invoice price against order price, supplier bank account
   changes, receipts against order lines (delivery add-on). Ask once, in one question, which report
   serves each source; a source without one is *not scored*. Without an invoice report, say which
   reports the model needs and stop.
2. Run each confirmed report for the window, read its headers, and map its columns by meaning to the
   measures of the CONFIG; list the mapping on `Scoring Model`. Ask only when a column a measure
   needs cannot be identified. A component with only some of its measures scores on those.
3. Supplier names differ between systems: match them by their normalised form
   (`references/party-name-normalisation.md`).

## Narrative  *(≤ 5 bullets)*
The highest supplier and its reasons, how many suppliers each component flags, the sources that
were *no rows* or *not scored* and what that means for the total, and the first review to make.

## Validation  *(one read at the end)*
On `Scoring Model`: invoices counted = rows of `Src_Invoices` without expense reports; invoices on
hold = distinct invoices of `Src_Holds`; variance lines, bank account changes and delivery rows = the
rows of their sheets; every supplier name of a source appears on `Supplier Metrics`. Every High
supplier has a reasons line. Clear and hide the helper sheet `blitz_`.

Talk in the user's language: suppliers, holds, scores, never function or helper sheet names.
