# br-ifrs18-statements — sheets, formulas and checks

The formulas below assume a five-segment chart whose profile pattern is
`=br_balance("<Period>","PTD","USD","T","A",,,,,,,,"<Company (1)>","<Department (2)>","<Account (3)>","<Sub-Account (4)>","<Product (5)>")`,
with Company the balancing segment and Department the function segment. Build every formula from
YOUR ledger's pattern: the segment slots follow the chart's column order, not the display order.

On the mapping and the statement, every balance carries multiplier `"-1"`: income shows positive and
expenses negative, so every subtotal is a plain sum and profit shows positive. Say so in the reply.
On the nature sheet expenses show positive: no multiplier. Number format for amounts:
`#,##0;(#,##0);"-"`.

Lay out blocks so cells of one format sit next to each other, and write each block in one call
(a single contiguous range); several blocks can go in one operation. Set Text format on literal
period, account and segment cells before writing them (period text and account values with a
leading apostrophe), and General on cells that will hold formulas.

## Sheet `IFRS 18 Mapping` (a statement sheet of the ledger)

Criteria block, A1:B7 (labels in A):

| Row | A | B |
|---|---|---|
| 1 | Period | `Dec-27` (Text, with the `PERIOD_NAME` list marker as in br-run-fsg) |
| 2 | Amount Type | `YTD` (Text; `QTD` for a quarter) |
| 3 | Currency | the functional currency (Text) |
| 4 | Currency Type | `T` (Text) |
| 5 | Balance Type | `A` (Text) |
| 6 | Comparative Period | `=br_period_offset($B$1,-12,,"Exclude")` (General); read it back and change the offset until it returns the same period of the prior year (SKILL.md Op 1) |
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

## Sheet `IFRS 18 Statement` (a statement sheet of the ledger, with the natural accounts)

Make the sheet a statement of the ledger (br-run-fsg) before writing. Its own criteria block sits
right of the table in K4:L10 (labels in K, values in L): Period, Amount Type, Currency, Currency
Type, Balance Type (Text), Comparative Period (`=br_period_offset($L$4,<offset>,,"Exclude")` with the
offset the mapping uses), Entity (empty = whole ledger, Text). When the function comes from a
segment, column J of each account row holds its function segment value (Text).

| Row | Content |
|---|---|
| 1 | A1 `=IF(COUNTIFS('IFRS 18 Mapping'!$A$10:$A$5000,"<>",'IFRS 18 Mapping'!$M$10:$M$5000,"<>Confirmed")>0,"Statement of profit or loss - draft","Statement of profit or loss")` |
| 2 | ledger, entity or `all entities`, amount type, currency, `income positive, expenses in brackets`, and that the balances are calculated per natural account (Text) |
| 4 | headings: A `Category`, B `Account`, C `Description`, D `=$L$4`, E `=$L$9`, F `Mixed categories`, G `Status`, H `Mapped line`, I `Misplaced` |
| 5 on | the lines, each followed by its account rows, and the subtotals, in the order of `ifrs18-rules.md` |

A line row (bold, light fill): A the category (exactly as in the mapping), C the line, D
`=SUM(` its account rows `)` (a line without accounts: `=SUMIFS('IFRS 18 Mapping'!$E$10:$E$5000,'IFRS 18 Mapping'!$H$10:$H$5000,$C<row>)`),
E the same for the comparative, F
`=COUNTIFS('IFRS 18 Mapping'!$H$10:$H$5000,$C<row>,'IFRS 18 Mapping'!$G$10:$G$5000,"<>"&$A<row>)`.

An account row (indented description, A empty so no amount is summed twice): B the account (Text),
C `='IFRS 18 Mapping'!C<mapping row>` (the description), D
`=br_balance($L$4,$L$5,$L$6,$L$7,$L$8,,,,,"-1",,,$L$10,"",$B<row>,"","")`, E the same with `$L$9`,
G the mapping Status `=INDEX('IFRS 18 Mapping'!$M$10:$M$5000,<match>)`, H the mapping Line
`=INDEX('IFRS 18 Mapping'!$H$10:$H$5000,<match>)`, I `=IF($H<row>=$C$<line row>,0,1)`, with
`<match>` = `MATCH($B<row>,'IFRS 18 Mapping'!$A$10:$A$5000,0)`, or, when the function comes from a
segment, `MATCH(1,('IFRS 18 Mapping'!$A$10:$A$5000=$B<row>)*('IFRS 18 Mapping'!$B$10:$B$5000=$J<row>),0)`.
Lookups, not values, so a Line changed on the mapping shows up as Misplaced. Account rows are
written once per mapping row, grouped under the line the mapping gives it, sorted by account. Put
`$J<row>` in the function segment's slot instead of `""` only when the function comes from a
segment.

A subtotal row: A empty, C the subtotal in bold with a top border, D and E, with `<lines>` the rows
from the first line to the row above the subtotal:
- Operating profit: `=SUMIFS(D<lines>,$A<lines>,"Operating")`
- Profit before financing and income taxes: the operating profit cell `+SUMIFS(D<lines>,$A<lines>,"Investing")`
- Profit before income taxes: the cell above `+SUMIFS(D<lines>,$A<lines>,"Financing")`
- Profit from continuing operations: the cell above `+SUMIFS(D<lines>,$A<lines>,"Income taxes")`
- Profit for the year: the cell above `+SUMIFS(D<lines>,$A<lines>,"Discontinued operations")`, or
  the profit before income taxes cell plus the income taxes when there are no discontinued
  operations.

Checks, under the statement (rounded to cents), both columns:

| Check | Formula (current column) | Must read |
|---|---|---|
| Income and expenses not on the statement | `=ROUND(` profit for the year `-('IFRS 18 Mapping'!E2+'IFRS 18 Mapping'!E3),2)` | 0 |
| Accounts without a line | `=COUNTIFS('IFRS 18 Mapping'!$A$10:$A$5000,"<>",'IFRS 18 Mapping'!$H$10:$H$5000,"")` | 0 |
| Lines mixing categories | `=SUM(F<lines>)` | 0 |
| Mapped accounts not listed on the statement | `=COUNTA('IFRS 18 Mapping'!$A$10:$A$5000)-COUNTA(B<first account row>:B<last account row>)` | 0 |
| Accounts listed under a different line than mapped | `=SUM(I<first account row>:I<last account row>)` | 0 |
| Accounts the accountant decides | `=COUNTIF('IFRS 18 Mapping'!$M$10:$M$5000,"Accountant decides")` | reported |

Flag a check that is not 0 with a conditional format. After the checks, a note that the
classification is a proposal for the accountant. A Line or Category changed on the mapping moves
the line totals at once, but not the position of the account row: the Misplaced check flags it.
Refresh the statement sheet after writing it.

## Sheet `IFRS 18 Nature` (only when an operating line is by function; a statement sheet of the ledger)

Make the sheet a statement of the ledger. Criteria block K3:L9 (labels in K, values in L): Period,
Amount Type, Currency, Currency Type, Balance Type (Text), Comparative Period (the same offset as
the mapping), Entity (empty = whole ledger, Text).

Matrix, current period rows 3 to 9 and comparative rows 11 to 17: row 3 (and 11) A the period
(`=$L$3`, `=$L$8`), then one column per operating line of the statement (written as values in
statement order), then `Total`. Rows 4 to 8 (12 to 16): the five natures, exactly as in mapping
column I; Total row below. A cell: `=SUMIFS($E$<d0>:$E$200,$A$<d0>:$A$200,$A4,$B$<d0>:$B$200,B$3)`
over the detail list below (current column `$E`, comparative column `$F`, both absolute so the
formula fills across the line columns), so expenses show positive; Total `=SUM(B4:<last>4)`.

Detail list from row 21 (heading row 21, data from `<d0>` = row 22): A Nature and B Line, each
`=INDEX('IFRS 18 Mapping'!$I$10:$I$5000,MATCH($C22,'IFRS 18 Mapping'!$A$10:$A$5000,0))` (column I
for the nature, H for the line), C the account (Text, one row per account tagged with a nature on
the mapping), D the description (the same lookup on column C), E
`=br_balance($L$3,$L$4,$L$5,$L$6,$L$7,,,,,,,,$L$9,"",$C22,"","")`, F the same with `$L$8`. When the
function comes from a segment, G holds the account row's function segment value (Text) and `$G22`
goes in that segment's slot, and the lookups match account and function value as on the statement.

Checks below the list, both must read 0: tagged accounts missing from the list
`=COUNTIFS('IFRS 18 Mapping'!$A$10:$A$5000,"<>",'IFRS 18 Mapping'!$I$10:$I$5000,"<>")-COUNTA(C<d0>:C<last>)`;
and the matrix total less the sum of the listed accounts, per period
(`=ROUND(<Total column>9-SUM(E<d0>:E<last>),2)` and `=ROUND(<Total column>17-SUM(F<d0>:F<last>),2)`). A new tagged
account needs a new row in the list. Refresh the sheet after writing it.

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

- Mapping, statement and nature sheet refreshes `DONE` with no cell left without an answer.
- Control total Difference (mapping E5, F5) is 0: otherwise accounts are missing from the mapping.
- Every check under the statement and under the nature list reads 0 in both columns, and the
  bridge differences read 0.
- Name the checks that do not, with the amount; never present the statement as complete then.
