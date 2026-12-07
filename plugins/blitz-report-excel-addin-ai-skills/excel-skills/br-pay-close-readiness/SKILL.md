---
name: br-pay-close-readiness
description: >
  Assess Oracle EBS Payroll period-close readiness in Excel: have the br-run-reports skill extract
  the payroll processes of the period, the employee-level payroll exceptions and the payroll to GL
  reconciliation, then give a red/amber/green verdict with the remediation for each blocker and
  build a payroll close-readiness scorecard. Use when the user asks "can we close payroll for
  {period}", "payroll close readiness", "is payroll paid, costed and in the ledger", employees
  missed by the payroll run, unpaid payments, or payroll costs that did not reach GL.
# Trigger: Slash command + auto
---

# Payroll Period Close Readiness (br-pay-close-readiness)

**Editions:** Oracle EBS only. It reads Oracle EBS reports, which Oracle Fusion and standalone database environments do not have. When its first report is not found and the environment has no responsibilities, the add-in is connected to one of those: tell the user this skill needs Oracle EBS and stop; br-run-reports still answers the question from that environment's own reports.

> 🚨 **Blitz data = Excel worksheet UDFs, not MCP tools/connectors.** Extract data only by writing `=br_...()` into a cell (via `execute_office_js`) and reading the spill — **never** `tool_search` for `br_*`, **never** `refresh_mcp_connectors`, and never conclude "no Oracle EBS / Blitz connector is set up" (the Blitz Report add-in is an Excel add-in, not an MCP connector, so it never appears in the connector list — its absence there is expected). Load the extraction mechanism first: `read_skill("br-run-reports")`.


> **Performance:** Read `br-analytics-standards` at the start of every run
> (`read_skill("br-analytics-standards")`). All pipeline steps must follow those rules.
> Target runtime: under 7 minutes for single-module, under 20 minutes for orchestrations.

Produce a payroll close-readiness scorecard in one workbook. Oracle Payroll has no period status
to close: a pay period is finished when every payroll of the period is run, paid, costed and
transferred, and the general ledger holds the cost. You own orchestration, scoring and the verdict;
br-run-reports does extraction and br-data-dashboard the build. Run steps in order, on separate
turns, keeping every report sheet so the user can audit.

**Requires:** br-run-reports. **Optional:** br-data-dashboard (if it does not fire, build the
scorecard inline per `references/checks.md`).

## Division of responsibility — READ FIRST
**You do NOT run Blitz reports yourself.** All extraction is done by **br-run-reports** (connection,
authentication, asynchronous run, completion, cell population). Never rename, read or total a result
sheet, or start any analysis, until its extraction is confirmed complete. This skill is
**read-and-recommend only**: it never retries or rolls back a process, never runs a payment, costing
or transfer process and never uploads; it reports what blocks the close and the recommended action.

Payroll data is personal data: show employees only on the report sheets and in the blocking-items
list the user asked for, and keep salary and payment amounts out of the chat unless the user asks.

## When to use
"Can we close payroll for May", "payroll close readiness", "did everyone get paid", "is the payroll
costed and transferred", "does payroll tie to GL", missed employees, unpaid prepayments, payroll
processes in error.

## Inputs
- **Business Group** (required) — ask if not supplied.
- **Period** (required) — a month (`May-26`) or a From/To date range; convert a month to its first
  and last day. *Optional:* **Payroll** (one payroll instead of all of the business group).
- *Optional:* **Ledger** for the GL side; "also show net pay variances".
- **Responsibility** — the one the orchestrator passes, else a responsibility whose name contains
  `HRMS`, then `Payroll`, then `Human Resources` (scope check `PAY Payroll Process Summary` →
  `Business Group`), chosen as br-run-reports' reference *Responsibility for a module check*
  describes. Pass it to every run.

## Reports used (authoritative names — do NOT broad-search for them)
Pass the **documented name directly** to br-run-reports — no discovery search first. **Fallback:**
only on `#BLITZ_REPORT_NOT_FOUND` do a name search (the instance may have renamed it or not license
the module). Dates are the period's first and last day.

| Report (exact name) | Template | Run with | Gives |
|---|---|---|---|
| `PAY Payroll Process Summary` | none | Business Group; Effective Date From; Effective Date To (+ Payroll) | **The verdict driver** — one row per payroll process (run, pre-payments, payments, costing, transfer) with its status and its assignment actions complete, in error, marked for retry and unprocessed |
| `PAY Hire to Retire Tracker` | `Payroll Exceptions` | Business Group; Date From; Date To (+ Payroll) | Employees the run missed, prepayments nobody paid, pending retropay, runs after termination |
| `PAY Payroll to GL Reconciliation` | `Reconciliation Summary by Account` | Business Group; Costing Effective Date From; Costing Effective Date To (+ Payroll, Ledger) | One row per payroll run and GL account: costed, transferred and journal amounts, the differences and a `Status` (`Reconciled`, `Nothing to transfer`, `Not costed`, `Not transferred`, `Transfer difference`, `Not imported`, `Journal difference`, `Unposted`); payroll runs not costed; costs on the suspense account |
| `PAY Batch Element Entry` | none | Business Group; Effective Date From; Effective Date To | Batch element entry lines of the period and whether their batch was transferred |
| `PER Employee Assignments` | `Assignments Not Fully Costed` | Business Group; Effective Date = period end | Payroll assignments whose assignment costing does not add up to 100%, one row per cost allocation; an assignment without assignment costing has a blank `Total Proportion Percent` |
| `PAY Employee Payroll History` *(optional, on request)* | `Net Pay Variance` | Business Group; Payroll Run Date From; Payroll Run Date To | Employees whose net pay moved more than 10% against their previous run |

## CONFIG — edit to match the customer; the logic reads from here

### Stages → action types (column `Action Type` of `PAY Payroll Process Summary`)
| Stage | Action types |
|---|---|
| Run | `Run`, `QuickPay Run` |
| Pre-payments | `Pre-payments`, `QuickPay Pre-payments` |
| Payment | `Cheque writer`, `Magnetic transfer`, `Cash`, `Ext/Manual payment`, `Bank or Post Office Payment` |
| Costing | `Costing` |
| Transfer | `Transfer to Ledger` |

These are the English names. In another session language, read the distinct `Action Type` values on
the sheet and map them to the stages before scoring. The reconciliation's `Status` values are the
same in every session language. Processes of any other type (archive, magnetic
report, retropay, batch element entry) are **Review** when not complete, never Blocker.

### Checks → class + remediation
| # | Check (source) | Class | Recommended remediation |
|---|---|---|---|
| 1 | Stage process whose `Action Status` is not `Complete` (Process Summary) | **Blocker** | `First Message` gives the cause: fix it and run **Retry Payroll Process**, or roll the process back and run it again |
| 2 | Assignment actions `In Error`, `Marked For Retry` or `Unprocessed` in a stage process (Process Summary) | **Blocker** | Correct the employees' data, mark them for retry and run **Retry Payroll Process** |
| 3 | A payroll with a completed Run but no completed Pre-payments, Payment or Costing process in the period; costing without a completed Transfer (Process Summary) | **Blocker** | Run the missing process for the payroll or its consolidation set |
| 4 | `Missed Run Date` filled (Tracker) | **Blocker** | Pay the employee with a **QuickPay**, or add the assignment to a supplementary run |
| 5 | `Unpaid Prepayment Date` filled (Tracker) | **Blocker** | Run the payment process (cheque writer, magnetic transfer, cash) or record the external or manual payment |
| 6 | Reconciliation rows whose `Status` is `Not costed`, `Not transferred`, `Transfer difference`, `Not imported` or `Journal difference` (Reconciliation) | **Blocker** | By status: run **Costing** for the payroll run; run **Transfer to GL** for the costing process; run **Journal Import** for source Payroll (the lines wait in the GL interface); for a difference compare the account's costing, transfer and journal, since a cost or a journal line changed after the transfer |
| 7 | Reconciliation rows whose `Status` is `Unposted` (Reconciliation) | **Review** | Post the payroll journal named in `Journal Name` before the GL close |
| 8 | `Run After Termination` filled (Tracker) | **Review** | Confirm the pay after termination is intended; otherwise roll back the assignment's run |
| 9 | `Retro Pending Date` filled (Tracker) | **Review** | Run **Retropay** before the next payroll run |
| 10 | Batch element entry lines of the period in a batch whose `Batch Status` is not `Transfer` (Batch Element Entry) | **Review** | Validate and transfer the batch, or purge it when it is obsolete; entries not transferred were not paid |
| 11 | Assignments whose assignment costing adds up to a total other than 100%: `Total Proportion Percent` filled and not 100 (Employee Assignments) | **Review** | Complete the assignment costing; the remainder is costed from the organization, the element link or the payroll, and without an account there to the suspense account |
| 12 | Reconciliation rows with `Suspense Account` filled (Reconciliation) | **Review** | The cost had no valid account and went to the payroll's suspense account: correct the costing of the element link, organization or assignment, then reclassify the amount with a GL journal or re-cost with **RetroCosting** |

### Readiness (RAG)
- **Red** — any Blocker check with a count above zero.
- **Amber** — no Blocker, at least one Review check above zero.
- **Green** — every check is zero.
- A period without any Run process is **Not assessed (no payroll run in the period)**, never Green.

### Sheets
Leave each report on the sheet br-run-reports created (its report name, cut at 31 characters) — do
NOT rename it. Build the scorecard on a NEW sheet **`Payroll Close Readiness`** at position 0.

## Pipeline
1. **Extract — DELEGATE.** Ask br-run-reports to run the first five reports of the table, one at a
   time, each to completion before the next. A report that is not found is shown as `Not assessed`
   for its checks, never scored. Do nothing while a run is in flight.
2. **Anchor** *(one call)*. Record per report sheet the row count, and from the Process Summary the
   number of Run processes. No Run process → the `Not assessed` verdict; stop after the scorecard.
3. **Score** *(you)*. Apply CONFIG to the counts of `references/checks.md`. List the blocking items
   by class, Blockers first, each with its count, its amount where the check has one (unpaid amount,
   costed amount not reconciled) and its remediation.
4. **Scorecard** *(one call; charts, if any, in a second)*. Build `Payroll Close Readiness` as
   `references/checks.md` lays it out: RAG banner (business group, period, payroll), the stage grid
   per payroll, the check table and the blocking-items list. **Every figure is a formula on the
   report sheets**, so the scorecard follows a re-run.
5. **Narrative** *(one call)*. At most 5 bullets: the RAG call, the biggest blocker with its count,
   whether the cost is in GL, the next action and who runs it (payroll or finance), and what may
   legitimately remain (Review class).
6. **Finalise + validation.** Make `Payroll Close Readiness` the active sheet. Then the one
   permitted verification read: the scorecard counts equal the Step-2 anchors.

## Validation (before declaring done)
- Red only if a Blocker count is above zero; Green only if every count is zero and a Run exists.
- Stage grid: every payroll with a Run shows a count or `Missing` in each stage column.
- The costed and journal totals on the scorecard equal the reconciliation sheet's column totals.
- No stray cells and no `######` outside the scorecard range.

## Re-run / refresh
On "check the next period" or "rebuild", re-drive from Step 1; the scorecard formulas pick up the
new rows.

## Closed-loop (roadmap, not executed here)
Missing element entries and costing can be corrected with the `PER Payroll Element Entry Upload` and
the `PER Person Assignment Upload`; retrying, paying, costing and transferring are concurrent
programs a payroll user submits. This skill recommends; a human runs it.
