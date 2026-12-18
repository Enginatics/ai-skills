#!/usr/bin/env python
"""Check an Excel workbook (.xlsx, .xlsm, .xltx, .xltm) for the defects that make Excel refuse or repair it,
or that break other readers such as openpyxl and pandas.

Checks: zip entries and CRC, content types, relationships, the workbook's content type against the file
extension, element order, sheet and defined names, styles, shared strings, cell order, references, styles,
types and values, the dimension, columns, merged cells, hyperlinks, data validation lists, conditional
formats, tables, pivot tables, the calculation chain, chart references, and an openpyxl load.

Usage:
  python xlsx_check.py [--excel] [--no-openpyxl] [--max N] <file> [<file>...]

  --excel        also open each file in a separate hidden Excel (Windows): an error when Excel refuses
                 the file or would have to repair it (with its alerts off, Excel refuses such a file)
  --no-openpyxl  skip the openpyxl load, which runs whenever openpyxl is installed
  --max N        print at most N findings of one kind per part (default 10)

Exit code: 0 no errors (warnings allowed), 1 errors, 2 a file is not a readable zip package.
Python 2.7 and 3, standard library only.
"""
from __future__ import print_function

import argparse
import io
import os
import posixpath
import re
import struct
import subprocess
import sys
import tempfile
import warnings
import zipfile
import zlib

try:
    import xml.etree.cElementTree as ET
except ImportError:
    import xml.etree.ElementTree as ET
try:
    from urllib.parse import unquote
except ImportError:
    from urllib import unquote

PY2 = sys.version_info[0] == 2
MAX_ROW, MAX_COL = 1048576, 16384
MAIN_NS = ('http://schemas.openxmlformats.org/spreadsheetml/2006/main', 'http://purl.oclc.org/ooxml/spreadsheetml/main')
SML = 'application/vnd.openxmlformats-officedocument.spreadsheetml.'
MAIN_CT = {
    '.xlsx': SML + 'sheet.main+xml',
    '.xlsm': 'application/vnd.ms-excel.sheet.macroEnabled.main+xml',
    '.xltx': SML + 'template.main+xml',
    '.xltm': 'application/vnd.ms-excel.template.macroEnabled.main+xml',
}
# relationship type (last path segment) -> content type its target must carry
REL_CT = {
    'worksheet': SML + 'worksheet+xml',
    'chartsheet': SML + 'chartsheet+xml',
    'sharedStrings': SML + 'sharedStrings+xml',
    'styles': SML + 'styles+xml',
    'theme': 'application/vnd.openxmlformats-officedocument.theme+xml',
    'table': SML + 'table+xml',
    'pivotTable': SML + 'pivotTable+xml',
    'pivotCacheDefinition': SML + 'pivotCacheDefinition+xml',
    'pivotCacheRecords': SML + 'pivotCacheRecords+xml',
    'calcChain': SML + 'calcChain+xml',
    'comments': SML + 'comments+xml',
    'drawing': 'application/vnd.openxmlformats-officedocument.drawing+xml',
    'chart': 'application/vnd.openxmlformats-officedocument.drawingml.chart+xml',
    'vmlDrawing': 'application/vnd.openxmlformats-officedocument.vmlDrawing',
    'vbaProject': 'application/vnd.ms-office.vbaProject',
}
ORDER = {
    'worksheet': ('sheetPr dimension sheetViews sheetFormatPr cols sheetData sheetCalcPr sheetProtection protectedRanges '
                  'scenarios autoFilter sortState dataConsolidate customSheetViews mergeCells phoneticPr conditionalFormatting '
                  'dataValidations hyperlinks printOptions pageMargins pageSetup headerFooter rowBreaks colBreaks '
                  'customProperties cellWatches ignoredErrors smartTags drawing legacyDrawing legacyDrawingHF drawingHF '
                  'picture oleObjects controls webPublishItems tableParts extLst').split(),
    'workbook': ('fileVersion fileSharing workbookPr workbookProtection bookViews sheets functionGroups externalReferences '
                 'definedNames calcPr oleSize customWorkbookViews pivotCaches smartTagPr smartTagTypes webPublishing '
                 'fileRecoveryPr webPublishObjects extLst').split(),
    'styleSheet': 'numFmts fonts fills borders cellStyleXfs cellXfs cellStyles dxfs tableStyles colors extLst'.split(),
}
REPEATABLE = set(['conditionalFormatting'])
CELL_RX = re.compile(r'^\$?([A-Z]{1,3})\$?([0-9]{1,7})$')
QUOTED_SHEET_RX = re.compile(r"'((?:[^']|'')+)'!")
PLAIN_SHEET_RX = re.compile(r"(?<![\w.#\]'\"])([^\W\d][\w.]*(?::[^\W\d][\w.]*)?)!", re.U)
STRING_RX = re.compile(r'"(?:[^"]|"")*"')
ESCAPE_RX = re.compile(r'_x([0-9A-Fa-f]{4})_')
BAD_SHEET_CHARS = set('[]:*?/\\')

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(errors='backslashreplace')


def out(text):
    if PY2 and not isinstance(text, str):
        text = text.encode('utf-8')
    print(text)
    sys.stdout.flush()


def ln(tag):
    return tag[tag.rfind('}') + 1:]


def in_main_ns(tag):
    return tag[1:tag.rfind('}')] in MAIN_NS


def rid(el):
    for key, value in el.attrib.items():
        if key.endswith('}id') and 'relationships' in key:
            return value
    return None


def col_num(letters):
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


def col_letters(n):
    s = ''
    while n:
        n, rem = divmod(n - 1, 26)
        s = chr(65 + rem) + s
    return s


def parse_cell(ref):
    m = CELL_RX.match(ref.upper()) if ref else None
    if not m:
        return None
    row, col = int(m.group(2)), col_num(m.group(1))
    return (row, col) if 1 <= row <= MAX_ROW and 1 <= col <= MAX_COL else None


def parse_range(ref):
    """(r1, c1, r2, c2) of a cell or range reference, None when invalid."""
    parts = (ref or '').split(':')
    if len(parts) == 1:
        a = parse_cell(parts[0])
        return a and (a[0], a[1], a[0], a[1])
    if len(parts) == 2:
        a, b = parse_cell(parts[0]), parse_cell(parts[1])
        if a and b and a[0] <= b[0] and a[1] <= b[1]:
            return (a[0], a[1], b[0], b[1])
    return None


def range_text(r):
    return '%s%d:%s%d' % (col_letters(r[1]), r[0], col_letters(r[3]), r[2])


def overlap(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def inside(a, b):
    return b[0] <= a[0] and a[2] <= b[2] and b[1] <= a[1] and a[3] <= b[3]


def int_attr(el, name, default=None):
    value = el.get(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return 'invalid'


def rich_text(el):
    """Text of a shared string item or inline string, without phonetic runs."""
    parts = []
    for ch in el:
        name = ln(ch.tag)
        if name == 't':
            parts.append(ch.text or '')
        elif name == 'r':
            parts.extend(t.text or '' for t in ch if ln(t.tag) == 't')
    return ''.join(parts)


def unescape(name):
    return ESCAPE_RX.sub(lambda m: (unichr if PY2 else chr)(int(m.group(1), 16)), name)  # noqa: F821


def sheet_refs(formula):
    """Sheet names a formula refers to, external references left out."""
    text = STRING_RX.sub('""', formula or '')
    names = [m.group(1).replace("''", "'") for m in QUOTED_SHEET_RX.finditer(text)]
    names += [m.group(1) for m in PLAIN_SHEET_RX.finditer(text)]
    result = []
    for name in names:
        if not name.startswith('['):
            result.extend(name.split(':'))
    return result


class Report(object):
    def __init__(self, max_per_kind):
        self.max = max_per_kind
        self.errors = self.warnings = 0
        self.seen = {}

    def add(self, level, part, kind, msg):
        if level == 'ERROR':
            self.errors += 1
        else:
            self.warnings += 1
        key = (level, part, kind)
        self.seen[key] = self.seen.get(key, 0) + 1
        if self.seen[key] <= self.max:
            out('%s %s: %s' % (level, part, msg))

    def error(self, part, kind, msg=None):
        self.add('ERROR', part, kind, msg or kind)

    def warn(self, part, kind, msg=None):
        self.add('WARNING', part, kind, msg or kind)

    def flush(self):
        for (level, part, kind), n in sorted(self.seen.items()):
            if n > self.max:
                out('%s %s: %d more of: %s' % (level, part, n - self.max, kind))


class Package(object):
    def __init__(self, path, zf, rep):
        self.path, self.zf, self.rep = path, zf, rep
        self.info, self.lower, self.bad_crc, self.unreadable, self.parsed = {}, {}, set(), set(), set()
        for zi in zf.infolist():
            name = zi.filename
            if name.endswith('/'):
                continue
            if '\\' in name:
                rep.error(name, 'backslash in part name', 'part name contains a backslash, which Excel does not resolve')
            if name in self.info:
                rep.error(name, 'duplicate zip entry', 'the zip holds this part twice')
            elif name.lower() in self.lower:
                rep.error(name, 'part name case', 'part name differs from %s only in case' % self.lower[name.lower()])
            self.info[name] = zi
            self.lower.setdefault(name.lower(), name)
        for name in sorted(self.info):
            try:
                f = zf.open(self.info[name])
                try:
                    while f.read(1 << 20):
                        pass
                finally:
                    f.close()
            except Exception as e:
                if 'CRC' in str(e):
                    self.bad_crc.add(name)
                    rep.error(name, 'zip CRC', 'zip CRC-32 does not match the data (%s); zip libraries such as Python\'s refuse the part' % e)
                else:
                    self.unreadable.add(name)
                    rep.error(name, 'zip entry unreadable', 'cannot be decompressed: %s' % e)

    def find(self, name):
        return self.lower.get(name.lower())

    def raw_read(self, name):
        zi = self.info[name]
        with open(self.path, 'rb') as f:
            f.seek(zi.header_offset)
            header = f.read(30)
            name_len, extra_len = struct.unpack('<HH', header[26:30])
            f.seek(zi.header_offset + 30 + name_len + extra_len)
            data = f.read(zi.compress_size)
        return zlib.decompressobj(-15).decompress(data) if zi.compress_type == zipfile.ZIP_DEFLATED else data

    def open(self, name):
        if name in self.bad_crc:
            return io.BytesIO(self.raw_read(name))
        return self.zf.open(self.info[name])

    def parse(self, name):
        self.parsed.add(name)
        if name in self.unreadable:
            return None
        try:
            f = self.open(name)
            try:
                return ET.parse(f).getroot()
            finally:
                f.close()
        except Exception as e:
            self.rep.error(name, 'XML not well-formed', 'XML is not well-formed: %s' % e)
            return None

    def iterparse(self, name):
        """Start and end events of a part, with the depth of the element's parent on end events."""
        self.parsed.add(name)
        if name in self.unreadable:
            return
        f = self.open(name)
        depth = 0
        try:
            for event, el in ET.iterparse(f, events=('start', 'end')):
                if event == 'start':
                    depth += 1
                    yield event, el, depth
                else:
                    depth -= 1
                    yield event, el, depth
        except Exception as e:
            self.rep.error(name, 'XML not well-formed', 'XML is not well-formed: %s' % e)
        finally:
            f.close()


def check_order(rep, part, root_name, children):
    order = ORDER[root_name]
    last, seen = -1, set()
    for name in children:
        if name not in order:
            continue
        idx = order.index(name)
        if idx < last:
            rep.error(part, 'element order', '<%s> stands after <%s>; Excel requires the schema order' % (name, order[last]))
        elif name in seen and name not in REPEATABLE:
            rep.error(part, 'element repeated', '<%s> occurs more than once' % name)
        last = max(last, idx)
        seen.add(name)


def check_content_types(pkg, rep):
    name = pkg.find('[Content_Types].xml')
    if not name:
        rep.error('[Content_Types].xml', 'missing', 'the package has no [Content_Types].xml')
        return {}, {}
    root = pkg.parse(name)
    defaults, overrides = {}, {}
    for el in (root if root is not None else []):
        if ln(el.tag) == 'Default':
            ext = (el.get('Extension') or '').lower()
            if ext in defaults:
                rep.error(name, 'duplicate Default', 'Default for extension %s occurs twice' % ext)
            defaults[ext] = el.get('ContentType')
        elif ln(el.tag) == 'Override':
            key = unquote(el.get('PartName') or '').lstrip('/').lower()
            if key in overrides:
                rep.error(name, 'duplicate Override', 'Override for /%s occurs twice' % key)
            overrides[key] = el.get('ContentType')
    for key in sorted(overrides):
        if key not in pkg.lower:
            rep.warn(name, 'Override for a missing part', 'Override for /%s, which the package does not contain' % key)
    return defaults, overrides


def check_relationships(pkg, rep):
    """{source part: {id: (type, target part or None, external target)}}"""
    rels = {}
    for name in sorted(pkg.info):
        parts = name.split('/')
        if not name.endswith('.rels') or len(parts) < 2 or parts[-2] != '_rels':
            continue
        source = posixpath.join(posixpath.dirname(posixpath.dirname(name)), posixpath.basename(name)[:-5])
        if source and not pkg.find(source):
            rep.warn(name, 'relationships of a missing part', 'relationships of %s, which the package does not contain' % source)
        root = pkg.parse(name)
        entries = rels.setdefault(pkg.find(source) or source, {})
        for el in (root if root is not None else []):
            if ln(el.tag) != 'Relationship':
                continue
            rel_id, rel_type, target = el.get('Id'), el.get('Type') or '', el.get('Target') or ''
            if rel_id in entries:
                rep.error(name, 'duplicate relationship id', 'relationship id %s occurs twice' % rel_id)
            if el.get('TargetMode') == 'External':
                entries[rel_id] = (rel_type, None, target)
                continue
            if target.startswith('/'):
                resolved = target[1:]
            else:
                resolved = posixpath.normpath(posixpath.join(posixpath.dirname(source), target))
            resolved = unquote(resolved)
            actual = pkg.find(resolved)
            if not actual:
                (rep.warn if rel_type.endswith('/calcChain') else rep.error)(name, 'relationship target missing', 'relationship %s (%s) points to %s, which the package does not contain'
                          % (rel_id, rel_type.rsplit('/', 1)[-1], resolved))
            entries[rel_id] = (rel_type, actual, target)
    return rels


def rel_targets(rels, source, kind):
    return [target for rel_type, target, _ in rels.get(source, {}).values() if rel_type.rsplit('/', 1)[-1] == kind and target]


def check_reachability(pkg, rep, rels):
    seen, todo = set(), ['']
    while todo:
        source = todo.pop()
        for _, target, _ in rels.get(source, {}).values():
            if target and target not in seen:
                seen.add(target)
                todo.append(target)
    for name in sorted(pkg.info):
        if name not in seen and not name.endswith('.rels') and name.lower() != '[content_types].xml':
            rep.warn(name, 'unreferenced part', 'no relationship refers to this part')


def check_styles(pkg, rep, part):
    """Counts of cellXfs and dxfs; None counts when there is no styles part."""
    if not part:
        return None, 0
    root = pkg.parse(part)
    if root is None:
        return None, 0
    check_order(rep, part, 'styleSheet', [ln(ch.tag) for ch in root if in_main_ns(ch.tag)])
    groups = dict((ln(ch.tag), ch) for ch in root if in_main_ns(ch.tag))

    def items(group, child):
        el = groups.get(group)
        result = [ch for ch in el if ln(ch.tag) == child] if el is not None else []
        if el is not None and el.get('count') is not None and int_attr(el, 'count') != len(result):
            rep.warn(part, 'count attribute', '<%s count="%s"> holds %d entries' % (group, el.get('count'), len(result)))
        return result

    numfmts = set(int_attr(el, 'numFmtId') for el in items('numFmts', 'numFmt'))
    fonts, fills, borders = len(items('fonts', 'font')), len(items('fills', 'fill')), len(items('borders', 'border'))
    style_xfs, cell_xfs, dxfs = len(items('cellStyleXfs', 'xf')), items('cellXfs', 'xf'), len(items('dxfs', 'dxf'))
    if not cell_xfs:
        rep.error(part, 'no cell formats', 'cellXfs holds no cell format')
    if len(cell_xfs) > 64000:
        rep.warn(part, 'cell format limit', '%d cell formats exceed Excel\'s 64,000' % len(cell_xfs))
    for i, xf in enumerate(cell_xfs):
        for attr, count, what in (('fontId', fonts, 'fonts'), ('fillId', fills, 'fills'), ('borderId', borders, 'borders'),
                                  ('xfId', style_xfs, 'cell style formats')):
            value = int_attr(xf, attr, 0)
            if value == 'invalid' or not 0 <= value < max(count, 1):
                rep.error(part, 'cell format reference', 'cell format %d has %s=%s, but there are %d %s' % (i, attr, xf.get(attr), count, what))
        fmt = int_attr(xf, 'numFmtId', 0)
        if fmt == 'invalid':
            rep.error(part, 'number format id', 'cell format %d has numFmtId "%s"' % (i, xf.get('numFmtId')))
        elif fmt >= 164 and fmt not in numfmts:
            rep.warn(part, 'number format missing', 'cell format %d uses numFmtId %d, which numFmts does not define' % (i, fmt))
        elif fmt >= 50 and fmt not in numfmts:
            rep.warn(part, 'locale number format', 'cell format %d uses numFmtId %d, a locale-dependent built-in format' % (i, fmt))
    return len(cell_xfs), dxfs


def stream_shared_strings(pkg, rep, part, wanted=None):
    """Number of shared strings; with wanted, also {index: text} of those indexes."""
    count, texts, unique = 0, {}, None
    for event, el, depth in pkg.iterparse(part):
        if event == 'start' and depth == 1:
            unique = el.get('uniqueCount')
        elif event == 'end' and depth == 1 and ln(el.tag) == 'si':
            if wanted is None:
                if len(rich_text(el)) > 32767:
                    rep.warn(part, 'string length', 'shared string %d is longer than Excel\'s 32,767 characters' % count)
            elif count in wanted:
                texts[count] = rich_text(el)
            count += 1
            el.clear()
    if wanted is None and unique is not None and unique != str(count):
        rep.warn(part, 'count attribute', '<sst uniqueCount="%s"> holds %d strings' % (unique, count))
    return count, texts


class Sheet(object):
    def __init__(self, name, sheet_id, state, part, kind):
        self.name, self.sheet_id, self.state, self.part, self.kind = name, sheet_id, state, part, kind
        self.formulas = set()
        self.tables = []


def check_tables(pkg, rep, sheet, rels, book):
    """Parse the sheet's tables; returns {header row: [(table, first col, last col)]}."""
    headers = {}
    for part in rel_targets(rels, sheet.part, 'table'):
        root = pkg.parse(part)
        if root is None:
            continue
        name, ref = root.get('displayName') or root.get('name') or '', parse_range(root.get('ref'))
        if ref is None:
            rep.error(part, 'table range', 'table %s has an invalid ref "%s"' % (name, root.get('ref')))
            continue
        table_id = root.get('id')
        if table_id in book['table_ids']:
            rep.error(part, 'table id', 'table id %s is used twice in the workbook' % table_id)
        book['table_ids'].add(table_id)
        if name.lower() in book['table_names']:
            rep.error(part, 'table name', 'table name %s is used twice in the workbook' % name)
        book['table_names'].add(name.lower())
        if not re.match(r'^[^\W\d][\w.]*$', name, re.U) or parse_cell(name):
            rep.error(part, 'table name', 'table name "%s" is not a valid Excel name' % name)
        columns_el = [ch for ch in root if ln(ch.tag) == 'tableColumns']
        columns = [ch for ch in columns_el[0] if ln(ch.tag) == 'tableColumn'] if columns_el else []
        if columns_el and int_attr(columns_el[0], 'count', len(columns)) != len(columns):
            rep.error(part, 'table column count', 'tableColumns count="%s" but %d columns' % (columns_el[0].get('count'), len(columns)))
        width = ref[3] - ref[1] + 1
        if len(columns) != width:
            rep.error(part, 'table column count', 'table %s spans %d columns (%s) but defines %d' % (name, width, range_text(ref), len(columns)))
        ids, names = set(), set()
        for col in columns:
            col_name = unescape(col.get('name') or '')
            if col.get('id') in ids:
                rep.error(part, 'table column id', 'column id %s occurs twice in table %s' % (col.get('id'), name))
            ids.add(col.get('id'))
            if not col_name or col_name.lower() in names:
                rep.error(part, 'table column name', 'column name "%s" is empty or occurs twice in table %s' % (col_name, name))
            names.add(col_name.lower())
        for af in root:
            if ln(af.tag) == 'autoFilter':
                af_ref = parse_range(af.get('ref'))
                if af_ref is None or not inside(af_ref, ref):
                    rep.error(part, 'table autoFilter', 'autoFilter %s lies outside table %s %s' % (af.get('ref'), name, range_text(ref)))
        table = {'part': part, 'name': name, 'ref': ref, 'columns': [unescape(c.get('name') or '') for c in columns], 'values': {}}
        sheet.tables.append(table)
        if int_attr(root, 'headerRowCount', 1) != 0:
            headers.setdefault(ref[0], []).append(table)
    for i, a in enumerate(sheet.tables):
        for b in sheet.tables[i + 1:]:
            if overlap(a['ref'], b['ref']):
                rep.error(sheet.part, 'tables overlap', 'tables %s and %s overlap' % (a['name'], b['name']))
    return headers


def check_sheet(pkg, rep, sheet, rels, n_styles, n_strings, n_dxfs, book):
    part = sheet.part
    headers = check_tables(pkg, rep, sheet, rels, book)
    children, sheet_data = [], None
    prev_row, bbox, dimension, merges, autofilter = 0, None, None, [], None
    cur_row = prev_col = 0
    for event, el, depth in pkg.iterparse(part):
        if event == 'start':
            if depth == 2:
                name = ln(el.tag)
                if in_main_ns(el.tag):
                    children.append(name)
                if name == 'sheetData':
                    sheet_data = el
            elif depth == 3 and sheet_data is not None and ln(el.tag) == 'row':
                r = int_attr(el, 'r', prev_row + 1)
                if r == 'invalid' or not 1 <= r <= MAX_ROW:
                    rep.error(part, 'row number', 'invalid row number r="%s"' % el.get('r'))
                    r = prev_row + 1
                elif r <= prev_row:
                    rep.error(part, 'row order', 'row %d follows row %d; rows must ascend' % (r, prev_row))
                cur_row, prev_row, prev_col = r, max(r, prev_row), 0
                s = int_attr(el, 's')
                if s is not None and el.get('customFormat') in ('1', 'true') and (s == 'invalid' or n_styles is None or not 0 <= s < n_styles):
                    rep.error(part, 'row style index', 'row %d has style %s, but there are %s cell formats' % (r, el.get('s'), n_styles))
            continue
        name = ln(el.tag)
        if depth == 3 and name == 'c' and sheet_data is not None:
            ref = el.get('r')
            if ref is None:
                pos = (cur_row, prev_col + 1)
            else:
                pos = parse_cell(ref)
                if pos is None:
                    rep.error(part, 'cell reference', 'invalid cell reference "%s" in row %d' % (ref, cur_row))
                    continue
            if pos[0] != cur_row:
                rep.error(part, 'cell outside its row', 'cell %s stands in row %d' % (ref, cur_row))
            elif pos[1] <= prev_col:
                rep.error(part, 'cell order', 'cell %s follows column %s; cells must ascend without duplicates' % (ref, col_letters(prev_col)))
            prev_col = max(prev_col, pos[1])
            bbox = (pos[0], pos[1], pos[0], pos[1]) if bbox is None else (
                min(bbox[0], pos[0]), min(bbox[1], pos[1]), max(bbox[2], pos[0]), max(bbox[3], pos[1]))
            s = el.get('s')
            if s is not None and s != '0':
                si = int_attr(el, 's')
                if si == 'invalid' or n_styles is None or not 0 <= si < n_styles:
                    rep.error(part, 'cell style index', 'cell %s has style %s, but there are %s cell formats' % (ref, s, n_styles or 0))
            t, v, f, inline = el.get('t', 'n'), None, None, None
            for ch in el:
                ch_name = ln(ch.tag)
                if ch_name == 'v':
                    v = ch.text or ''
                elif ch_name == 'f':
                    f = ch
                elif ch_name == 'is':
                    inline = ch
            if f is not None:
                sheet.formulas.add(pos)
                if f.text and len(f.text) > 8192:
                    rep.warn(part, 'formula length', 'formula in %s is longer than Excel\'s 8,192 characters' % ref)
            if t == 's':
                idx = int(v) if v and v.isdigit() else -1
                if not v:
                    pass
                elif n_strings is None:
                    rep.error(part, 'shared string index', 'cell %s is a shared string cell, but the workbook has no sharedStrings relationship' % ref)
                elif idx < 0 or idx >= n_strings:
                    rep.error(part, 'shared string index', 'cell %s refers to shared string %s, but there are %d' % (ref, v, n_strings))
                value = ('s', idx)
            elif t == 'inlineStr':
                value = rich_text(inline) if inline is not None else ''
            elif t == 'n':
                if v is not None:
                    try:
                        float(v)
                    except ValueError:
                        rep.error(part, 'number value', 'number cell %s holds "%s"' % (ref, v[:40]))
                value = v
            elif t == 'b':
                if v is not None and v not in ('0', '1'):
                    rep.error(part, 'boolean value', 'boolean cell %s holds "%s"' % (ref, v[:40]))
                value = v
            elif t == 'e':
                if v is not None and not v.startswith('#'):
                    rep.error(part, 'error value', 'error cell %s holds "%s"' % (ref, v[:40]))
                value = v
            elif t in ('str', 'd'):
                value = v
            else:
                rep.error(part, 'cell type', 'cell %s has unknown type t="%s"' % (ref, t))
                value = v
            if t in ('str', 'inlineStr') and value and len(value) > 32767:
                rep.warn(part, 'string length', 'text in %s is longer than Excel\'s 32,767 characters' % ref)
            for table in headers.get(pos[0], ()):
                if table['ref'][1] <= pos[1] <= table['ref'][3]:
                    table['values'][pos[1] - table['ref'][1]] = value
            continue
        if depth == 2 and name == 'row' and sheet_data is not None:
            sheet_data.clear()
            continue
        if depth != 1:
            continue
        if name == 'dimension':
            dimension = parse_range(el.get('ref'))
            if dimension is None:
                rep.error(part, 'dimension', 'invalid dimension ref "%s"' % el.get('ref'))
        elif name == 'cols':
            prev_max = 0
            for col in el:
                lo, hi = int_attr(col, 'min'), int_attr(col, 'max')
                if 'invalid' in (lo, hi) or lo is None or hi is None or not 1 <= lo <= hi <= MAX_COL:
                    rep.error(part, 'column range', 'invalid <col min="%s" max="%s">' % (col.get('min'), col.get('max')))
                    continue
                if lo <= prev_max:
                    rep.error(part, 'column order', '<col min="%d"> overlaps or precedes the previous column range' % lo)
                prev_max = hi
                style = int_attr(col, 'style', 0)
                if style == 'invalid' or style and (n_styles is None or style >= n_styles):
                    rep.error(part, 'column style index', 'columns %d-%d have style %s, but there are %s cell formats' % (lo, hi, col.get('style'), n_styles))
        elif name == 'mergeCells':
            for mc in el:
                r = parse_range(mc.get('ref'))
                if r is None:
                    rep.error(part, 'merged range', 'invalid merged range "%s"' % mc.get('ref'))
                elif r[0] == r[2] and r[1] == r[3]:
                    rep.warn(part, 'merged range', 'merged range %s covers one cell' % mc.get('ref'))
                else:
                    merges.append(r)
            if el.get('count') is not None and int_attr(el, 'count') != len(el):
                rep.warn(part, 'count attribute', '<mergeCells count="%s"> holds %d ranges' % (el.get('count'), len(el)))
            merges.sort()
            for i, a in enumerate(merges):
                for b in merges[i + 1:]:
                    if b[0] > a[2]:
                        break
                    if overlap(a, b):
                        rep.error(part, 'merged ranges overlap', 'merged ranges %s and %s overlap' % (range_text(a), range_text(b)))
        elif name == 'autoFilter':
            autofilter = parse_range(el.get('ref'))
            if autofilter is None:
                rep.error(part, 'autoFilter', 'invalid autoFilter ref "%s"' % el.get('ref'))
        elif name == 'hyperlinks':
            if len(el) > 65530:
                rep.warn(part, 'hyperlink limit', '%d hyperlinks exceed Excel\'s 65,530' % len(el))
            for hl in el:
                if parse_range(hl.get('ref')) is None:
                    rep.error(part, 'hyperlink', 'invalid hyperlink ref "%s"' % hl.get('ref'))
                link = rid(hl)
                if link is not None and link not in rels.get(part, {}):
                    rep.error(part, 'hyperlink relationship', 'hyperlink %s refers to missing relationship %s' % (hl.get('ref'), link))
                elif link is None and hl.get('location') is None:
                    rep.warn(part, 'hyperlink', 'hyperlink %s has neither a target nor a location' % hl.get('ref'))
        elif name == 'dataValidations':
            for dv in el:
                for formula in dv:
                    text = formula.text or ''
                    if ln(formula.tag) == 'formula1' and dv.get('type') == 'list' and text.startswith('"') and len(text) > 257:
                        rep.warn(part, 'validation list length', 'data validation list for %s is %d characters long; Excel accepts 255 when one is entered'
                                  % (dv.get('sqref'), len(text) - 2))
            if el.get('count') is not None and int_attr(el, 'count') != len(el):
                rep.warn(part, 'count attribute', '<dataValidations count="%s"> holds %d' % (el.get('count'), len(el)))
        elif name == 'conditionalFormatting':
            for ref in (el.get('sqref') or '').split():
                if parse_range(ref) is None:
                    rep.error(part, 'conditional format range', 'invalid conditional format range "%s"' % ref)
            for rule in el:
                dxf = int_attr(rule, 'dxfId')
                if dxf is not None and (dxf == 'invalid' or not 0 <= dxf < n_dxfs):
                    rep.error(part, 'conditional format style', 'conditional format %s uses dxfId %s, but there are %d' % (el.get('sqref'), rule.get('dxfId'), n_dxfs))
        elif name == 'tableParts':
            table_rels = set(rid(tp) for tp in el)
            for link in table_rels:
                entry = rels.get(part, {}).get(link)
                if entry is None or entry[0].rsplit('/', 1)[-1] != 'table':
                    rep.error(part, 'table relationship', 'tablePart %s does not refer to a table relationship' % link)
            if el.get('count') is not None and int_attr(el, 'count') != len(el):
                rep.warn(part, 'count attribute', '<tableParts count="%s"> holds %d' % (el.get('count'), len(el)))
        elif name in ('drawing', 'legacyDrawing', 'legacyDrawingHF'):
            if rid(el) not in rels.get(part, {}):
                rep.error(part, 'drawing relationship', '<%s> refers to missing relationship %s' % (name, rid(el)))
    if sheet_data is None and sheet.kind == 'worksheet':
        rep.error(part, 'no sheetData', 'worksheet has no <sheetData>')
    if children:
        check_order(rep, part, 'worksheet', children)
    if bbox and dimension and not inside(bbox, dimension):
        rep.error(part, 'dimension', 'dimension %s does not cover the cells, which span %s; readers that trust it, such as openpyxl in read-only mode, '
                  'miss the cells outside it' % (range_text(dimension), range_text(bbox)))
    if rel_targets(rels, part, 'table') and 'tableParts' not in children:
        rep.error(part, 'table relationship', 'the sheet relates to a table but lists no <tableParts>')
    for table in sheet.tables:
        for r in merges:
            if overlap(r, table['ref']):
                rep.error(part, 'table overlaps merged cells', 'table %s overlaps merged range %s' % (table['name'], range_text(r)))
        if autofilter and overlap(autofilter, table['ref']):
            rep.error(part, 'table overlaps autoFilter', 'sheet autoFilter %s overlaps table %s' % (range_text(autofilter), table['name']))


def check_pivots(pkg, rep, sheet, rels, caches, sheet_names, names):
    for part in rel_targets(rels, sheet.part, 'pivotTable'):
        root = pkg.parse(part)
        if root is None:
            continue
        cache_id = root.get('cacheId')
        definition = caches.get(cache_id) or (rel_targets(rels, part, 'pivotCacheDefinition') or [None])[0]
        if cache_id not in caches:
            rep.error(part, 'pivot cache', 'pivot table %s has cacheId %s, which workbook.xml does not list' % (root.get('name'), cache_id))
        cache = pkg.parse(definition) if definition else None
        if cache is None:
            continue
        fields = [ch for ch in cache if ln(ch.tag) == 'cacheFields']
        fields = [ch for ch in fields[0] if ln(ch.tag) == 'cacheField'] if fields else []
        # the items of a grouped field (dates by years, numbers by ranges) index its groupItems
        shared = []
        for field in fields:
            groups = [gi for fg in field if ln(fg.tag) == 'fieldGroup' for gi in fg if ln(gi.tag) == 'groupItems']
            items = groups or [ch for ch in field if ln(ch.tag) == 'sharedItems']
            shared.append(len(items[0]) if items else 0)
        for src in cache.iter():
            if ln(src.tag) != 'worksheetSource' or rid(src):
                continue
            if src.get('sheet') is not None and src.get('sheet').lower() not in sheet_names:
                rep.error(definition, 'pivot source', 'pivot source sheet %s does not exist' % src.get('sheet'))
            elif src.get('sheet') is None and src.get('name') and src.get('name').lower() not in names:
                rep.error(definition, 'pivot source', 'pivot source %s is neither a defined name nor a table' % src.get('name'))
        pivot_fields = [ch for ch in root if ln(ch.tag) == 'pivotFields']
        pivot_fields = [ch for ch in pivot_fields[0] if ln(ch.tag) == 'pivotField'] if pivot_fields else []
        if len(pivot_fields) != len(fields):
            rep.error(part, 'pivot field count', 'pivot table %s has %d fields, its cache %d' % (root.get('name'), len(pivot_fields), len(fields)))
        for i, pf in enumerate(pivot_fields[:len(fields)]):
            for items in pf:
                if ln(items.tag) != 'items':
                    continue
                for item in items:
                    x = int_attr(item, 'x')
                    if item.get('t') is None and x is not None and (x == 'invalid' or not 0 <= x < shared[i]):
                        rep.error(part, 'pivot item index', 'field %d of pivot table %s lists item %s, but its cache field has %d items'
                                  % (i, root.get('name'), item.get('x'), shared[i]))
        for group, child, attr in (('rowFields', 'field', 'x'), ('colFields', 'field', 'x'), ('pageFields', 'pageField', 'fld'),
                                   ('dataFields', 'dataField', 'fld')):
            for el in root:
                if ln(el.tag) != group:
                    continue
                for ch in el:
                    x = int_attr(ch, attr)
                    if ln(ch.tag) == child and not (x == -2 and attr == 'x' or x != 'invalid' and x is not None and 0 <= x < len(fields)):
                        rep.error(part, 'pivot field index', '%s of pivot table %s refers to field %s, but there are %d' % (group, root.get('name'), ch.get(attr), len(fields)))
        for el in root:
            if ln(el.tag) == 'location' and parse_range(el.get('ref')) is None:
                rep.error(part, 'pivot location', 'invalid pivot location "%s"' % el.get('ref'))


def check_file(path, opts):
    rep = Report(opts.max)
    out('xlsx_check: %s' % path)
    try:
        zf = zipfile.ZipFile(path)
    except Exception as e:
        out('ERROR %s: not a readable zip package: %s' % (path, e))
        return 2
    pkg = Package(path, zf, rep)
    defaults, overrides = check_content_types(pkg, rep)

    def content_type(name):
        base = posixpath.basename(name)
        return overrides.get(name.lower()) or ('.' in base and defaults.get(base.rsplit('.', 1)[1].lower())) or None

    for name in sorted(pkg.info):
        if name.lower() != '[content_types].xml' and content_type(name) is None:
            rep.error(name, 'no content type', 'no Default or Override in [Content_Types].xml gives this part a content type')
    rels = check_relationships(pkg, rep)
    check_reachability(pkg, rep, rels)
    for source in sorted(rels):
        for rel_type, target, _ in rels[source].values():
            expected = REL_CT.get(rel_type.rsplit('/', 1)[-1])
            if target and expected and content_type(target) != expected:
                rep.error(target, 'content type', 'content type %s, but its relationship requires %s' % (content_type(target), expected))
    main = (rel_targets(rels, '', 'officeDocument') or [None])[0]
    if not main:
        rep.error('_rels/.rels', 'no workbook', 'no officeDocument relationship to the workbook')
        return finish(rep, path)
    ext = os.path.splitext(path)[1].lower()
    if ext in MAIN_CT and content_type(main) != MAIN_CT[ext]:
        rep.error(main, 'workbook content type', 'content type %s does not match the extension %s, which needs %s; Excel refuses the file'
                  % (content_type(main), ext, MAIN_CT[ext]))
    if ext in ('.xlsx', '.xltx') and (rel_targets(rels, main, 'vbaProject') or any(n.lower().endswith('vbaproject.bin') for n in pkg.info)):
        rep.error(main, 'macros in a macro-free workbook', 'a %s file carries a VBA project' % ext)

    book = {'table_ids': set(), 'table_names': set()}
    root = pkg.parse(main)
    if root is None:
        return finish(rep, path)
    check_order(rep, main, 'workbook', [ln(ch.tag) for ch in root if in_main_ns(ch.tag)])
    groups = dict((ln(ch.tag), ch) for ch in root if in_main_ns(ch.tag))
    sheets, sheet_ids, sheet_names = [], set(), set()
    for el in (groups.get('sheets') if groups.get('sheets') is not None else []):
        name, link = el.get('name') or '', rid(el)
        if not 1 <= len(name) <= 31 or BAD_SHEET_CHARS & set(name) or name.startswith("'") or name.endswith("'"):
            rep.error(main, 'sheet name', 'sheet name "%s" is not valid in Excel' % name)
        if name.lower() in sheet_names:
            rep.error(main, 'sheet name', 'sheet name "%s" occurs twice' % name)
        if el.get('sheetId') in sheet_ids:
            rep.error(main, 'sheet id', 'sheetId %s occurs twice' % el.get('sheetId'))
        sheet_names.add(name.lower())
        sheet_ids.add(el.get('sheetId'))
        entry = rels.get(main, {}).get(link)
        kind = entry and entry[0].rsplit('/', 1)[-1]
        if not entry or not entry[1]:
            rep.error(main, 'sheet relationship', 'sheet "%s" refers to missing relationship %s' % (name, link))
            continue
        if kind not in ('worksheet', 'chartsheet', 'dialogsheet', 'xlMacrosheet', 'xlIntlMacrosheet'):
            rep.error(main, 'sheet relationship', 'sheet "%s" refers to a %s part' % (name, kind))
            continue
        sheets.append(Sheet(name, el.get('sheetId'), el.get('state', 'visible'), entry[1], kind))
    if not sheets:
        rep.error(main, 'no sheets', 'the workbook has no sheet')
    elif all(s.state != 'visible' for s in sheets):
        rep.error(main, 'no visible sheet', 'every sheet is hidden')
    for view in (groups.get('bookViews') if groups.get('bookViews') is not None else []):
        for attr in ('activeTab', 'firstSheet'):
            value = int_attr(view, attr, 0)
            if value == 'invalid' or not 0 <= value < max(len(sheets), 1):
                rep.error(main, 'workbook view', '%s="%s", but there are %d sheets' % (attr, view.get(attr), len(sheets)))
            elif attr == 'activeTab' and sheets and sheets[value].state != 'visible':
                rep.warn(main, 'workbook view', 'the active sheet "%s" is hidden' % sheets[value].name)
    names, defined = set(), []
    for el in (groups.get('definedNames') if groups.get('definedNames') is not None else []):
        local = int_attr(el, 'localSheetId')
        key = ((el.get('name') or '').lower(), local)
        if key in names:
            rep.warn(main, 'defined name', 'defined name %s occurs twice in the same scope' % el.get('name'))
        names.add(key)
        if local == 'invalid' or local is not None and not 0 <= local < len(sheets):
            rep.error(main, 'defined name', 'defined name %s has localSheetId %s, but there are %d sheets' % (el.get('name'), el.get('localSheetId'), len(sheets)))
        defined.append(el)
        for ref in sheet_refs(el.text):
            if ref.lower() not in sheet_names:
                rep.error(main, 'defined name', 'defined name %s refers to sheet "%s", which does not exist' % (el.get('name'), ref))
    caches = {}
    for el in (groups.get('pivotCaches') if groups.get('pivotCaches') is not None else []):
        entry = rels.get(main, {}).get(rid(el))
        if not entry or not entry[1]:
            rep.error(main, 'pivot cache', 'pivot cache %s refers to missing relationship %s' % (el.get('cacheId'), rid(el)))
        else:
            caches[el.get('cacheId')] = entry[1]

    styles = (rel_targets(rels, main, 'styles') or [None])[0]
    n_styles, n_dxfs = check_styles(pkg, rep, styles)
    strings = (rel_targets(rels, main, 'sharedStrings') or [None])[0]
    n_strings = stream_shared_strings(pkg, rep, strings)[0] if strings else None
    for sheet in sheets:
        if sheet.kind == 'worksheet':
            check_sheet(pkg, rep, sheet, rels, n_styles, n_strings, n_dxfs, book)
    for name in book['table_names']:
        if (name, None) in names:
            rep.error(main, 'table name', 'table name %s is also a defined name' % name)
    all_names = set(n for n, _ in names) | book['table_names']
    for sheet in sheets:
        check_pivots(pkg, rep, sheet, rels, caches, sheet_names, all_names)

    wanted = set(v[1] for s in sheets for t in s.tables for v in t['values'].values() if isinstance(v, tuple))
    texts = stream_shared_strings(pkg, rep, strings, wanted)[1] if wanted and strings else {}
    for sheet in sheets:
        for table in sheet.tables:
            for i, col_name in enumerate(table['columns']):
                value = table['values'].get(i)
                if isinstance(value, tuple):
                    value = texts.get(value[1])
                if (value or '') != col_name:
                    rep.error(table['part'], 'table header', 'header cell %s%d of table %s holds "%s", the column is named "%s"; Excel repairs the table'
                              % (col_letters(table['ref'][1] + i), table['ref'][0], table['name'], value, col_name))

    chain = (rel_targets(rels, main, 'calcChain') or [None])[0]
    if chain:
        by_id = dict((s.sheet_id, s) for s in sheets)
        sheet_id = None
        for event, el, depth in pkg.iterparse(chain):
            if event == 'end' and depth == 1 and ln(el.tag) == 'c':
                sheet_id = el.get('i', sheet_id)
                pos, sheet = parse_cell(el.get('r')), by_id.get(sheet_id)
                if sheet is None:
                    rep.error(chain, 'calcChain sheet', 'calcChain entry %s refers to sheetId %s, which does not exist' % (el.get('r'), sheet_id))
                elif pos not in sheet.formulas:
                    rep.error(chain, 'calcChain cell', 'calcChain lists %s!%s, which holds no formula; Excel repairs the file' % (sheet.name, el.get('r')))
                el.clear()

    for name in sorted(pkg.info):
        if content_type(name) == REL_CT['chart'] and name not in pkg.parsed:
            root = pkg.parse(name)
            for el in (root.iter() if root is not None else []):
                if ln(el.tag) == 'f':
                    for ref in sheet_refs(el.text):
                        if ref.lower() not in sheet_names:
                            rep.warn(name, 'chart reference', 'chart series refers to sheet "%s", which does not exist' % ref)
    for name in sorted(pkg.info):
        ct = content_type(name) or ''
        if name not in pkg.parsed and (ct.endswith('xml') or name.lower().endswith('.xml')) and 'vmlDrawing' not in ct:
            pkg.parse(name)

    if not opts.no_openpyxl:
        load_openpyxl(path, rep)
    if opts.excel:
        open_in_excel(path, rep)
    return finish(rep, path)


def load_openpyxl(path, rep):
    try:
        import openpyxl
    except ImportError:
        return
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            wb = openpyxl.load_workbook(path, read_only=True)
            for ws in wb.worksheets:
                for _ in ws.iter_rows(values_only=True):
                    pass
            wb.close()
    except Exception as e:
        rep.error('openpyxl', 'openpyxl load', 'openpyxl cannot read the file: %s: %s' % (type(e).__name__, e))


def open_in_excel(path, rep):
    if os.name != 'nt':
        rep.warn('excel', 'Excel check skipped', 'the Excel check runs only on Windows')
        return
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'xlsx_check_excel.ps1')
    fd, pid_file = tempfile.mkstemp(suffix='.pid')
    os.close(fd)
    cmd = ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', script, '-Path', os.path.abspath(path), '-PidFile', pid_file]
    try:
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300).stdout
        text = result.decode('utf-8', 'replace').strip().splitlines()
        text = text[-1] if text else 'no answer'
    except subprocess.TimeoutExpired:
        with open(pid_file) as f:
            pid = f.read().strip()
        if pid:
            subprocess.call(['taskkill', '/PID', pid, '/F'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        text = 'REFUSED Excel did not finish opening the file within 300 seconds (a dialog may be waiting)'
    finally:
        os.remove(pid_file)
    if text.startswith('REFUSED'):
        rep.error('excel', 'Excel refuses the file', 'Excel does not open the file as it is (it refuses it or would repair it): %s' % text[8:])
    elif text != 'OK':
        rep.error('excel', 'Excel check failed', text)


def finish(rep, path):
    rep.flush()
    out('%s %s: %d errors, %d warnings' % ('FAIL' if rep.errors else 'PASS', path, rep.errors, rep.warnings))
    return 1 if rep.errors else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('files', nargs='+')
    parser.add_argument('--excel', action='store_true', help='also open each file in a separate hidden Excel')
    parser.add_argument('--no-openpyxl', action='store_true', help='skip the openpyxl load')
    parser.add_argument('--max', type=int, default=10, help='findings of one kind per part to print')
    opts = parser.parse_args()
    if opts.excel and PY2:
        parser.error('--excel needs Python 3')
    return max(check_file(f, opts) for f in opts.files)


if __name__ == '__main__':
    sys.exit(main())
