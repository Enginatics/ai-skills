# Scorecard formulas (Excel 365)

`<x>` stands for a column's data range on its `Src_` sheet, row 3 to the last data row (row 2 holds
the headers). Inputs are absolute references to the `Scoring Model` cells. Every per-supplier
column is one formula spilling over the supplier list in `Supplier Metrics!A3#`; a blank or an
error scores 0 (`IFERROR(--x,0)`), since a blank ranks above every number in a `>n` test.

**Supplier list** (A3), the union of the sources' supplier names:
```
=LET(n,VSTACK(Src_Holds!<tp>,Src_Invoices!<vendor>,Src_PriceVariance!<supplier>,…),
 k,TRIM(UPPER(n)),SORT(UNIQUE(FILTER(k,k<>""))))
```
A source that is *no rows* or *not scored* is left out of the `VSTACK`.

**Invoices in the window**, expense reports excluded:
```
=COUNTIFS(Src_Invoices!<vendor>,A3#,Src_Invoices!<type>,"<>"&<expense report type>)
```

**Invoices on hold**, each invoice once (the report has one row per hold):
```
=LET(p,UNIQUE(HSTACK(Src_Holds!<unit>,TRIM(UPPER(Src_Holds!<tp>)),Src_Holds!<invoice>)),
 MAP(A3#,LAMBDA(s,SUM(--(INDEX(p,,2)=s)))))
```

**Hold severity points**, key = `Hold Type` for a supplier site hold, else `Hold Code`, looked up in
the severity table on `Scoring Model` (1 when not listed):
```
=LET(t,TRIM(UPPER(Src_Holds!<tp>)),
 key,IF(Src_Holds!<hold type>="Supplier Site Hold",Src_Holds!<hold type>,Src_Holds!<hold code>),
 sev,XLOOKUP(key,<severity keys>,<severity values>,1),
 MAP(A3#,LAMBDA(s,SUM(FILTER(sev,t=s,0)))))
```

**Highest variance % above PO price** (Oracle Fusion; on Oracle EBS compute the % from the two base
prices first), reversals left out:
```
=LET(t,TRIM(UPPER(Src_PriceVariance!<supplier>)),v,IFERROR(--Src_PriceVariance!<variance percent>,0),
 ok,Src_PriceVariance!<reversal><>"Yes",MAP(A3#,LAMBDA(s,MAX(0,FILTER(v,(t=s)*ok,0)))))
```

**Measure score**, a value against its cap, 0-100 (never `MIN`, which folds a spill into one
value); a rate below the minimum invoice count scores 0:
```
=100*IF(<measure>#>=<cap>,1,<measure>#/<cap>)
=IF(<invoices>#<<min invoices>,0,100*IF(<rate>#>=<cap>,1,<rate>#/<cap>))
```

**Component** = the average of its measure scores. **Total** = Σ weight × component ÷ 100 over the
scored components; the maximum is the sum of their weights. **Band**:
`=IF(<total>#>=<high>,"High",IF(<total>#>=<medium>,"Medium","Low"))`.

**Reasons**, the components at or above the reason threshold, each with its numbers:
```
=MAP(<holds>#,<invoices on hold>#,<invoices>#,…,LAMBDA(h,ih,inv,…,
 TEXTJOIN("; ",TRUE,IF(h>=<reason min>,ih&" of "&inv&" invoices on hold",""),…)))
```
