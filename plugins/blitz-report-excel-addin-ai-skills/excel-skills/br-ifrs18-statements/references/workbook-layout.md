# br-ifrs18-statements — sheets, formulas and checks

The formulas below assume a five-segment chart whose profile pattern is
`=br_balance("<Period>","PTD","USD","T","A",,,,,,,,"<Company (1)>","<Department (2)>","<Account (3)>","<Sub-Account (4)>","<Product (5)>")`,
with Company the balancing segment and Department the function segment. Build every formula from
YOUR ledger's pattern: the segment slots follow the chart's column order, not the display order.

Every balance carries multiplier `"-1"`: income shows positive and expenses negative, so every
subtotal is a plain sum and profit shows positive. Say so in the reply. Number format for amounts:
`#,##0;(#,##0);"-"`.

Lay out blocks so cells of one format sit next to each other, and write each block in one call
(a single contiguous range); several blocks can go in one operation. Set Text format on literal
period, account and segment cells before writing them, and General on cells that will hold
formulas.

## Sheet `IFRS 18 Mapping` (a statement sheet of the ledger)

Criteria block, A1:B7 (labels in A):

| Row | A | B |
|---|---|---|
| 1 | Period | `Dec-27` (Text, with the `PERIOD_NAME` list marker as in br-run-fsg) |
| 2 | Amount Type | `YTD` (Text; `QTD` for a quarter) |
| 3 | Currency | the functional currency (Text) |
| 4 | Currency Type | `T` (Text) |
| 5 | Balance Type | `A` (Text) |
| 6 | Comparative Period | `=br_period_offset($B$1,-12,,"Exclude")` (General) |
| 7 | Entity | the balancing segment value, or empty for the whole ledger (Text) |

Control totals, D1:F5:

| Row | D | E | F |
|---|---|---|---|
| 1 | | `=$B$1` | `=$B$6` |
| 2 | Revenue accounts | `=br_balance($B$1,$B$2,$B$3,$B$4,$B$5,,,,,"-1",,,$B$7,"","type:R","","")` | the same with `$B$6` |
| 3 | Expense accounts | the same with `"type:E"` | the same with `$B$6` |
| 4 | Mapped accounts | `=SUM(E10:E5000)` | `=SUM(F10:F5000)` |
| 5 | Difference | `=E2+E3-E4` | `=F2+F3-F4` |

Rows 4 and 5 are written in Op 3. `"type:R"` and `"type:E"` in the account slot keep the accounts
of the revenue and the expense account type (the code only, Text): this skill uses them only for
these control totals and to find the accounts, never as statement lines. Check first that the
server offers them: `=br_fsg_values_external("<Ledger>","Account","type:")` on `blitz_` lists
`type:R`, `type:E` and the other types; `(no values ...)` means it does not. Then stop and tell the
user that this server cannot total income and expense accounts by type, which the skill needs.

Mapping rows: headings in row 9, one row per account from row 10. Bound every range that reads the
mapping at row 5000 (10000 when there are more rows), so accounts added later are included.

| Column | Heading | Content |
|---|---|---|
| A | Account | account value (Text) |
| B | the function segment's name, or `Function` | the function segment value, only when the function comes from a segment; else empty |
| C | Description | account description from the drill sheet |
| D | Account Type | `Revenue`, `Expense`, or `Revenue / Expense` |
| E | Current | `=br_balance($B$1,$B$2,$B$3,$B$4,$B$5,,,,,"-1",,,$B$7,$B10,$A10,"","")` |
| F | Comparative | the same with `$B$6` |
| G | Category | `Operating`, `Investing`, `Financing`, `Income taxes` or `Discontinued operations`, exactly |
| H | Line | the statement line, exactly as on the statement |
| I | Nature | `Depreciation`, `Amortisation`, `Employee benefits`, `Impairment losses and reversals`, `Inventory write-downs and reversals`, or empty |
| J | IAS 1 Line | the line on the old statement (bridge only) |
| K | MPM Adjustment | the name of the performance measure adjustment the account belongs to (measures only) |
| L | Basis | the rule applied, in a few words |
| M | Status | `Proposed`, `Accountant decides` or `Confirmed` (the accountant sets Confirmed) |

`$B10` goes in the function segment's slot only when the function comes from a segment; otherwise
that slot stays `""`. Write A:D, E:F and G:M as three blocks.

Drill sheets of Op 2: columns are found by heading text in row 3 (the account segment's name and
`<name> desc`); data from row 4; the total row at the end has empty segment values.

## Sheet `IFRS 18 Statement` (a plain sheet)

| Row | Content |
|---|---|
| 1 | A1 `=IF(COUNTIFS('IFRS 18 Mapping'!$A$10:$A$5000,"<>",'IFRS 18 Mapping'!$M$10:$M$5000,"<>Confirmed")>0,"Statement of profit or loss - draft","Statement of profit or loss")` |
| 2 | ledger, entity or `all entities`, amount type, currency, and `income positive, expenses in brackets` (Text) |
| 4 | headings: A `Category`, B `Line`, C `='IFRS 18 Mapping'!$B$1`, D `='IFRS 18 Mapping'!$B$6`, E `Mixed categories` |
| 5 on | the lines and subtotals in the order of `ifrs18-rules.md` |

A line row: A the category (exactly as in the mapping), B the line, C
`=SUMIFS('IFRS 18 Mapping'!$E$10:$E$5000,'IFRS 18 Mapping'!$H$10:$H$5000,$B5)`, D the same over
column F, E `=COUNTIFS('IFRS 18 Mapping'!$H$10:$H$5000,$B5,'IFRS 18 Mapping'!$G$10:$G$5000,"<>"&$A5)`.

A subtotal row: A empty (so no subtotal is summed twice), B the subtotal in bold, and, with
`<lines>` the rows from the first line to the last line of the statement:
- Operating profit: `=SUMIFS(C<lines>,$A<lines>,"Operating")`
- Profit before financing and income taxes: the operating profit cell `+SUMIFS(C<lines>,$A<lines>,"Investing")`
- Profit before income taxes: the cell above `+SUMIFS(C<lines>,$A<lines>,"Financing")`
- Profit from continuing operations: the cell above `+SUMIFS(C<lines>,$A<lines>,"Income taxes")`
- Profit for the year: the cell above `+SUMIFS(C<lines>,$A<lines>,"Discontinued operations")`, or
  the profit before income taxes cell plus the income taxes when there are no discontinued
  operations.

Checks, under the statement, both columns:

| Check | Formula (current column) | Must read |
|---|---|---|
| Income and expenses not on the statement | profit for the year `-('IFRS 18 Mapping'!E2+'IFRS 18 Mapping'!E3)` | 0 |
| Accounts without a line | `=COUNTIFS('IFRS 18 Mapping'!$A$10:$A$5000,"<>",'IFRS 18 Mapping'!$H$10:$H$5000,"")` | 0 |
| Lines mixing categories | `=SUM(E<lines>)` | 0 |
| Accounts the accountant decides | `=COUNTIF('IFRS 18 Mapping'!$M$10:$M$5000,"Accountant decides")` | reported |

## Sheet `IFRS 18 Nature` (only when an operating line is by function)

Row 3: A `Nature`, then one column per operating line of the statement (written as values in
statement order), then `Total`. Rows 4 to 8: the five natures, exactly as in mapping column I. A
cell: `=-SUMIFS('IFRS 18 Mapping'!$E$10:$E$5000,'IFRS 18 Mapping'!$I$10:$I$5000,$A4,'IFRS 18 Mapping'!$H$10:$H$5000,B$3)`,
so expenses show positive; Total `=SUM(B4:<last>4)`. A second block from row 11 for the
comparative period over column F, headed by the comparative period.

## Sheet `IFRS 18 MPM` (only when the user named measures)

One block per measure. Columns: A label, B current, C comparative, D income tax effect, E effect on
non-controlling interests, F to G the same two effects for the comparative.
1. The measure's name (bold).
2. `What it measures and why it is useful`, then the user's text, or an empty input cell.
3. `How it is calculated`, then the user's text, or an empty input cell.
4. The nearest subtotal IFRS 18 lists or requires: B and C link to that subtotal on the statement.
5. One row per adjustment: B `=-SUMIFS('IFRS 18 Mapping'!$E$10:$E$5000,'IFRS 18 Mapping'!$K$10:$K$5000,"<adjustment>")`,
   C the same over column F (adding back an expense increases the measure). An adjustment that is
   not a whole account is an input cell labelled `entered by the accountant`. D to G stay empty
   input cells.
6. The measure: `=SUM(` the subtotal row to the last adjustment row `)`.
7. `How the tax effect was determined`, an empty input cell.
8. Under the block, each adjustment's amount per statement line it sits in:
   `=-SUMIFS(<column E>,<column K>,"<adjustment>",<column H>,"<line>")` for each line its accounts
   carry.

## Sheet `IFRS 18 Bridge` (only when asked)

Comparative period. Row 3: A `IFRS 18 line`, then one column per IAS 1 line of the old statement
in its order, then `Restated`. From row 4, one row per IFRS 18 line in statement order. A cell:
`=SUMIFS('IFRS 18 Mapping'!$F$10:$F$5000,'IFRS 18 Mapping'!$H$10:$H$5000,$A4,'IFRS 18 Mapping'!$J$10:$J$5000,B$3)`;
Restated `=SUM` of the row, and beside it its difference to the statement's comparative for that
line (must read 0). Under the lines: `Total` (sum of each column), `Previously presented` (a link to
the old statement's cell when it shows the comparative period, else the published figure the user
gives, in this sheet's sign convention), and `Difference` (Total minus Previously presented, must
read 0 in every column). An account that fits no IAS 1 line gets `Not on the IAS 1 statement`, its
own column, which is a finding to report.

## Before you report

- Mapping sheet refresh `DONE` with no cell left without an answer.
- Control total Difference (mapping E5, F5) is 0: otherwise accounts are missing from the mapping.
- Every check under the statement reads 0 in both columns, and the bridge differences read 0.
- Name the checks that do not, with the amount; never present the statement as complete then.
