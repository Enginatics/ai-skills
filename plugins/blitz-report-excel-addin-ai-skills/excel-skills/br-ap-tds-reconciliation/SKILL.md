---
name: br-ap-tds-reconciliation
description: >
  Reconcile the TDS deducted from suppliers in Oracle EBS Payables (India, Oracle Financials for
  India): per supplier, section and financial year, tie the TDS deducted on invoices to the TDS
  deposited with the tax authority (TDS invoice paid, challan) and to the Form 16A certificates
  issued, flag late deposits, and find the deductions made at the higher no-PAN rate (Section
  206AA) although the supplier's PAN was registered later. Lists each such line with the normal
  rate, the excess and a proposed correction; changes nothing in Oracle. Use when the user asks
  for a supplier TDS reconciliation, TDS deducted vs deposited, TDS certificate tie-out, 206AA
  excess TDS, supplier PAN received after invoicing, TDS at a higher rate, or TDS deposited late.
# Trigger: Slash command + auto
---

# Supplier TDS Reconciliation (br-ap-tds-reconciliation)

**Editions:** Oracle EBS only. It reads Oracle EBS reports, which Oracle Fusion and standalone database environments do not have. When its first report is not found and the environment has no responsibilities, the add-in is connected to one of those: tell the user this skill needs Oracle EBS and stop; br-run-reports still answers the question from that environment's own reports.

> 🚨 **Blitz data = Excel worksheet UDFs, not MCP tools/connectors.** Extract data only by writing `=br_...()` into a cell (via `execute_office_js`) and reading the spill — **never** `tool_search` for `br_*`, **never** `refresh_mcp_connectors`, and never conclude "no Oracle EBS / Blitz connector is set up" (the Blitz Report add-in is an Excel add-in, not an MCP connector, so it never appears in the connector list — its absence there is expected). Load the extraction mechanism first: `read_skill("br-run-reports")`.

> **Performance:** read `br-analytics-standards` at the start of every run. Read
> `references/tds-rules.md` before steps 3 to 6.

Oracle Financials for India deducts TDS when an invoice is validated: it creates a TDS invoice to
the tax authority and a credit memo to the supplier, and records the deduction with its section,
rate and taxable amount. This skill ties those deductions to what was paid to the authority and to
the certificates, per supplier, section and financial year. You own orchestration, the analysis
and the verdict; br-run-reports does extraction. **Read-only:** a correction is only proposed.
Never delete a worksheet: a deletion by the assistant can crash Excel. A scratch sheet is cleared
and hidden at the end; a sheet that a re-run replaces is renamed with the suffix `_old` and hidden.

## When to use
"Reconcile supplier TDS for Q2", "TDS deducted but not deposited", "which suppliers have no Form
16A", "suppliers deducted at 20% because the PAN came late", "TDS paid after the due date".

## Inputs (ask once, up front, in one question)
- **Date window**: GL dates of the invoices; default the last completed quarter (April to June,
  July to September, October to December, January to March). A financial year runs April to March.
- *Optional:* **Operating Unit** (default all the user can see), **Section**, **Supplier**,
  tolerance per supplier, section and year (default 1.00).

## CONFIG (shown on the summary sheet as assumptions)
| Setting | Value | Status |
|---|---|---|
| No-PAN rate (Section 206AA) | 20% | placeholder until the user confirms |
| Normal rate per section and TDS vendor type | from the deductions themselves (step 3) | from the instance, user confirms |
| Deposit due date | 7th of the following month; 30 April for March | placeholder until the user confirms |
| Certificate due date | 15 days after the quarterly return is due (31 July, 31 October, 31 January, 31 May) | placeholder until the user confirms |
| PAN migration date | the PAN Effective From most suppliers share, when at least 3 do (step 3) | from the register, user confirms |
| Tolerance | 1.00 | placeholder |

## Reports used (authoritative names — do NOT broad-search for them)
| Report (exact name) | Run with | Role |
|---|---|---|
| `JA India TDS Register` | GL Date From, GL Date To (the window), optional Operating Unit, Section, Supplier | one row per invoice, section and TDS event: supplier, Supplier PAN, PAN Effective From, TDS Vendor Type, section, taxable amount, TDS rate and amount, the TDS invoice to the authority with its status, paid amount, payment date and challan, the supplier credit memo and the certificate number |

Pass the parameter names exactly; dates as YYYY-MM-DD. Fall back to a search only on
`#BLITZ_REPORT_NOT_FOUND`. Read the columns from row 2 of the result sheet by their names.

## Pipeline
1. **Extract — DELEGATE** the report to br-run-reports under a Payables responsibility. Wait for
   it; touch nothing mid-run. No rows: say so and stop (the instance may not use India TDS).
2. **TDS_Lines:** one row per register row with the formulas of `references/tds-rules.md` (Due
   Date, Certificate Due, Deposit Date, Days Late, Deposited, Not Deposited, Certified, Deduction
   Line). Amounts are signed; sum every row, rolled-back ones included.
3. **TDS_Rates:** per section and TDS vendor type the normal rate: the rate of the lines whose
   PAN was effective on the invoice GL date and whose rate is below the no-PAN rate (the most
   frequent one, with its line count), and the PAN migration date. Show them and let the user
   confirm or correct them in one question; a section with no such line has no normal rate and
   its lines are not judged.
4. **PAN_Late_Worklist:** a line is PAN-late when its TDS rate is at or above the no-PAN rate and
   above the normal rate, and the supplier now has a valid PAN. Confidence and the proposed action
   follow `references/tds-rules.md`. Excess = TDS amount − taxable amount × normal rate, floor 0.
   Columns: supplier, PAN, PAN Effective From, invoice, GL date, section, taxable amount, rate
   applied, normal rate, TDS amount, correct TDS, excess, TDS invoice status, confidence, proposed
   action. Rank by excess.
5. **TDS_By_Supplier:** per supplier, PAN, section and financial year with SUMIFS over TDS_Lines:
   deducted, deposited (TDS paid amount of the paid TDS invoices), deposited late, certified
   (lines with a certificate number), excess at the no-PAN rate (from the worklist); differences
   deducted − deposited and deducted − certified; class per `references/tds-rules.md`.
6. **TDS_Recon** (first tab): CONFIG; per financial year, quarter and section the deducted,
   deposited, deposited late, not deposited, certified, not certified and no-PAN excess; counts
   per class; the ten largest undeposited amounts and the ten largest excess suppliers; one write
   per block of cells sharing a format.
7. **Narrative** (≤5 bullets): share deposited on time, undeposited TDS, certificate gaps, the
   no-PAN excess and what to do with it, suppliers whose PAN date needs evidence.

## Hard rules
- Every figure comes from the register; never invent a rate, section, PAN or date.
- The totals survive: per financial year, deposited + not deposited = deducted, and certified +
  not certified = deducted. Check it before the summary and say so if they do not.
- A refund, a revised TDS return or a correction statement is the user's and the tax team's
  decision; the skill proposes, it never books. Analysis only: never write to Oracle, never run an
  upload from this skill.

## Validation
- Deducted total of TDS_Lines equals the register total; row counts stated.
- Excess in the worklist equals the excess column of TDS_By_Supplier.

## Degradation rules
- No PAN on most lines: the supplier registrations are not set up; say so, judge rates only for
  suppliers with a PAN, list the others.
- No certificate numbers at all: certificates are not generated in Oracle for the window; say so
  and reconcile deducted vs deposited only.
- No TDS vendor type: take the normal rate per section only.

## Talk in the user's language
Suppliers, invoices, PAN, sections, financial years, challans and rupee amounts — never `br_*`
functions or helper sheets. Say: I am running the JA India TDS Register report for you.
