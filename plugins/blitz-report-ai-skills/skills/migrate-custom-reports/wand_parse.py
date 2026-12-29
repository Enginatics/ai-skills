"""Inventory of Excel4apps Reports Wand workbooks: python wand_parse.py <workbook or folder> [--gather <CONV folder>] [--out <folder>]

A Wand workbook holds no SQL. Each output sheet is filled by one =RW_Run_Report() formula, which names the concurrent program
(the report's SQL is in that program's definition in EBS), its parameters and the filters the workbook adds, and writes into
the sheet's range e4awand_oracle_rw: title, status line (the formula), field names (hidden), one more hidden row, headings, data.
The inventory is what the converted report has to reproduce; the SQL comes from the converter's gather (<PROG>_wand.sql).

Writes to --out (default: a folder wand_inventory next to the input):
  wand_inventory.md   per call: program, parameters, filters, filter logic, columns with their headings, sheets reading the output
  wand_calls.json     the same as data
  programs.txt        SHORT_NAME|title per program, the input of a migration tracker
and prints the short names as the semicolon separated list the converter's Concurrent Program Short Name parameter takes.
--gather checks every program against the gathered folder: SQL present, parameters of the .ldt, fields missing from the select list.
A folder of FNDLOAD downloads (<PROG>.ldt, afcpprog.lct) works as well: the SQL is then written to <PROG>_wand.sql from the .ldt.
"""
import argparse
import json
import pathlib
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
RANGE_NAME = "e4awand_oracle_rw"
# argument positions of RW_Run_Report, counted from 1
ARG_PARAMETERS, ARG_FILTERS, ARG_LOGIC, ARG_CAPTION = range(6, 15), range(15, 25), 25, 28


def col_number(letters):
    n = 0
    for c in letters:
        n = n * 26 + ord(c) - 64
    return n


def col_letters(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


class Sheet:
    def __init__(self, name, state, root, strings):
        self.name, self.state, self.cells, self.formulas = name, state, {}, {}
        self.hidden_rows, self.hidden_cols = set(), set()
        for c in root.iter(M + "col"):
            if c.get("hidden") in ("1", "true"):
                self.hidden_cols.update(range(int(c.get("min")), int(c.get("max")) + 1))
        for row in root.iter(M + "row"):
            if row.get("hidden") in ("1", "true"):
                self.hidden_rows.add(int(row.get("r")))
            for c in row.iter(M + "c"):
                m = re.match(r"([A-Z]+)(\d+)", c.get("r"))
                key = (int(m[2]), col_number(m[1]))
                f, v, i = c.find(M + "f"), c.find(M + "v"), c.find(M + "is")
                if f is not None and f.text:
                    self.formulas[key] = f.text
                if i is not None:
                    self.cells[key] = "".join(t.text or "" for t in i.iter(M + "t"))
                elif v is not None and v.text is not None:
                    self.cells[key] = strings[int(v.text)] if c.get("t") == "s" else v.text


def read_workbook(path):
    z = zipfile.ZipFile(path)
    names = set(z.namelist())
    strings = []
    if "xl/sharedStrings.xml" in names:
        strings = ["".join(t.text or "" for t in si.iter(M + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml"))]
    targets = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    root = ET.fromstring(z.read("xl/workbook.xml"))
    sheets, ranges = [], {}
    for s in root.find(M + "sheets"):
        part = "xl/" + targets[s.get(R + "id")].replace("/xl/", "")
        if part.startswith("xl/worksheets/") and part in names:
            sheets.append(Sheet(s.get("name"), s.get("state") or "visible", ET.fromstring(z.read(part)), strings))
    for d in root.iter(M + "definedName"):
        m = re.fullmatch(r"(.+)!\$([A-Z]+)\$(\d+):\$([A-Z]+)\$(\d+)", d.text or "")
        if d.get("name") == RANGE_NAME and m:
            ranges[m[1].strip("'").replace("''", "'")] = (int(m[3]), col_number(m[2]), int(m[5]), col_number(m[4]))
    return sheets, ranges


def split_args(text):
    """top-level arguments of a function call's argument text"""
    args, cur, depth, quoted = [], "", 0, None
    for c in text:
        if quoted:
            quoted = None if c == quoted else quoted
        elif c in "\"'":
            quoted = c
        elif c == "(":
            depth += 1
        elif c == ")":
            if depth == 0:
                break
            depth -= 1
        elif c == "," and depth == 0:
            args.append(cur.strip())
            cur = ""
            continue
        cur += c
    return args + [cur.strip()]


def calls(formula, name):
    return [split_args(formula[m.end():]) for m in re.finditer(re.escape(name) + r"\(", formula)]


def resolve(arg, sheet, sheets):
    """value, cell and label (the text left of or above the cell) of an argument"""
    if not arg:
        return {"value": None}
    if arg.startswith('"') and arg.endswith('"'):
        return {"value": arg[1:-1].replace('""', '"')}
    m = re.fullmatch(r"(?:('(?:[^']|'')+'|[\w.]+)!)?\$?([A-Z]{1,3})\$?(\d+)", arg)
    if not m:
        return {"value": arg}
    if m[1]:
        name = m[1].strip("'").replace("''", "'")
        sheet = next((s for s in sheets if s.name == name), None)
        if sheet is None:
            return {"value": None, "cell": arg}
    row, col = int(m[3]), col_number(m[2])
    label = next((sheet.cells[(row, c)] for c in range(col - 1, max(col - 4, 0), -1) if sheet.cells.get((row, c), "").strip()), None) or sheet.cells.get((row - 1, col))
    return {"value": sheet.cells.get((row, col)), "cell": f"{sheet.name}!{m[2]}{m[3]}", "label": label.strip().rstrip(":") if label else None}


def caption_parameters(caption):
    """parameter names and values in the status line the last run wrote: PROG || A=1, B= || WHERE ..."""
    parts = [p.strip() for p in (caption or "").split("||")]
    for p in parts[1:]:
        if "=" in p and not p.upper().startswith("WHERE"):
            return re.findall(r"(?:^|, )([^=,]+)=((?:(?!, [^=,]+=).)*)", p)
    return []


def parse_call(args, sheet, cell, sheets, ranges):
    arg = lambda n: args[n - 1] if len(args) >= n else ""
    target = resolve(arg(4), sheet, sheets)
    out_name = (target.get("cell") or sheet.name + "!A1").rsplit("!", 1)[0]
    call = {"program": resolve(arg(1), sheet, sheets)["value"], "title": resolve(arg(2), sheet, sheets)["value"],
            "formula_cell": f"{sheet.name}!{col_letters(cell[1])}{cell[0]}", "output_sheet": out_name,
            "status_line": sheet.cells.get(cell), "parameters": [], "filters": [], "columns": [], "rows": None}
    named = caption_parameters(resolve(arg(ARG_CAPTION), sheet, sheets)["value"])
    for i, n in enumerate(ARG_PARAMETERS):
        p = resolve(arg(n), sheet, sheets)
        if arg(n) or i < len(named):
            p.update({"position": i + 1, "name": named[i][0].strip() if i < len(named) else None})
            call["parameters"].append(p)
    for i, n in enumerate(ARG_FILTERS):
        for f in calls(arg(n), "RW_Run_Report_Filter"):
            v = resolve(f[2] if len(f) > 2 else "", sheet, sheets)
            v.update({"number": i + 1, "field": resolve(f[0], sheet, sheets)["value"], "operator": resolve(f[1], sheet, sheets)["value"] if len(f) > 1 else None})
            call["filters"].append(v)
    call["filter_logic"] = resolve(arg(ARG_LOGIC), sheet, sheets)["value"]
    out = next((s for s in sheets if s.name == out_name), None)
    if out and out_name in ranges:
        top, left, bottom, right = ranges[out_name]
        fields, headings = top + 2, top + 4
        for c in range(left, right + 1):
            field, heading = out.cells.get((fields, c)), out.cells.get((headings, c))
            if field or heading:
                call["columns"].append({"column": col_letters(c), "field": field, "heading": heading, "hidden": c in out.hidden_cols,
                                        "extra": out.formulas.get((fields + 1, c)) or out.cells.get((fields + 1, c))})
        # the range ends one row below the data
        call["rows"] = sum(any((r, c) in out.cells for c in range(left, right + 1)) for r in range(headings + 1, bottom + 1))
        call["row_range"] = bottom - headings - 1
        call["added_formulas"] = [f"{col_letters(c)}{r}: {t[:120]}" for (r, c), t in sorted(out.formulas.items()) if "RW_Run_Report" not in t][:20]
    call["readers"] = sorted({s.name for s in sheets if s.name != out_name for t in s.formulas.values()
                              if "RW_Run_Report" not in t and (out_name + "!" in t or f"'{out_name}'!" in t)})
    return call


def select_list(sql):
    """aliases and column names of the outermost select list, compared without case, blanks and underscores"""
    m = re.search(r"\bselect\b(.*)", sql, re.I | re.S)
    names, depth, item = set(), 0, ""
    for t in re.findall(r"'(?:[^']|'')*'|\"[^\"]*\"|[(),]|[\w$#.]+|\s+|.", m[1] if m else "", re.S):
        if depth == 0 and (t == "," or t.lower() == "from"):
            last = re.search(r"\"([^\"]*)\"\s*$|([\w$#]+)\s*$", item)
            if last:
                names.add(fold(last[1] or last[2]))
            item = ""
            if t != ",":
                break
            continue
        depth += {"(": 1, ")": -1}.get(t, 0)
        item += t
    return names


def fold(name):
    return re.sub(r"[\s_]", "", name or "").lower()


def ldt_segments(path):
    """parameters of an afcpprog.lct download as {sequence: (prompt, default value)}"""
    text = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    string = r'"((?:[^"\\]|\\.)*)"'
    unescape = {"n": "\n", "t": "\t", "\n": ""}
    segments = {}
    for block in re.findall(r"BEGIN DFF_SEGMENT .*?END DFF_SEGMENT", text, re.S):
        values = {k: re.sub(r"\\(.)", lambda m: unescape.get(m[1], m[1]), v, flags=re.S)
                  for k, v in re.findall(r"^\s*(COLUMN_SEQ_NUM|FORM_LEFT_PROMPT|DEFAULT_VALUE)\s*=\s*" + string, block, re.S | re.M)}
        segments[int(values["COLUMN_SEQ_NUM"])] = values.get("FORM_LEFT_PROMPT", ""), values.get("DEFAULT_VALUE", "")
    return segments


def check_gather(call, gather):
    folder = gather / (call["program"] or "")
    if not folder.is_dir():
        folder = gather
    sql, ldt = folder / f"{call['program']}_wand.sql", folder / f"{call['program']}.ldt"
    segments = ldt_segments(ldt) if ldt.is_file() else {}
    source = "gathered"
    if not sql.is_file():
        text = "".join(v for n, (_, v) in sorted(segments.items()) if 900 <= n <= 998)
        if text:
            sql.write_text(text, encoding="utf-8")
            source = "written from the .ldt"
    out = [f"SQL: {source}, {sql.stat().st_size} bytes" if sql.is_file() else "SQL: NOT gathered"]
    if segments:
        out.append("Parameters in the .ldt: " + (", ".join(p for n, (p, _) in sorted(segments.items()) if n < 900) or "none"))
    if sql.is_file():
        names = select_list(sql.read_text(encoding="utf-8", errors="replace"))
        used = {c["field"] for c in call["columns"] if c["field"]} | {f["field"] for f in call["filters"] if f["field"]}
        missing = sorted(u for u in used if fold(u) not in names)
        out.append("Workbook fields not in the select list: " + (", ".join(missing) or "none"))
    return out


def cell_text(v):
    return "" if v is None else str(v).replace("|", "\\|").replace("\n", " ")


def markdown(workbooks):
    out = ["# Reports Wand workbook inventory", ""]
    for w in workbooks:
        out += [f"## {w['workbook']}", ""]
        for c in w["calls"]:
            out += [f"### {c['output_sheet']}: {c['program']}", "", f"- Title: {c['title']}", f"- Formula: {c['formula_cell']}", f"- Status line: `{(c['status_line'] or '').strip()}`",
                    f"- Rows in the workbook: {c['rows']} (range for {c.get('row_range')})"]
            out += [f"- Read by sheets: {', '.join(c['readers'])}"] if c["readers"] else []
            out += [f"- {g}" for g in c.get("gather", [])] + [""]
            if c["parameters"]:
                out += ["| Parameter | Name | Label | Cell | Value |", "|---|---|---|---|---|"]
                out += [f"| {p['position']} | {cell_text(p.get('name'))} | {cell_text(p.get('label'))} | {cell_text(p.get('cell'))} | {cell_text(p.get('value'))} |" for p in c["parameters"]] + [""]
            if c["filters"]:
                out += ["| Filter | Field | Operator | Value | Cell | Label |", "|---|---|---|---|---|---|"]
                out += [f"| {f['number']} | {cell_text(f['field'])} | {cell_text(f['operator'])} | {cell_text(f.get('value'))} | {cell_text(f.get('cell'))} | {cell_text(f.get('label'))} |" for f in c["filters"]]
                out += ["", f"Filter logic: {c['filter_logic'] or 'all filters (AND)'}", ""]
            if c["columns"]:
                out += ["| Column | Field | Heading | Hidden | Row below the field names |", "|---|---|---|---|---|"]
                out += [f"| {x['column']} | {cell_text(x['field'])} | {cell_text(x['heading'])} | {'Yes' if x['hidden'] else ''} | {cell_text(x['extra'])} |" for x in c["columns"]] + [""]
            if c.get("added_formulas"):
                out += ["Formulas the user added on the output sheet:", ""] + [f"- `{f}`" for f in c["added_formulas"]] + [""]
        if w["other_sheets"]:
            out += [f"Other sheets: {', '.join(w['other_sheets'])}", ""]
    return "\n".join(out)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("source", type=pathlib.Path)
    a.add_argument("--gather", type=pathlib.Path)
    a.add_argument("--out", type=pathlib.Path)
    a = a.parse_args()
    files = sorted(p for p in a.source.rglob("*") if p.is_file() and not p.name.startswith("~$")) if a.source.is_dir() else [a.source]
    workbooks, skipped = [], []
    for f in files:
        if f.suffix.lower() in (".xls", ".xlsb"):
            skipped.append(f"{f.name}: save it as .xlsx first")
        if f.suffix.lower() not in (".xlsx", ".xlsm"):
            continue
        sheets, ranges = read_workbook(f)
        found = [parse_call(args, s, cell, sheets, ranges) for s in sheets for cell, t in sorted(s.formulas.items()) for args in calls(t, "RW_Run_Report")]
        # an output range without its formula (replaced by its value): the status line still names the program, parameters and filters
        for name in sorted(set(ranges) - {c["output_sheet"] for c in found}):
            sheet, (top, left, _, _) = next(s for s in sheets if s.name == name), ranges[name]
            status = sheet.cells.get((top + 1, left), "")
            if "||" not in status:
                skipped.append(f"{f.name}: sheet {name} holds Reports Wand output, but neither the formula nor the status line that names its program")
                continue
            call = parse_call([f'"{status.split("||")[0].strip()}"', f'"{sheet.cells.get((top, left), "")}"', "", "A1"], sheet, (top + 1, left), sheets, ranges)
            call["parameters"] = [{"position": i, "name": n.strip(), "value": v} for i, (n, v) in enumerate(caption_parameters(status), 1)]
            call["formula_cell"] += " (formula replaced by its value, filters only in the status line)"
            found.append(call)
        if not found:
            skipped.append(f"{f.name}: no Reports Wand output")
            continue
        if a.gather:
            for c in found:
                c["gather"] = check_gather(c, a.gather)
        workbooks.append({"workbook": f.name, "calls": found, "other_sheets": [s.name + (" (hidden)" if s.state != "visible" else "") for s in sheets if s.name not in {c["output_sheet"] for c in found}]})
    out = a.out or (a.source if a.source.is_dir() else a.source.parent) / "wand_inventory"
    out.mkdir(parents=True, exist_ok=True)
    programs = {}
    for w in workbooks:
        for c in w["calls"]:
            programs.setdefault(c["program"], c["title"])
    (out / "wand_inventory.md").write_text(markdown(workbooks), encoding="utf-8")
    (out / "wand_calls.json").write_text(json.dumps(workbooks, indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "programs.txt").write_text("".join(f"{p}|{t}\n" for p, t in programs.items()), encoding="utf-8")
    for w in workbooks:
        for c in w["calls"]:
            print(f"{w['workbook']} | {c['output_sheet']} | {c['program']} | {len(c['parameters'])} parameters, {len(c['filters'])} filters, {len(c['columns'])} columns, {c['rows']} rows")
            for g in c.get("gather", []):
                print("  " + g)
    for s in skipped:
        print("SKIPPED " + s)
    print(f"\nConcurrent Program Short Name for the converter ({len(programs)} programs):\n" + ";".join(programs))
    print(f"\nwrote {out}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
