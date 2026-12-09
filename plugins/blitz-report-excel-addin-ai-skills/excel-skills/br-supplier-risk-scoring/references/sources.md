# Sources per edition

Headers are matched case-insensitively (row 2 of a report sheet). Dates as `YYYY-MM-DD`; a list
of several values is one multi-value parameter (`Name=A,B,C`). `<scope>` is the list of operating
units or business units from Step 2, `<from>` the first day of the window, `<to>` today.

## Oracle EBS

| Sheet | Report | Parameters | Columns used |
|---|---|---|---|
| `Src_Holds` | `AP Invoice on Hold` | `Operating Unit=<scope>`; with no scope named, every value of the parameter's list of values (an omitted Operating Unit takes the user's default operating unit) | `Operating Unit`, `Trading Partner`, `Invoice Number`, `Hold Type`, `Hold Code`, `Hold Name` |
| `Src_Invoices` | `AP Invoice Audit Listing` | `Operating Unit=<scope>`; `Begin Invoice Date=<from>` | `Operating Unit`, `Vendor Name`, `Vendor Number`, `Invoice Number`, `Invoice Date`, `Invoice Type` |
| `Src_PriceVariance` | `PO Invoice Price Variance` | `Operating Unit=<scope>`; `Ledger` = every value of its list of values (the default is one ledger); `Period From` = the period holding `<from>`, `Period To` = the current period, both as named in their list of values | `Operating Unit`, `Vendor`, `Invoice Num`, `Entry Type`, `Invoice Base Price`, `PO Base Price` |
| `Src_BankChanges` | `IBY Supplier Bank Account Changes` | `Changed From=<from>`; `Changed To=<to>` | `Supplier`, `Supplier Number`, `Change Date`, `Change`, `Attribute`, `Change Request Status` |
| `Src_Delivery` | `PO Vendor Service Performance Analysis` | `Operating Unit=<scope>`; `Creation Date From=<from>`; `Creation Date To=<to>` | `Vendor Name`, `Vendor Number`, `Quantity Ordered`, `Quantity Received`, `Quantity Rejected`, `Quantity Past Due`, `Quantity Late` |

- Bank account changes: a material change is a row whose `Change` is `Account Created`,
  `Account Assigned` or `Change Request`, or `Account Updated` with `Attribute` `Account Number`.
  The report lists account number changes only where Oracle AuditTrail audits them; otherwise an
  `Account Updated` row has no `Attribute` and is not material. A rejected request is a
  `Change Request` row whose `Change Request Status` is `Rejected`, `Change Rejected` or
  `Verification Failed`; Oracle EBS deletes a request once it is approved or rejected, so say that
  this measure sees only the requests still on file.
- Price variance: one row per invoice distribution. Leave out rows whose `Entry Type` is the
  reversal; variance % = (`Invoice Base Price` − `PO Base Price`) ÷ `PO Base Price` × 100, both in
  ledger currency.
- Delivery: one row per purchase order shipment created in the window. Late share = Σ
  `Quantity Late` ÷ Σ `Quantity Received`; past due share = Σ `Quantity Past Due` ÷ Σ
  `Quantity Ordered`; rejected share = Σ `Quantity Rejected` ÷ Σ `Quantity Received`. Late is
  measured against each shipment's own receipt tolerance.

## Oracle Fusion

| Sheet | Report | Parameters | Columns used |
|---|---|---|---|
| `Src_Holds` | `AP Invoice on Hold` | `Business Unit=<scope>` only when the user named one; otherwise none (all business units) | `Business Unit`, `Trading Partner`, `Invoice Number`, `Hold Type`, `Hold Code`, `Hold Name` |
| `Src_Invoices` | `AP Invoice Audit Listing` | `Business Unit=<scope>`; `Begin Invoice Date=<from>` | `Business Unit`, `Vendor Name`, `Vendor Number`, `Invoice Number`, `Invoice Date`, `Invoice Type` |
| `Src_PriceVariance` | `PO Invoice Price Variance` | `Business Unit=<scope>`; `Accounting Date From=<from>`; `Accounting Date To=<to>` | `Business Unit`, `Supplier`, `Supplier Number`, `Invoice Number`, `Reversal`, `Variance Percent` |
| `Src_BankChanges` | `IBY Supplier Bank Account Changes` | `Changed From=<from>`; `Changed To=<to>` | `Supplier`, `Supplier Number`, `Change Date`, `Change`, `Attribute`, `Change Request Status` |
| `Src_Delivery` | `PO Supplier Delivery Performance` | `Procurement Business Unit` and `Receiving Organization` = every value of their lists of values (procurement business units are not the invoicing ones); `Receipt Date From=<from>`; `Receipt Date To=<to>`; `Early/Late Tolerance Days` = the CONFIG value (default 3); `Summary Level=Supplier` | `Supplier`, `Supplier Number`, `Ordered Quantity`, `Received Quantity`, `Rejected Quantity`, `Returned Quantity`, `Open Quantity`, `On Time Pct` |

- Do not use `AP Invoices and Lines` here: it returned no rows for a business unit whose audit
  listing returned thousands. Do not run the delivery report at `Summary Level=Schedule`: it
  returned no rows where the supplier level returned rows.
- Price variance: one row per invoice distribution; leave out rows whose `Reversal` says Yes. Use
  `Variance Percent` (blank where the PO price is zero).
- Bank account changes: a material change is a row whose `Change` is `Account Created`,
  `Account Assigned`, `Primary Account Changed` or `Change Request`, or `Account Updated` with
  `Attribute` `Account Number`, `IBAN`, `Bank`, `Branch` or `SWIFT Code`. A rejected or withdrawn
  request is a `Change Request` row whose `Change Request Status` is `Rejected` or `Withdrawn`.
- Delivery: one row per business unit, receiving organization and supplier. Late share = Σ((100 −
  `On Time Pct`) × `Received Quantity`) ÷ Σ `Received Quantity`; undelivered share = Σ
  `Open Quantity` ÷ Σ `Ordered Quantity`; rejected share = Σ(`Rejected Quantity` +
  `Returned Quantity`) ÷ Σ `Received Quantity`. On time means received within the tolerance days of
  the promised date, early or late. When `On Time Pct` is blank on every row, score the other two
  measures and say so.

## Both editions

- Supplier key: the supplier name (`Trading Partner`, `Vendor Name`, `Vendor`, `Supplier`), trimmed
  and in capitals; the holds report has no supplier number. Show the number from `Src_Invoices`.
- `AP Invoice on Hold` has one row per hold: count invoices on hold as distinct (operating unit or
  business unit, `Trading Partner`, `Invoice Number`).
- `Invoice Type` is shown in the session language: the corrections are the types meaning credit
  memo, debit memo and prepayment; expense reports are left out.

### Hold severity
`Hold Type` is `Invoice Hold`, `Scheduled Payment Hold` or `Supplier Site Hold`; `Hold Code` is the
untranslated code of an invoice hold. List every hold code found on `Scoring Model` with its
severity, editable: 3 for `VENDOR`, `PRICE` and `QUALITY`; 2 for hold type `Supplier Site Hold` and
codes `QTY ORD`, `QTY REC`, `MAX QTY ORD`, `MAX QTY REC`; 1 for the rest.
