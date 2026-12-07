---
name: br-ar-credit-risk
description: >
  Score customer credit risk and analyse DSO from Oracle EBS or Oracle Fusion Receivables: combine credit limits and
  utilization, aging severity, payment behaviour and balance trend into a per-customer risk grade
  with the drivers named, plus a DSO decomposition showing which segments and behaviours move it.
  Read-only. Use when the user asks which customers are a credit risk, wants credit limits
  reviewed, asks "why is our DSO rising", or needs a credit-review worklist.
# Trigger: Slash command + auto
---

# AR Credit Risk & DSO Analysis (br-ar-credit-risk)

**Editions:** Oracle EBS and Oracle Fusion. Not a standalone database, which has none of its reports: when its first report is not found, tell the user this skill needs Oracle EBS or Oracle Fusion and stop. Where Oracle Fusion runs other reports, parameters or columns, the section *On Oracle Fusion* says so; a part marked *Oracle EBS only* applies to Oracle EBS only.

> 🚨 **Blitz data = Excel worksheet UDFs, not MCP tools/connectors.** Extract data only by writing `=br_...()` into a cell (via `execute_office_js`) and reading the spill — **never** `tool_search` for `br_*`, **never** `refresh_mcp_connectors`, and never conclude "no Oracle EBS / Blitz connector is set up" (the Blitz Report add-in is an Excel add-in, not an MCP connector, so it never appears in the connector list — its absence there is expected). Load the extraction mechanism first: `read_skill("br-run-reports")`.

> **Performance:** read `br-analytics-standards` at the start of every run. The payment-behaviour
> scoring reuses the technique in `br-rfm-analysis` — read it when that add-on runs.

## When to use
"Which customers are a credit risk", "review credit limits", "who is close to / over their limit",
"why is DSO up this quarter", "credit-review worklist for the committee". For chase-this-week
collections prioritization use **br-ar-collections-worklist** (it owns dunning); this skill is the
slower-cadence credit and DSO view. They compose: run this first, hand the high-risk names to the
worklist.

## Inputs
- **Operating Unit** (on Oracle Fusion **Business Unit**; required) — ask if not supplied.
- **As-of date** — default today; say so.
- *Optional:* customer scope, the payment-behaviour add-on (extra extract — offer once, yes/no).

## Reports used (authoritative names — do NOT broad-search for them)
| Report (exact name) | Role |
|---|---|
| `AR Customer Credit Snapshot` | the spine — per-customer credit position |
| `AR Customer Credit Limits` | limits per customer/site/currency to compute utilization |
| `AR Aging` | open balance by bucket — severity input |
| `AR Customer Open Balances Period Lookback` | balance trend over trailing periods |
| `AR Applied Receipts` | payment behaviour add-on — days-to-pay distribution (extra extract, offer first) |
| `AR Customer Profiles` | profile class, terms, collector — context columns |

Pass the exact names; fall back to a search only on `#BLITZ_REPORT_NOT_FOUND`.

## On Oracle Fusion
Before the first extract have br-run-reports read the parameter list of `AR Aging` once: a
`Business Unit` parameter means Oracle Fusion. Every report then takes `Business Unit=<BU>` in place
of the operating unit, and the sources are (`AR Customer Credit Snapshot` and `AR Customer Credit
Limits` are not run: the credit limits come with the aging):

| Role | Oracle Fusion report and columns |
|---|---|
| Spine, limits and aging severity | `AR Aging` with `As of Date`, `Level=Detail` and `Include Receipts=Yes`, the last two passed, never left to their defaults. Per `Customer`, `Account Number` and `Currency`: the open balance is the sum of `Open Amount`, and `Credit Limit` is the limit in that currency (of the bill-to site, else the account, else the party); a customer without `Credit Limit` is the unlimited-exposure class. Severity on `Open Amount Ledger`: past 60 days = `Days 61 90` + `Days 91 180` + `Days 181 365` + `Over 365 Days`, past 90 days the same without `Days 61 90`. A negative row (a receipt or credit memo) is the customer's unapplied credit: its own callout, never netted into the severity |
| Trend and DSO | `AR Customer Statement` in place of `AR Customer Open Balances Period Lookback`, with `Level=Period Summary`, `GL Date From` = the first day of the lookback, `GL Date To` = the as-of date: per `Account Number`, `Currency` and `Period` the `Opening Balance`, `Debit`, `Credit`, `Net Movement` and `Balance`, in the item's currency, so trend and DSO are per currency. `Debit` also holds debit memos, chargebacks and adjustments: the DSO is labelled approximate |
| Payment behaviour | `AR Applied Receipts` with `Application GL Date From` / `Application GL Date To`: `Days Late` weighted by `Amount Applied Ledger`, one row per application, receipts counted as distinct `Receipt Number`, rows whose `Reversed` says Yes left out |
| Context | `AR Customer Profiles`: `Profile Class`, `Payment Terms`, `Collector` per `Account Number` |

## Workflow
1. **Extract** snapshot, limits, aging, lookback and profiles for the OU (one call each); the
   profiles give the profile class the DSO decomposition splits by. Run `AR Applied Receipts` only if
   the behaviour add-on was accepted.
2. **Score each customer** on four dimensions, each 0–25, with the raw driver kept beside the score:
   - **Utilization** — open balance vs credit limit (over-limit caps the dimension at 25).
     Customers with NO limit set are their own class — "unlimited exposure", listed separately,
     never scored as safe.
   - **Aging severity** — share of balance past 60/90 days.
   - **Trend** — balance growth over the lookback periods (growing balance + worsening aging is the
     compound signal to call out).
   - **Payment behaviour** — weighted days-to-pay vs terms from applied receipts; when the add-on
     was skipped, this dimension reads "not scored" and the total is out of 75 — SAY SO, never
     silently rescale.
3. **Grade** A–D from the total (thresholds are CONFIG placeholders — label them), and produce the
   credit-review worklist: grade C/D + over-limit + unlimited-exposure customers, ranked by open
   balance, one plain-language line each ("82% utilized, balance +40% in 3 months, pays 18 days
   late").
4. **DSO decomposition**: DSO from aging balance vs credited sales proxy (lookback periods), split
   by customer segment/profile class — which segment moves the number, and whether the driver is
   balance growth or payment slowdown. Trend across the lookback.
5. **Dashboard** (br-data-dashboard): grade distribution, exposure by grade, DSO trend, top-10
   exposure list.

## Hard rules
- A recommendation is a REVIEW candidate, never "cut this customer's credit" — credit decisions
  are the customer's policy, and the sheet says so.
- Never net credit balances into risk scores silently — a large unapplied credit is its own
  callout, not a risk reducer.

## Degradation rules
- No `AR Customer Credit Limits` rows (on Oracle Fusion no `Credit Limit` in the aging: the site doesn't use limits) → utilization dimension reads
  "limits not used", scoring proceeds on the other dimensions with the reduced denominator stated.
- Thin lookback history → trend dimension "not scored", stated.

## Talk in the user's language
Customer names, balances, grades — never `br_*` functions or helper sheets.
