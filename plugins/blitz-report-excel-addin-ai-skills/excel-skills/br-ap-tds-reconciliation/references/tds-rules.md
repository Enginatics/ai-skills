# TDS rules (br-ap-tds-reconciliation)

## Columns of JA India TDS Register used
Operating Unit, Financial Year, Quarter, Supplier, Supplier Number, Supplier Site, Supplier PAN,
PAN Effective From, PAN Entered On, TDS Vendor Type, Section, Tax, TDS Event, Invoice Number,
Invoice GL Date, Taxable Amount, TDS Rate, TDS Amount, TDS Invoice Number, TDS Invoice GL Date,
TDS Invoice Status, TDS Paid Amount, TDS Payment Date, Challan Number, Challan Date,
Certificate Number, Rolled Back.

A Supplier PAN counts only in the PAN format, five letters, four digits and a letter:
`=REGEXTEST(p,"^[A-Z]{5}[0-9]{4}[A-Z]$")`. Oracle stores
PANNOTAVBL, PANAPPLIED or PANINVALID where the supplier gave no PAN: treat those as no PAN, and
group such lines by Supplier, never by the placeholder.

TDS Amount is signed: positive for a deduction, negative where Oracle returns TDS to the supplier
(prepayment application, threshold rollback, invoice cancellation). TDS Paid Amount is signed the
same way. Sum both over all rows, rolled-back ones included: a rolled-back deduction and the row
that reverses it net to zero. Invoice Amount repeats on each section of an invoice; never sum it.

## TDS_Lines formulas (one formula per column, filled down)
- **PAN Valid** = Yes when Supplier PAN is in the PAN format (above). Every rule below that needs
  a PAN reads this column.
- **Deduction Date** = TDS Invoice GL Date, else Invoice GL Date.
- **Due Date** = `=IF(MONTH(d)=3,DATE(YEAR(d),4,30),DATE(YEAR(d),MONTH(d)+1,7))` with d the
  Deduction Date (CONFIG rule).
- **Certificate Due** = `=LET(m,MONTH(d),y,YEAR(d),IF(m<=3,DATE(y,5,31),IF(m<=6,DATE(y,7,31),IF(m<=9,DATE(y,10,31),DATE(y+1,1,31))))+15)`
  with d the Deduction Date (CONFIG rule).
- **Deposit Date** = Challan Date, else TDS Payment Date; blank while TDS Paid Amount is blank.
- **Days Late** = Deposit Date − Due Date when positive; for an unpaid line with a positive TDS
  Amount, today − Due Date when positive, else 0.
- **Deposited** = TDS Paid Amount, 0 when blank. **Not Deposited** = TDS Amount − Deposited.
- **Certified** = TDS Amount when Certificate Number is filled, else 0.
- **Deduction Line** = Yes for TDS Event Invoice Validate, Threshold Transition and Surcharge
  Calculate with Rolled Back blank; only these lines are judged for the rate.

## Normal rate (TDS_Rates)
Per Section and TDS Vendor Type, over Deduction Lines whose Supplier PAN is filled, whose PAN
Effective From is on or before the Invoice GL Date and whose TDS Rate is below the no-PAN rate:
the most frequent TDS Rate, a tie going to the higher rate so that the excess is never overstated,
and its line count. Never use MODE, which returns #N/A when no rate repeats. With r the filtered
rates: `=LET(u,UNIQUE(r),n,BYROW(u,LAMBDA(x,SUM(--(r=x)))),TAKE(SORTBY(u,n,-1,u,-1),1))`. With
fewer than 3 such lines, mark the rate Low confidence.

## PAN migration date (CONFIG)
The PAN Effective From shared by the most suppliers (counting each supplier once; a tie goes to the
earliest date), when at least 3 suppliers share it. Registrations converted into the withholding
setup all carry the conversion date, which says nothing about when the PAN was received. Show the
date and its supplier count; the user confirms or clears it.

## PAN-late test
A Deduction Line is PAN-late when TDS Rate ≥ no-PAN rate, TDS Rate > normal rate of its section
and vendor type, and Supplier PAN is filled now.
- Correct TDS = Taxable Amount × normal rate / 100; Excess = MAX(0, TDS Amount − Correct TDS).
- Confidence: **High** when PAN Effective From ≤ Invoice GL Date (the PAN was registered but
  not applied); **Medium** when PAN Effective From is later than the invoice but PAN Entered On is
  on or before the Deduction Date; **Low** otherwise, and always Low when PAN Effective From
  equals the PAN migration date.
- Proposed action, from the TDS Invoice Status and Deposited of the line:
  - not yet paid to the authority → `Correct before deposit` (reduce the TDS invoice and the
    supplier credit memo to the correct amount);
  - paid → `Report PAN in correction statement` (the supplier gets credit for the TDS in the
    quarterly return; any refund of the excess is the tax team's decision);
  - confidence Low → `Obtain PAN evidence` first, whatever the status.

## Classes (TDS_By_Supplier, per Supplier PAN or Supplier, Section, Financial Year)
The Excess of a group is the sum of its PAN_Late_Worklist lines. Tolerance from CONFIG; first
class that applies:
1. `Deducted, not deposited` — Not Deposited of the lines whose Due Date has passed > tolerance.
2. `Deposited, not deducted` — Deposited − Deducted > tolerance (TDS paid for a deduction that
   was later returned to the supplier).
3. `Deposited late` — any line with a Deposit Date and Days Late > 0.
4. `Certificate short` — TDS Amount − Certified of the lines whose Certificate Due has passed >
   tolerance.
5. `Excess rate (no PAN)` — Excess > tolerance.
6. `Not yet due` — Deducted − Deposited > tolerance.
7. `Matched`.
