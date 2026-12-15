"""Draft a Blitz Upload from each gathered WebADI integrator definition: content XML, upload procedure, review notes.

usage: python webadi_upload.py <gathered folder | integrator folder | <INTEGRATOR>_integrator.ldt> --abbr <ABBR>
       [--package XXEN_<ABBR>_UPLOAD] [--out <folder>] [--views <file>] [--force]

Per integrator that uploads data, into <out>/<INTEGRATOR>/ (default: the integrator's own folder):
  <Upload_Name>.xml             the upload definition; rewritten on every run from the definition and <INTEGRATOR>_upload.json
  <Upload_Name>_column_headings.xml  the upload's column heading rules, when it has any; rewritten on every run
  <INTEGRATOR>_procedure.sql    the upload procedure draft; written once, then finished by hand (--force rewrites it)
  UPLOAD_NOTES_<INTEGRATOR>.md  what was generated and every point to decide or verify
Into <out>:
  uploads_Custom_Uploads_<ABBR>.xml                  every upload in one import file
  uploads_Custom_Uploads_<ABBR>_column_headings.xml  the column heading rules of every upload: import it after the uploads file,
                                                     since the import skips a rule whose upload does not exist yet
  upload_views.sql              prints <INTEGRATOR>=<upload view name> per upload; run it on the build instance, pass the output as --views
  <package>.pks, <package>.pkb  with --package: the package assembled from the procedure files, $view$ replaced by the view names

<INTEGRATOR>_upload.json holds the builder's decisions, so that a rerun keeps them:
  {"name": "...", "description": "...", "version_comments": "...", "upload_mode_default": "C", "layouts": ["<layout code>"],
   "sql": "<main SQL>", "success_sql": "...", "order_by": "...",
   "success_source": {"from": "<table the upload writes> <alias>", "where": "<join of xu to its row, (+) on the table's side>",
                      "columns": {"<UPLOAD COLUMN>": "<expression, such as nvl(<alias>.<column>,xu.<upload column>)>"}},
   "assignments": "responsibility", "lint_ignore": ["<rule id> <reason>"],
   "flex_columns": {"<FLEXFIELD GROUP>": "<prefix of the flexfield's own columns, such as GLOBAL_ATTRIBUTE>"},
   "columns": {"<INTERFACE COLUMN>": {"name": "...", "heading": "...", "type": "Char|Number|Date|DateTime|LOV custom", "lov": "<SQL>", "free_text": true,
               "default": "...", "required": true, "read_only": true, "hidden": true, "sheet": true, "drop": true, "template": false}},
   "extra_columns": [{"name": "...", "heading": "...", "type": "Char", "hidden": true, "read_only": true, "default": "...", "after": "<column name>"}],
   "parameters": {"<WebADI parameter>": {"name": "...", "type": "...", "lov": "<SQL>", "default": "...", "required": true, "drop": true,
                  "expression": "<SQL expression that replaces the parameter everywhere>"}}}
free_text makes a column's list a pick list that accepts other values, for a column whose API or importer accepts values outside the list.
success_source builds the Success SQL from the table the upload wrote; assignments writes the responsibilities of the responsibilities file as
Responsibility assignments (default: Function assignments only); lint_ignore writes a documented suppression comment for ${CLAUDE_PLUGIN_ROOT}/scripts/lint_upload_xml.py.
A column is headed by the prompt its WebADI sheet shows (heading names another one) and a flexfield segment column by its segment names.
flex_columns names the columns a descriptive flexfield is defined on when they are not ATTRIBUTE<n>: the segment lists, the validation
and the headings read the flexfield definition by these names.
"""
import argparse
import hashlib
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import webadi_fad as F  # noqa: E402
from webadi_fad import a, ref, walk  # noqa: E402

RESERVED = set('''ACCESS ADD ALL ALTER AND ANY AS ASC AUDIT BETWEEN BY CHAR CHECK CLUSTER COLUMN COMMENT COMPRESS CONNECT CREATE CURRENT DATE DECIMAL
DEFAULT DELETE DESC DISTINCT DROP ELSE EXCLUSIVE EXISTS FILE FLOAT FOR FROM GRANT GROUP HAVING IDENTIFIED IMMEDIATE IN INCREMENT INDEX INITIAL INSERT
INTEGER INTERSECT INTO IS LEVEL LIKE LOCK LONG MAXEXTENTS MINUS MLSLABEL MODE MODIFY NOAUDIT NOCOMPRESS NOT NOWAIT NULL NUMBER OF OFFLINE ON ONLINE
OPTION OR ORDER PCTFREE PRIOR PUBLIC RAW RENAME RESOURCE REVOKE ROW ROWID ROWNUM ROWS SELECT SESSION SET SHARE SIZE SMALLINT START SUCCESSFUL SYNONYM
SYSDATE TABLE THEN TO TRIGGER UID UNION UNIQUE UPDATE USER VALIDATE VALUES VARCHAR VARCHAR2 VIEW WHENEVER WHERE WITH
ACTION STATUS MESSAGE RUN_ID UPLOAD_ROW UPLOAD_ROWID ROW_ID MODIFIED_COLUMNS'''.split())
FLEX_PLACEHOLDER = {'DESCFLEX', 'KEYFLEX', 'KEYFLEXID', 'ACCTFLEX'}
FLEX_SEGMENT = {'DESCFLEXSEG', 'KEYFLEXSEG', 'KEYFLEXIDSEG'}
UPLOAD_MODE_LOV = ("select xxen_upload.action_create id, xxen_upload.action_meaning(xxen_upload.action_create) value, null description from dual union all\n"
                   "select xxen_upload.action_create||','||xxen_upload.action_update id, xxen_upload.action_meaning(xxen_upload.action_create)||', '||xxen_upload.action_meaning(xxen_upload.action_update) value, null description from dual")
YES_LOV = "select 'Y' id, xxen_util.meaning('Y','YES_NO',0) value, null description from dual"
SQL_TYPES = {'Number': 'number', 'Date': 'date', 'DateTime': 'date'}
FRAMEWORK_HEADINGS = {'action', 'status', 'message', 'modified columns', 'upload row'}
# cell comment of a descriptive flexfield segment column: the segment that uses the column in each context
DFF_COMMENT = '''select
'(Context) '||initcap(y.application_column_name)||': '||listagg(y.entry,', ') within group (order by y.sort_key) comments
from
(
select
x.application_column_name,
x.entry,
x.sort_key,
sum(lengthb(x.entry)+2) over (order by x.sort_key) len
from
(
select
fdfcu.application_column_name,
decode(fdfc.descriptive_flex_context_code,'Global Data Elements','(Global)','('||fdfc.descriptive_flex_context_code||')')||' '||fdfcu.form_left_prompt entry,
decode(fdfc.descriptive_flex_context_code,'Global Data Elements','1','2'||fdfc.descriptive_flex_context_code) sort_key
from
fnd_descr_flex_contexts fdfc,
fnd_descr_flex_col_usage_vl fdfcu
where
fdfc.application_id={app} and
fdfc.descriptive_flexfield_name='{dff}' and
fdfc.enabled_flag='Y' and
fdfc.application_id=fdfcu.application_id and
fdfc.descriptive_flexfield_name=fdfcu.descriptive_flexfield_name and
fdfc.descriptive_flex_context_code=fdfcu.descriptive_flex_context_code and
fdfcu.enabled_flag='Y' and
fdfcu.application_column_name='{column}'
) x
) y
where
y.len<=3900
group by
y.application_column_name'''
# heading of each descriptive flexfield segment column: the prompts of the segments that use it, the global one first
DFF_RULE = '''select
{target} column_name,
case when lengthb(z.heading)>xxen_report.max_column_length then substrb(z.heading,1,xxen_report.max_column_length-4)||'(..)' else z.heading end translation
from
(
select
y.application_column_name,
{label}||listagg(y.form_left_prompt,', ') within group (order by y.sort_key) heading
from
(
select
x.application_column_name,
x.form_left_prompt,
x.sort_key,
sum(lengthb(x.form_left_prompt)+2) over (partition by x.application_column_name order by x.sort_key) len
from
(
select
fdfcu.application_column_name,
fdfcu.form_left_prompt,
min(decode(fdfc.descriptive_flex_context_code,'Global Data Elements','1','2'||fdfc.descriptive_flex_context_code)) sort_key
from
fnd_descr_flex_contexts fdfc,
fnd_descr_flex_col_usage_vl fdfcu
where
fdfc.application_id={app} and
fdfc.descriptive_flexfield_name='{dff}' and
fdfc.enabled_flag='Y' and
fdfc.application_id=fdfcu.application_id and
fdfc.descriptive_flexfield_name=fdfcu.descriptive_flexfield_name and
fdfc.descriptive_flex_context_code=fdfcu.descriptive_flex_context_code and
fdfcu.enabled_flag='Y' and
fdfcu.application_column_name {columns}
group by
fdfcu.application_column_name,
fdfcu.form_left_prompt
) x
) y
where
y.len<=3800
group by
y.application_column_name
) z'''
KFF_RULE = '''select
{target} column_name,
fifsv.form_left_prompt translation
from
fnd_id_flex_segments_vl fifsv
where
fifsv.application_id={app} and
fifsv.id_flex_code='{kff}' and
fifsv.id_flex_num={num} and
fifsv.enabled_flag='Y\''''


def esc(s):
    return (s or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace("'", '&apos;').replace('"', '&quot;')


def guid(*parts):
    return hashlib.md5(':'.join(parts).encode('utf-8')).hexdigest().upper()


def words(name):
    """The heading a column gets without a translation: its name in words."""
    return ' '.join(w[:1].upper() + w[1:].lower() for w in name.split('_') if w)


def sql_text(s):
    """A SQL string literal; a colon before a letter is written as chr(58), since a rule's SQL is searched for binds."""
    return re.sub(r':(?=\w)', "'||chr(58)||'", "'" + s.replace("'", "''") + "'")


def ident(text, limit=30):
    s = re.sub(r'[^A-Za-z0-9]+', '_', text or '').strip('_').upper()
    if s and s[0].isdigit():
        s = 'C_' + s
    return s[:limit].rstrip('_')


def lower_code(sql):
    """SQL outside its string literals in lower case, without spaces around comparison operators and after commas."""
    def code(t):
        t = re.sub(r'\s+', ' ', t.lower()).replace('!=', '<>')
        t = re.sub(r' ?(<>|<=|>=|=|<|>) ?', r'\1', t)
        return re.sub(r' ?, ?', ',', t)
    return ''.join(p if i % 2 else code(p) for i, p in enumerate(re.split(r"('(?:[^']|'')*')", sql or ''))).strip()


def table_alias(name):
    parts = [p for p in name.split('.')[-1].lower().split('_') if p]
    al = ''.join(p[0] for p in parts)
    return parts[0][:2] + al[1:] if al.upper() in RESERVED | {'AT'} or len(al) < 2 else al


def simple(name):
    return bool(re.fullmatch(r'[A-Za-z][A-Za-z0-9_$#]*', name or ''))


def split_where(text):
    """(conditions, order by) of a WebADI additional where clause; a rownum limit only shortens the list WebADI shows and is dropped."""
    t = re.sub(r'\s+', ' ', text or '').strip()
    order = ''
    m = re.search(r'\border\s+by\b(?![^()]*\))', t, re.I)
    if m:
        t, order = t[:m.start()].strip(), t[m.end():].strip()
    t = re.sub(r'^where\b', '', t, flags=re.I).strip()
    limited = bool(re.search(r'\brownum\s*<=?\s*\d+', t, re.I))
    t = re.sub(r'\s*\band\s+rownum\s*<=?\s*\d+', '', t, flags=re.I)
    t = re.sub(r'^rownum\s*<=?\s*\d+\s*(and\b)?', '', t, flags=re.I).strip()
    return t, order, limited


SQL_WORDS = set('and or not in is null like between exists sysdate rownum trunc nvl nvl2 decode case when then else end to_char to_date to_number upper lower substr instr userenv true false escape all any'.split())


def qualify(where, alias):
    """Bare column names of a where clause without a subquery, qualified with the table alias; literals, tokens, functions, named arguments and qualified names stay."""
    if not where or re.search(r'\bselect\b', where, re.I):
        return where
    word = lambda m: m.group(1) if m.group(1).lower() in SQL_WORDS else f'{alias}.{m.group(1)}'
    return ''.join(x if x.startswith("'") else re.sub(r'(?<![.\w$:#])([A-Za-z][\w#]*)(?![\w$#])(?!\s*(?:[.(]|=>))', word, x) for x in re.split(r"('(?:[^']|'')*')", where))


GENERIC_FUNCTIONS = ('BNE_ADI_CREATE_DOCUMENT', 'BNE_CREATE_DOCUMENT')


class Names:
    """Upload column names: at most 30 bytes, 26 for a number or date (its _CHR twin), unique including the twins."""

    def __init__(self):
        self.used = set()

    def free(self, name, typed):
        twin = name[:26] + '_CHR'
        return bool(name) and name not in RESERVED and name not in self.used and (not typed or twin not in self.used)

    def take(self, wanted, fallback, typed):
        limit = 26 if typed else 30
        cands = [ident(wanted, limit), ident(re.sub(r'^P_', '', fallback or '', flags=re.I), limit), ident('C_' + (fallback or 'COLUMN'), limit)]
        name = next((c for c in cands if self.free(c, typed)), None)
        n = 2
        while not name:
            c = f'{cands[0] or cands[1]}'[:limit - len(str(n)) - 1] + f'_{n}'
            name, n = (c if self.free(c, typed) else None), n + 1
        self.used.add(name)
        if typed:
            self.used.add(name[:26] + '_CHR')
        return name


class Upload:
    def __init__(self, integ, abbr, over):
        self.g, self.abbr, self.over, self.todo = integ, abbr.upper(), over, []
        g = integ
        self.intf = next(i for i in g.interfaces if a(i, 'UPLOAD_TYPE') not in ('4', ''))
        if sum(1 for i in g.interfaces if a(i, 'UPLOAD_TYPE') not in ('4', '')) > 1:
            self.todo.append('the integrator has more than one upload interface: only the first is converted, build the others by hand')
        self.icode = self.intf['keys'][-1]
        self.kind, self.target, self.args = g.api(self.intf)
        self.cols = [c for c in g.columns(self.intf) if c['enabled']]
        self.byseq = {c['seq']: c for c in self.cols}
        self.byname = {c['name'].upper(): c for c in self.cols}
        self.commit = g.commit_rows()[0]
        base = re.sub(r'\s+(import|upload|integrator)$', '', g.name.strip(), flags=re.I)
        self.name = over.get('name') or f'{base} Upload'
        self.guid = guid(self.abbr, g.code, 'upload')
        self.proc = over.get('procedure') or 'upload_' + ident(re.sub(rf'^({"|".join(map(re.escape, g.prefixes)) or "~"})[A-Z0-9]*_', '', g.code, flags=re.I).replace('_XINTG', ''), 23).lower()
        self.names = Names()
        self.parameters()
        self.layout_model()
        self.column_model()
        self.lists()
        self.mapped = {}
        self.download()
        self.headings()

    # upload parameters: document parameters and upload page parameters the user sets
    def parameters(self):
        g, po = self.g, self.over.get('parameters', {})
        self.params, self.pexpr = [], {}
        defn = {a(d, 'PARAM_NAME'): d for d in g.defns.values()}
        wanted = [(n, 'document') for n in g.document_parameters()]
        wanted += [(n, 'upload page') for n, _, vis, _ in g.uploader() if vis == 'Y' and n.lower() not in ('bne:rows', 'bne:validation', 'bne:import', 'bne:commitrows')]
        for name, source in wanted:
            o, d = po.get(name, {}), defn.get(name)
            if o.get('expression'):
                self.pexpr[name.lower()] = o['expression']
            if o.get('drop') or o.get('expression'):
                continue
            label = o.get('name') or a(d, 'PROMPT_LEFT') or re.sub(r'^bne:', '', name).replace('_', ' ').title()
            dt, vt, vv = a(d, 'DATATYPE'), a(d, 'VAL_TYPE'), a(d, 'VAL_VALUE')
            p = {'webadi': name, 'source': source, 'name': label, 'bind': 'p_' + ident(label, 28).lower(), 'type': {'2': 'Number', '3': 'Date', '5': 'DateTime'}.get(dt, 'Char'),
                 'lov': None, 'lov_name': None, 'required': a(d, 'DEFAULT_REQUIRED_FLAG') == 'Y', 'default': None}
            dflt = a(d, 'DEFAULT_STRING') or a(d, 'DEFAULT_STRING_TRANS') or a(d, 'DEFAULT_NUMBER')
            if dt == '4':
                p['type'], p['lov_name'], p['lov'] = 'LOV', ('Yes', '8E2FF36EDEA679D2E0530100007F1FF2'), YES_LOV
                p['default'] = 'Y' if a(d, 'DEFAULT_BOOLEAN_FLAG') == 'Y' else None
                self.todo.append(f'parameter `{label}` is a WebADI checkbox ({"checked" if p["default"] else "unchecked"} by default): it passes Y or blank; check which values the importer expects')
            elif vt == '3' and vv:
                p['type'] = 'LOV custom'
                p['lov'] = f"select\nflvv.lookup_code id,\nflvv.meaning value,\nflvv.description\nfrom\nfnd_lookup_values_vl flvv\nwhere\nflvv.lookup_type='{vv}' and\nflvv.security_group_id=0 and\nflvv.enabled_flag='Y'\norder by\nflvv.meaning"
                p['default'] = dflt or None
            elif vt and vt != '1':
                self.todo.append(f'parameter `{label}` is validated by `{vv}` (WebADI validation type {vt}, a value set when 2): give it that list of values')
                p['default'] = dflt or None
            elif dflt:
                p['default'] = dflt
            if not d:
                self.todo.append(f'parameter `{label}` (`{name}`) has no definition in the export: decide its type and list, or derive the value in the procedure and drop it')
            for k in ('type', 'lov', 'default', 'required'):
                if k in o:
                    p[k] = o[k]
            if 'lov' in o:
                p['lov_name'] = None
                p['type'] = o.get('type', 'LOV custom')
            self.params.append(p)
        self.pbyname = {p['webadi'].lower(): p for p in self.params}
        self.page_cols = []
        for p in self.params:
            if p['source'] == 'upload page':
                self.page_cols.append({'col': self.names.take(p['name'], p['webadi'], False), 'ctype': 'Char', 'hidden': True, 'default': ':$flex$.' + p['name'].replace(' ', '_'), 'prompt': p['name'], 'name': f"(parameter {p['webadi']})", 'bind': p['bind'], 'role': 'sheet'})

    def flex(self, name):
        if name.lower() in self.pexpr:
            return f'({self.pexpr[name.lower()]})'
        p = self.pbyname.get(name.lower())
        return ':$flex$.' + p['name'].replace(' ', '_') if p else None

    # layouts become templates
    def layout_model(self):
        g = self.g
        keep = self.over.get('layouts')
        self.layouts = []
        for lay in g.layouts:
            rows = g.layout_rows(lay, self.icode)
            if not rows or keep and lay['keys'][-1] not in keep:
                continue
            ent = {'code': lay['keys'][-1], 'name': a(lay, 'USER_NAME') or lay['keys'][-1], 'rows': {}}
            for bname, elem, lc, seq in rows:
                if seq in self.byseq:
                    ent['rows'][seq] = {'block': elem, 'ro': a(lc, 'READ_ONLY_FLAG') == 'Y', 'width': a(lc, 'DISPLAY_WIDTH'), 'dtype': a(lc, 'DEFAULT_TYPE'), 'dvalue': a(lc, 'DEFAULT_VALUE')}
            self.layouts.append(ent)
        self.layouts.sort(key=lambda l: -len(l['rows']))
        order = []
        for lay in self.layouts:
            prev = None
            for seq in lay['rows']:
                if seq not in order:
                    order.insert(order.index(prev) + 1 if prev in order else len(order), seq)
                prev = seq
        if not self.layouts:
            order = [c['seq'] for c in self.cols if c['display']]
            self.todo.append('the definition has no layout: the columns are the displayed interface columns in interface order')
        self.order = order

    def default_of(self, c):
        """The column's WebADI default, a layout's override first; layouts that disagree leave it to the builder."""
        seen = {(l['rows'][c['seq']]['dtype'], l['rows'][c['seq']]['dvalue']) for l in self.layouts if c['seq'] in l['rows'] and l['rows'][c['seq']]['dtype']}
        if len(seen) > 1:
            self.todo.append(f"column `{c['name']}`: the layouts default it differently ({'; '.join(f'{t} {v}' for t, v in sorted(seen))}): one upload column has one default, so decide (a list of the values, a parameter, or the procedure)")
            return '', ''
        return next(iter(seen)) if seen else (c['dtype'], c['dvalue'])

    def tokens(self, text, where, plsql=False, outer=None):
        """WebADI tokens of a default or where clause as Blitz binds, or as PL/SQL values of the current row when plsql."""
        issues = []
        t = text or ''

        def column(m):
            p = self.byname.get(m.group(1).upper())
            if plsql and p:
                return self.value(p)
            if not p or p.get('role') != 'sheet' or 'col' not in p:
                issues.append(f'{where}: references `{m.group(0)}`, which is not a sheet column')
                return m.group(0)
            if p.get('idlist'):
                w, _, _ = split_where(p['vwhere'])
                al = table_alias(p['vobj'])
                al += '_p' if al == outer else ''
                more = f" and {lower_code(qualify(w, al))}" if w and '$' not in w else ''
                self.todo.append(f"{where}: depends on `{p['name']}`, whose sheet value is the meaning: the reference became a subquery on `{p['vobj']}`; check that the meaning is unique there")
                return f"(select {al}.{p['vid'].lower()} from {p['vobj'].lower()} {al} where {al}.{p['vmean'].lower()}=:$column$.{p['col'].lower()}{more})"
            return f":$column$.{p['col'].lower()}"

        def param(m):
            if m.group(1).lower() in self.pexpr:
                return f'({self.pexpr[m.group(1).lower()]})'
            if plsql:
                pc = self.param_cols.get(m.group(1).lower())
                return f"c.{pc['col'].lower()}" if pc else m.group(0)
            return self.flex(m.group(1)) or m.group(0)
        t = re.sub(r'\$(?:TABLE|INTERFACE)\$\.(?:[A-Za-z0-9_]+\.)?([A-Za-z0-9_]+)', column, t, flags=re.I)
        t = re.sub(r'\$PARAM\$\.([A-Za-z0-9_:]+)', param, t, flags=re.I)
        t = F.translate(t, issues, where)
        self.todo += issues
        return t

    def value(self, c):
        """PL/SQL expression of a column's value for the current row c."""
        role = c.get('role')
        if role == 'sheet':
            return c['var'] if c.get('idlist') else f"c.{c['col'].lower()}"
        if role in ('run', 'fixed', 'rowseq'):
            return c['expr']
        return 'null'

    def flex_column(self, c):
        """The flexfield's own column behind a segment column: the column prefix of its flexfield with the segment's number."""
        n = re.search(r'(\d+)$', c['name']) if c['vtype'].upper() == 'DESCFLEXSEG' else None
        return self.flexgroups[c['group']]['family'] + (n.group(1) if n else c['segment'])

    def column_model(self):
        g, co = self.g, self.over.get('columns', {})
        self.runs, self.flexgroups = [], {}
        self.param_cols = {p['webadi'].lower(): pc for p, pc in zip([p for p in self.params if p['source'] == 'upload page'], self.page_cols)}
        seqvars = {}
        mapped = {int(a(ml, 'INTERFACE_SEQ_NUM') or 0) for m in g.mappings for ml in m['children'] if ml['entity'] == 'BNE_MAPPING_LINES' and a(ml, 'INTERFACE_CODE') == self.icode}
        referenced = {m.upper() for c in self.cols for m in re.findall(r'\$(?:TABLE|INTERFACE)\$\.(?:[A-Za-z0-9_]+\.)?([A-Za-z0-9_]+)', c['vwhere'] + ' ' + c['dvalue'], re.I)}
        for c in self.cols:
            if c['group'] and c['vtype'].upper() in FLEX_PLACEHOLDER | FLEX_SEGMENT | {'DESCFLEXCONTEXT'}:
                fg = self.flexgroups.setdefault(c['group'], {'ph': None, 'ctx': None, 'segs': []})
                vt = c['vtype'].upper()
                if vt in FLEX_PLACEHOLDER:
                    fg['ph'] = c
                elif vt == 'DESCFLEXCONTEXT':
                    fg['ctx'] = c
                else:
                    fg['segs'].append(c)
        # the columns the flexfield is defined on: the definition is not in the export, so they are ATTRIBUTE<n> unless the builder names them
        for k, fg in self.flexgroups.items():
            dff = [s for s in fg['segs'] if s['vtype'].upper() == 'DESCFLEXSEG']
            fg['family'] = self.over.get('flex_columns', {}).get(k) or ('ATTRIBUTE' if dff else 'SEGMENT')
            other = [s['name'] for s in dff if not re.fullmatch(r'(P_)?ATTRIBUTE\d+', s['name'], re.I)]
            if other and k not in self.over.get('flex_columns', {}):
                self.todo.append(f"flexfield `{(fg['ph'] or dff[0])['flex'] or k}`: the upload reads its definition by the columns ATTRIBUTE<n>, while the interface columns are named `{other[0]}`, ...: "
                                 f'when the flexfield is defined on columns of another name, name their prefix with the override `"flex_columns": {{"{k}": "<prefix>"}}`')
        # a flexfield shows as one cell in WebADI; the upload shows its context and segment columns in that place
        order, inlay = [], {l['code']: set(l['rows']) for l in self.layouts}
        for seq in self.order:
            c = self.byseq[seq]
            if c['vtype'].upper() in FLEX_PLACEHOLDER and self.flexgroups.get(c['group'], {}).get('segs'):
                fg = self.flexgroups[c['group']]
                c['role'] = 'flex'
                for m in ([fg['ctx']] if fg['ctx'] else []) + sorted(fg['segs'], key=lambda s: int(s['segment'] or 0)):
                    if m['seq'] not in self.order and m['seq'] not in order:
                        order.append(m['seq'])
                        m['flexof'] = c
                        for l in self.layouts:
                            if seq in l['rows']:
                                l['rows'][m['seq']] = dict(l['rows'][seq], dtype='', dvalue='')
                self.todo.append(f"flexfield `{c['flex'] or c['group']}` (`{c['name']}`): WebADI shows it as one cell, the upload has its {'context and ' if fg['ctx'] else ''}{len(fg['segs'])} segment columns; keep in the templates only the segments the customer has enabled")
            else:
                order.append(seq)
        self.order = order
        for c in self.cols:
            o = co.get(c['name'], {})
            where = f"column `{c['name']}`"
            dt, dv = self.default_of(c)
            du, sql = dt.upper(), dv or ''
            rows = [l['rows'][c['seq']] for l in self.layouts if c['seq'] in l['rows']]
            insheet = c['seq'] in self.order
            hidden = bool(rows) and all(r['width'] == '0' for r in rows)
            ro = c['read_only'] or bool(rows) and all(r['ro'] for r in rows)
            seqm = re.search(r'([A-Za-z0-9_$#.]+)\.(nextval|currval)', sql, re.I) if du == 'SQL' else None
            pnames = [sql] if du == 'PARAMETER' else re.findall(r'\$PARAM\$\.([A-Za-z0-9_:]+)', sql, re.I)
            uses_param = any(n.lower() not in self.pexpr for n in pnames)
            if du == 'PARAMETER' and not uses_param:
                du, sql = 'SQL', f'select {self.pexpr[sql.lower()]} from dual'
            c.update(role=c.get('role'), hidden=hidden, ro=ro, default=None, lov=None, idlist=False, expr='null', notes=[])
            if c['role'] == 'flex' or o.get('drop'):
                c['role'] = c['role'] or 'drop'
                continue
            if du == 'ENVIRONMENT' and sql.upper() == 'DATABASE':
                c['role'] = 'drop'
                continue
            keep = insheet and (not hidden or c['seq'] in mapped or c['name'].upper() in referenced or uses_param or not du) or o.get('sheet') or uses_param
            if seqm and c['seq'] not in mapped and not o.get('sheet'):
                if insheet and not hidden:
                    self.todo.append(f"{where}: WebADI shows the sequence value in the sheet; the upload assigns it in the procedure, so put it into the message when the user needs to see it")
                seq = seqm.group(1).lower()
                if seq not in seqvars:
                    seqvars[seq] = 'l_' + ident(re.sub(r'^P_', '', c['name'], flags=re.I), 28).lower()
                    self.runs.append((seqvars[seq], 'number', f'{seq}.nextval', f"once for the upload, as WebADI evaluates the default of {c['name']} once per document"))
                c['role'], c['expr'] = 'run', seqvars[seq]
                continue
            if du == 'SEQUENCE_EACH_ROW' and not (keep and not hidden):
                c['role'], c['expr'] = 'rowseq', f'{sql.lower()}.nextval'
                continue
            if not keep:
                if c['alias']:
                    c['role'] = 'none'
                elif du == 'CONSTANT':
                    c['role'], c['expr'] = 'fixed', sql if c['type'] == 'Number' and re.fullmatch(r'-?[\d.]+', sql) else "'" + sql.replace("'", "''") + "'"
                elif du == 'ENVIRONMENT' and sql.upper() in ('SYSDATE', 'OAUSER.ID'):
                    c['role'], c['expr'] = 'fixed', F.ENV_DEFAULTS[sql.upper()]
                elif du == 'PROFILE':
                    c['role'], c['expr'] = 'fixed', f"fnd_profile.value('{sql.upper()}')"
                elif du == 'SQL':
                    var = 'l_' + ident(c['name'], 28).lower()
                    self.runs.append((var, 'varchar2(4000)' if c['type'] == 'Char' else SQL_TYPES.get(c['type'], 'varchar2(4000)'), lower_code(self.tokens(sql, where)), f"the WebADI default of {c['name']}, evaluated once per document"))
                    c['role'], c['expr'] = 'run', var
                elif du in ('', 'NULL'):
                    c['role'] = 'none'
                    if c['required'] and not c['alias']:
                        self.todo.append(f'{where} is required, is in no layout and has no default: set it in the procedure')
                else:
                    c['role'] = 'none'
                    self.todo.append(f'{where}: default {dt} `{dv}` of a column outside the sheet is not converted: set it in the procedure')
                continue
            # a sheet column
            c['role'] = 'sheet'
            typed = c['type'] in SQL_TYPES
            vt = c['vtype'].upper()
            c['ctype'] = c['type'] if c['type'] in ('Number', 'Date', 'DateTime') else 'Char'
            c['hidden'] = hidden or not insheet
            if not insheet:
                c['ro'] = True
            if vt == 'TABLE' and c['vobj']:
                c['ctype'] = 'LOV custom'
                typed = False
            elif vt in FLEX_SEGMENT | {'DESCFLEXCONTEXT'}:
                c['ctype'] = 'LOV custom'
                typed = False
            prompt = c['name'] if c['prompt'] == c['name'][2:] else c['prompt']
            c['col'] = self.names.take(o.get('name') or prompt, c['name'], typed)
            if uses_param:
                self.param_cols.setdefault(next(n for n in pnames if n.lower() not in self.pexpr).lower(), c)
            c['dsrc'] = (du, sql)
            c['dparam'] = du == 'PARAMETER'
        for c in self.cols:
            if c.get('role') != 'sheet':
                continue
            o, where = co.get(c['name'], {}), f"column `{c['name']}`"
            du, sql = c.pop('dsrc')
            if du == 'CONSTANT':
                c['default'] = sql
            elif du == 'SQL':
                c['default'] = lower_code(self.tokens(sql, where))
                if re.search(r'\.(nextval|currval)', sql, re.I):
                    self.todo.append(f'{where}: a sequence default on a visible column cannot be a column default (it would be evaluated per cell): assign it in the procedure when the cell is empty')
                    c['default'] = None
            elif du == 'ENVIRONMENT' and sql.upper() in ('SYSDATE', 'OAUSER.ID'):
                c['default'] = F.ENV_DEFAULTS[sql.upper()]
            elif du == 'PARAMETER':
                c['default'] = self.flex(sql)
                if not c['default']:
                    self.todo.append(f'{where}: defaults from document parameter `{sql}`, which is not an upload parameter')
            elif du == 'PROFILE':
                c['default'] = f"fnd_profile.value('{sql.upper()}')"
            elif du.startswith('JAVA'):
                g.java.append((c['name'], sql, f'default ({du})'))
                self.todo.append(f'{where}: Java default `{sql}`: reproduce what the class derives, as a column default or in the procedure')
            elif du not in ('', 'NULL'):
                self.todo.append(f'{where}: default {du} `{sql}` not converted')
            for k in ('default', 'hidden', 'required', 'free_text'):
                if k in o:
                    c[k] = o[k]
            if 'read_only' in o:
                c['ro'] = o['read_only']
            if 'type' in o:
                c['ctype'] = o['type']
        self.sheet = [self.byseq[s] for s in self.order if self.byseq[s].get('role') == 'sheet'] + [c for c in self.cols if c.get('role') == 'sheet' and c['seq'] not in self.order]
        self.extra = self.over.get('extra_columns', [])

    def lists(self):
        g, co = self.g, self.over.get('columns', {})
        for c in self.sheet:
            where, vt = f"column `{c['name']}`", c['vtype'].upper()
            if co.get(c['name'], {}).get('lov'):
                c['lov'], c['ctype'] = co[c['name']]['lov'], co[c['name']].get('type', 'LOV custom')
                continue
            if vt == 'TABLE' and c['vobj']:
                col = lambda x: re.sub(r'^\s*distinct\s+', '', x or '', flags=re.I).strip()
                distinct = any(re.match(r'\s*distinct\s', x or '', re.I) for x in (c['vid'], c['vmean']))
                vid, vmean = col(c['vid']), col(c['vmean']) or col(c['vid'])
                c['vid'], c['vmean'] = vid or vmean, vmean
                c['idlist'] = bool(vid) and vid.lower() != vmean.lower()
                if c['idlist']:
                    c['var'] = 'l_' + ident(c['name'], 28).lower()
        for c in self.sheet:
            where, vt = f"column `{c['name']}`", c['vtype'].upper()
            if c['lov']:
                continue
            if vt == 'TABLE' and c['vobj']:
                al = table_alias(c['vobj'])
                q = (lambda x: f'{al}.{x.lower()}') if simple(c['vid']) and simple(c['vmean']) else (lambda x: x.lower())
                descs = [F.strip_alias(x) for x in F.split_columns(c['vdesc'])]
                desc = "||', '||".join(q(d) if simple(d) else d.lower() for d in descs) if descs else 'null'
                w, order, limited = split_where(c['vwhere'])
                plain = simple(c['vid']) and simple(c['vmean'])
                w = lower_code(self.tokens(qualify(w, al) if plain else w, where, outer=al))
                if limited:
                    self.todo.append(f'{where}: the WebADI list is limited with rownum, which would make the upload reject every other value: the limit is dropped, check the list size')
                if w and not simple(c['vid']):
                    self.todo.append(f'{where}: list on an expression, check the generated SQL')
                c['lov'] = '\n'.join([f"select{' distinct' if distinct or c['idlist'] else ''}", f"{q(c['vmean'])} value,", desc if re.fullmatch(r'(\w+\.)?description', desc) else f'{desc} description', 'from', f"{c['vobj'].lower()} {al}"] + (['where', w] if w else []) + ['order by', 'value'])
                if c['idlist']:
                    wp = split_where(c['vwhere'])[0]
                    wp = lower_code(self.tokens(qualify(wp, al) if plain else wp, where, plsql=True))
                    c['resolve'] = f"select {q(c['vid'])} id from {c['vobj'].lower()} {al} where {q(c['vmean'])}=c.{c['col'].lower()}" + (f' and {wp}' if wp else '')
            elif vt == 'DESCFLEXCONTEXT' or vt == 'DESCFLEXSEG' or vt in ('KEYFLEXSEG', 'KEYFLEXIDSEG'):
                fg = self.flexgroups[c['group']]
                ph = fg['ph'] or c
                app, code = ph['flex_app'] or c['flex_app'], ph['flex'] or c['flex']
                if vt == 'DESCFLEXCONTEXT':
                    c['lov'] = ("select distinct\nfdfcv.descriptive_flex_context_name value,\nfdfcv.description\nfrom\nfnd_descr_flex_contexts_vl fdfcv\nwhere\n"
                                f"fdfcv.application_id={app or 0} and\nfdfcv.descriptive_flexfield_name='{code}' and\nfdfcv.enabled_flag='Y' and\nfdfcv.descriptive_flex_context_code<>'Global Data Elements'\norder by\nfdfcv.descriptive_flex_context_name")
                elif vt == 'DESCFLEXSEG':
                    segs = sorted(fg['segs'], key=lambda s: int(re.search(r'(\d+)$', s['name']).group(1)) if re.search(r'(\d+)$', s['name']) else 0)
                    ctx = f":$column$.{fg['ctx']['col'].lower()}" if fg['ctx'] and fg['ctx'].get('role') == 'sheet' else 'null'
                    binds = ',\n'.join(f" p_attribute{re.search(r'(\d+)$', s['name']).group(1)}=>:$column$.{s['col'].lower()}" for s in segs if re.search(r'(\d+)$', s['name']) and int(re.search(r'(\d+)$', s['name']).group(1)) <= 30 and s.get('role') == 'sheet')
                    c['lov'] = ("select\nsubstrb(lov.column_value,1,instrb(lov.column_value,chr(1),1,1)-1) value,\nsubstrb(lov.column_value,instrb(lov.column_value,chr(1),1,1)+1,lengthb(lov.column_value)) description\nfrom\ntable(\nxxen_util.dff_attribute_lov\n"
                                f"(p_application_id=>{app or 0},\n p_descriptive_flexfield_name=>'{code}',\n p_context_name=>{ctx},\n p_column_name=>'{self.flex_column(c)}',\n p_lov_delimter=>chr(1)" + (',\n' + binds if binds else '') + "\n)\n) lov\norder by\nvalue")
                else:
                    num = fg['num'] = lower_code(self.tokens(ph['flex_num'], where)) or 'null'
                    c['lov'] = ("select distinct\nsubstrb(l.column_value,instrb(l.column_value,'~',1,1)+1,instrb(l.column_value,'~',1,2)-instrb(l.column_value,'~',1,1)-1) value,\nsubstrb(l.column_value,instrb(l.column_value,'~',1,2)+1) description\nfrom\n"
                                f"table(xxen_util.kff_segment_lov(\np_application_id=>{app or 0},\np_id_flex_code=>'{code}',\np_id_flex_num=>{num},\np_application_column_name=>'{self.flex_column(c)}'\n)) l\norder by\nvalue")
                    self.todo.append(f'{where}: key flexfield segment list generated from structure `{ph["flex_num"]}`: check the structure and the segment column')
            elif vt in ('JAVA', 'GROUP'):
                cls = c['vobj'] or a(g.components.get(c['vcomp']), 'COMPONENT_JAVA_CLASS')
                if not cls.endswith('.BneCalendarComponent'):
                    self.todo.append(f"{where}: validated by Java class `{cls or '(none named)'}`{'' if cls.startswith('oracle.apps.') else ' (customer class)'}: find the check in the API source or the class and add the list or the row check")
            elif vt in FLEX_PLACEHOLDER:
                self.todo.append(f"{where}: flexfield `{c['flex']}` without segment columns in the interface: the cell holds the concatenated value, split it in the procedure")
            elif vt not in ('', 'CALENDAR'):
                self.todo.append(f'{where}: validation type {vt} not converted')

    def download(self):
        """Main SQL: the first download content with stored SQL, its columns mapped to the upload columns."""
        g = self.g
        self.content_sql = None
        cts = [ct for ct in g.contents if next(walk(ct, 'BNE_STORED_SQL'), None)]
        if not cts:
            if any(a(ct, 'CONTENT_CLASS') and not a(ct, 'CONTENT_CLASS').startswith('oracle.apps.bne.') for ct in g.contents):
                self.todo.append('the download content is produced by a Java class: write the main SQL from what the class returns')
            return
        ct = cts[0]
        if len(cts) > 1:
            self.todo.append(f"{len(cts)} download contents: the main SQL is `{a(ct, 'USER_NAME')}`; the others ({', '.join(a(x, 'USER_NAME') for x in cts[1:])}) need a parameter that switches the SQL, or their own report")
        ccode = ct['keys'][-1]
        self.mapped = {}
        ccols = {int(c['keys'][-1]): a(c, 'COL_NAME') for c in ct['children'] if c['entity'] == 'BNE_CONTENT_COLS' and c['keys'][-1].isdigit()}
        for m in g.mappings:
            for ml in m['children']:
                if ml['entity'] == 'BNE_MAPPING_LINES' and a(ml, 'CONTENT_CODE') == ccode and a(ml, 'INTERFACE_CODE') == self.icode:
                    self.mapped.setdefault(int(a(ml, 'INTERFACE_SEQ_NUM') or 0), ccols.get(int(a(ml, 'CONTENT_SEQ_NUM') or 0)))
        sql = a(next(walk(ct, 'BNE_STORED_SQL')), 'QUERY')
        sql = re.sub(r'\$PARAM\$\.([A-Za-z0-9_:]+)', lambda m: ':' + self.pbyname[m.group(1).lower()]['bind'] if m.group(1).lower() in self.pbyname else m.group(0), sql, flags=re.I)
        issues = []
        self.content_sql = F.translate(sql, issues, f'download content `{ccode}`').strip()
        self.todo += issues
        self.todo.append('the main SQL is the WebADI download SQL as an inline view: check each parameter (a parameter left empty binds null), reformat it to the coding standards, and make sure it returns display values for list columns')

    # column headings
    def prompts(self, c):
        """A column's typed WebADI prompts, first the one its sheet shows: above a line block column, left of a context or header field."""
        block = next((l['rows'][c['seq']]['block'] for l in self.layouts if c['seq'] in l['rows']), None)
        order = (c['prompt'], c['left'], c['above']) if block is None else (c['above'], c['left']) if block.upper().startswith('LINE') else (c['left'], c['above'])
        out = []
        for p in order:
            p = re.sub(r'\s+', ' ', p or '').strip()
            if p and not F.generated(p, c['name']) and p.lower() not in [x.lower() for x in out]:
                out.append(p)
        # a prompt that is the last words of the column's other prompt (Type of New Quote Type) relies on its neighbours in the WebADI sheet
        return out[1::-1] + out[2:] if len(out) > 1 and out[1].lower().endswith(' ' + out[0].lower()) else out

    def headings(self):
        """Column translation rules of this upload: a flexfield segment column is headed by its segment names, read from the flexfield
        definition when the sheet is created, every other column by the prompt its WebADI sheet shows. Headings are unique per upload."""
        code, co = self.g.code, self.over.get('columns', {})
        self.rules, self.hnotes = [], []

        def rule(name, sql):
            self.rules.append((name if len(name) <= 60 else f'{name[:51]} {guid(name)[:8]}', sql))

        def target(pairs, family, source):
            """SQL that turns a flexfield column into its upload column, and the condition for the flexfield columns the upload has."""
            nums = [f[len(family):] for f, _ in pairs]
            if all(f == u for f, u in pairs):
                return source, None
            if all(n and u.endswith(n) for (_, u), n in zip(pairs, nums)) and len({u[:len(u) - len(n)] for (_, u), n in zip(pairs, nums)}) == 1:
                return f"'{pairs[0][1][:len(pairs[0][1]) - len(nums[0])]}'||substr({source},{len(family) + 1})", None
            names = [f"'{f}'" for f, _ in pairs]
            return (f'decode({source},' + ','.join(f"'{f}','{u}'" for f, u in pairs) + ')',
                    'in (\n' + ',\n'.join(','.join(names[i:i + 8]) for i in range(0, len(names), 8)) + '\n)')

        dynamic = set()
        for k, fg in self.flexgroups.items():
            segs = [s for s in fg['segs'] if s.get('role') == 'sheet']
            if not segs:
                continue
            ph = fg['ph'] or segs[0]
            app, flex, family = ph['flex_app'] or segs[0]['flex_app'] or '0', ph['flex'] or segs[0]['flex'], fg['family']
            pairs = [(self.flex_column(s), s['col']) for s in segs]
            if segs[0]['vtype'].upper() == 'DESCFLEXSEG':
                for s in segs:
                    s['comments'] = DFF_COMMENT.format(app=app, dff=flex, column=self.flex_column(s))
                # WebADI shows the flexfield as one cell: its prompt goes before the segment names, which can repeat the prompt of another column
                label = (self.prompts(fg['ph']) if fg['ph'] else []) or [words(ph['name'] if fg['ph'] else k)]
                expr, cond = target(pairs, family, 'z.application_column_name')
                rule(f'{code} flexfield {k}', DFF_RULE.format(target=expr, label=sql_text(label[0] + ': '), app=app, dff=flex, columns=cond or f"like '{family}%'"))
                dynamic |= {s['col'] for s in segs}
                self.hnotes.append(f"descriptive flexfield `{flex}`: its {len(segs)} segment columns are headed `{label[0]}: <segment names>` and carry the segments of each context as the cell comment; "
                                   'a segment the flexfield does not define keeps its column name as the heading')
                continue
            num = fg.get('num') or lower_code(self.tokens(ph['flex_num'], f'flexfield `{flex}`')) or 'null'
            if num == 'null' or re.search(r'[:$]', ''.join(re.split(r"'(?:[^']|'')*'", num))):
                self.hnotes.append(f"key flexfield `{flex}`: its structure is `{num}`, which a heading rule cannot read: the segment columns keep their WebADI prompts; "
                                   'write the rule by hand with the bind of the parameter that sets the structure')
                continue
            expr, cond = target(pairs, family, 'fifsv.application_column_name')
            rule(f'{code} flexfield {k}', KFF_RULE.format(target=expr, app=app, kff=flex, num=num) + (f' and\nfifsv.application_column_name {cond}' if cond else ''))
            dynamic |= {s['col'] for s in segs}
            self.hnotes.append(f'key flexfield `{flex}`: its {len(segs)} segment columns are headed by the segment names of structure `{num}`')
        # every other column: the first of its prompts that no other column of the upload carries, else its name
        cols = self.all_columns()
        extra = {e['name'].upper(): e.get('heading') for e in self.extra}
        cand = {}
        for c in cols:
            wanted = co.get(c.get('name'), {}).get('heading') or extra.get(c['col'])
            cand[c['col']] = [] if c['col'] in dynamic else [wanted] if wanted else self.prompts(c) if 'seq' in c and not c.get('hidden') else []
        final, used = {k: (v[0] if v else words(k)) for k, v in cand.items()}, {k: 0 for k in cand}
        while True:
            same = {}
            for k, h in final.items():
                same.setdefault(h.lower(), []).append(k)
            clash = {h: [k for k in ks if final[k] != words(k)] for h, ks in same.items() if len(ks) > 1 or h in FRAMEWORK_HEADINGS}
            if not any(clash.values()):
                break
            for h, ks in clash.items():
                if ks:
                    self.hnotes.append(f"the prompt `{final[ks[0]]}` belongs to {len(same[h])} columns ({', '.join(same[h])})" if len(same[h]) > 1 else f"the prompt `{final[ks[0]]}` of column {ks[0]} is the heading of a column every upload has")
                    self.hnotes[-1] += f": a heading is unique in the sheet, so {', '.join(ks)} {'takes its' if len(ks) == 1 else 'take their'} next prompt or the column name; name another heading with the override `heading`"
                for k in ks:
                    used[k] += 1
                    final[k] = cand[k][used[k]] if used[k] < len(cand[k]) else words(k)
        self.heading, self.dynamic = final, dynamic
        lines = [f'select {sql_text(c["col"])} column_name, {sql_text(final[c["col"]])} translation from dual' for c in cols if final[c['col']] != words(c['col'])]
        chunks = [[]]
        for line in lines:
            if chunks[-1] and sum(len(x.encode('utf-8')) + 11 for x in chunks[-1] + [line]) > 3800:
                chunks.append([])
            chunks[-1].append(line)
        for n, chunk in enumerate(chunks, 1):
            if chunk:
                rule(f'{code} headings {n}', ' union all\n'.join(chunk))
        if lines:
            self.hnotes.append(f'columns headed by a WebADI prompt that differs from their column name: {len(lines)}')
        long = [h for h in final.values() if len(h.encode('utf-8')) > 30]
        if long:
            self.hnotes.append(f'headings longer than 30 bytes: {len(long)} (the first: `{long[0]}`); a database before 12.2 shows their first 30 bytes')

    # output
    def report_row(self):
        g, o = self.g, self.over
        L = [f'<!-- loader xml for Enginatics Blitz Report: {esc(self.name)} -->'] + [f'<!-- lint-ignore: {t} -->' for t in o.get('lint_ignore', [])] + [' <REPORTS_ROW>', f'  <GUID>{self.guid}</GUID>']
        allcols = self.all_columns()
        if o.get('sql'):
            sql = o['sql']
        else:
            sel = ['null action_', 'null status_', 'null message_', 'null modified_columns_']
            for c in allcols:
                src = self.mapped.get(c.get('seq')) if self.content_sql else None
                pb = next((':' + self.pbyname[k]['bind'] for k, pc in self.param_cols.items() if pc is c and k in self.pbyname and (c.get('dparam') or c in self.page_cols)), None)
                sel.append((f"x.{src.lower()}" if src.lower() == c['col'].lower() else f"x.{src.lower()} {c['col'].lower()}") if src else (pb or {'Number': 'to_number(null)', 'Date': 'to_date(null)', 'DateTime': 'to_date(null)'}.get(c['ctype'], 'null')) + ' ' + c['col'].lower())
            sel.append('null upload_row')
            sql = 'select\n' + ',\n'.join(sel) + '\nfrom\n' + (f'(\n{self.content_sql}\n) x' if self.content_sql else 'dual') + '\nwhere\n1=1'
        mode = o.get('upload_mode_default') or ('C,U' if self.content_sql or o.get('sql') else 'C')
        L += [f'  <SQL_TEXT>{esc(sql)}</SQL_TEXT>', f"  <VERSION_COMMENTS>{esc(o.get('version_comments') or 'Converted from the WebADI integrator ' + g.name + '.')}</VERSION_COMMENTS>", '  <TYPE>U</TYPE>', '  <UPLOAD_TYPE>A</UPLOAD_TYPE>',
              f"  <UPLOAD_OBJECT>{(self.package or 'xxen_' + self.abbr.lower() + '_upload').lower()}.{self.proc}</UPLOAD_OBJECT>", '  <REPORT_TRANSLATIONS>', '   <REPORT_TRANSLATIONS_ROW>', '    <LANGUAGE>US</LANGUAGE>',
              f'    <REPORT_NAME>{esc(self.name)}</REPORT_NAME>', f'    <DESCRIPTION>{esc(o.get("description") or self.description())}</DESCRIPTION>', '   </REPORT_TRANSLATIONS_ROW>', '  </REPORT_TRANSLATIONS>', '  <CATEGORY_ASSIGNMENTS>']
        for cat in (f'Custom Uploads {self.abbr}', 'Upload'):
            L += ['   <CATEGORY_ASSIGNMENTS_ROW>', f'    <CATEGORY>{cat}</CATEGORY>', '   </CATEGORY_ASSIGNMENTS_ROW>']
        L += ['  </CATEGORY_ASSIGNMENTS>', '  <ANCHORS>', '   <ANCHORS_ROW>', '    <ANCHOR>1=1</ANCHOR>', '   </ANCHORS_ROW>', '  </ANCHORS>', '  <PARAMETERS>']
        plist = [{'name': 'Upload Mode', 'anchor': '1=1', 'sql': ":p_upload_mode like '%'||xxen_upload.action_update", 'type': 'LOV', 'lov_name': ('Blitz Upload Mode', 'E811F942597A2075E0530100007FF4F2'), 'lov': UPLOAD_MODE_LOV, 'default': mode, 'required': True}]
        plist += [dict(p, anchor=':' + p['bind'], sql=None) for p in self.params]
        for i, p in enumerate(plist, 1):
            L += ['   <PARAMETERS_ROW>', f'    <SORT_ORDER>{i}</SORT_ORDER>', f'    <DISPLAY_SEQUENCE>{i * 10}</DISPLAY_SEQUENCE>', f"    <ANCHOR>{esc(p['anchor'])}</ANCHOR>"]
            if p['sql']:
                L.append(f"    <SQL_TEXT>{esc(p['sql'])}</SQL_TEXT>")
            L.append(f"    <PARAMETER_TYPE_DSP>{p['type']}</PARAMETER_TYPE_DSP>")
            if p.get('lov_name'):
                L += [f"    <LOV_NAME>{p['lov_name'][0]}</LOV_NAME>", f"    <LOV_GUID>{p['lov_name'][1]}</LOV_GUID>"]
            if p.get('lov'):
                L.append(f"    <LOV_QUERY_DSP>{esc(p['lov'])}</LOV_QUERY_DSP>")
            if p.get('default'):
                L.append(f"    <DEFAULT_VALUE>{esc(p['default'])}</DEFAULT_VALUE>")
            if p.get('required'):
                L.append('    <REQUIRED>Y</REQUIRED>')
            L += ['    <PARAMETER_TRANSLATIONS>', '     <PARAMETER_TRANSLATIONS_ROW>', '      <LANGUAGE>US</LANGUAGE>', f"      <PARAMETER_NAME>{esc(p['name'])}</PARAMETER_NAME>", '     </PARAMETER_TRANSLATIONS_ROW>', '    </PARAMETER_TRANSLATIONS>', '   </PARAMETERS_ROW>']
        L += ['  </PARAMETERS>', '  <TEMPLATES>']
        tguids = []
        for lay in self.layouts or [{'code': 'DEFAULT', 'name': 'Default', 'rows': None}]:
            tg = guid(self.abbr, g.code, 'template', lay['code'])
            tguids.append(tg)
            show = [c for c in allcols if not c.get('hidden') and c.get('template', True) and (lay['rows'] is None or c.get('seq') is None or c['seq'] in lay['rows'] and lay['rows'][c['seq']]['width'] != '0')
                    and self.over.get('columns', {}).get(c.get('name'), {}).get('template', True)]
            L += ['   <TEMPLATES_ROW>', f'    <GUID>{tg}</GUID>', f"    <TEMPLATE_NAME>{esc(lay['name'])}</TEMPLATE_NAME>", f"    <DESCRIPTION>{esc('The columns of the WebADI layout ' + lay['name'] + '.') if lay['rows'] is not None else 'All columns.'}</DESCRIPTION>",
                  f'    <OWNER>ENGINATICS</OWNER>', '    <TEMPLATE_COLUMNS>']
            for n, c in sorted(enumerate(show, 1), key=lambda x: x[1]['col']):
                L += ['     <TEMPLATE_COLUMNS_ROW>', f"      <DISPLAY_SEQUENCE>{n}</DISPLAY_SEQUENCE>", f"      <COLUMN_NAME>{c['col']}</COLUMN_NAME>"] + (['      <FREEZE_PANES>Y</FREEZE_PANES>'] if n == 1 else []) + ['     </TEMPLATE_COLUMNS_ROW>']
            L += ['    </TEMPLATE_COLUMNS>', '    <TEMPLATE_PIVOT>', '    </TEMPLATE_PIVOT>', '    <TEMPLATE_SHARED_STRINGS>', '    </TEMPLATE_SHARED_STRINGS>', '    <TEMPLATE_PARAMETER_DEFAULTS>', '    </TEMPLATE_PARAMETER_DEFAULTS>', '    <TEMPLATE_STYLES>', '    </TEMPLATE_STYLES>',
                  '    <TEMPLATE_SHARING>', '     <TEMPLATE_SHARING_ROW>', '      <SHARING_LEVEL>S</SHARING_LEVEL>', '      <LEVEL_VALUE>Site</LEVEL_VALUE>', '     </TEMPLATE_SHARING_ROW>', '    </TEMPLATE_SHARING>', '    <PARAMETER_EXCLUSION>', '    </PARAMETER_EXCLUSION>',
                  '    <TEMPLATE_CONDITIONS>', '    </TEMPLATE_CONDITIONS>', '   </TEMPLATES_ROW>']
        L += ['  </TEMPLATES>', '  <DEFAULT_TEMPLATES>', '   <DEFAULT_TEMPLATES_ROW>', f'    <TEMPLATE_GUID>{tguids[0]}</TEMPLATE_GUID>', '   </DEFAULT_TEMPLATES_ROW>', '  </DEFAULT_TEMPLATES>', '  <UPLOAD_COLUMNS>']
        rows = [{'col': 'ACTION_', 'ctype': 'Char'}, {'col': 'STATUS_', 'ctype': 'Char'}, {'col': 'MESSAGE_', 'ctype': 'Char'}, {'col': 'MODIFIED_COLUMNS_', 'ctype': 'Char', 'hidden': True}] + allcols + [{'col': 'UPLOAD_ROW', 'ctype': 'Char', 'hidden': True}]
        for i, c in enumerate(rows, 1):
            L += ['   <UPLOAD_COLUMNS_ROW>', f'    <COLUMN_NUMBER>{i}</COLUMN_NUMBER>', f"    <COLUMN_NAME>{c['col']}</COLUMN_NAME>", f"    <COLUMN_TYPE_DSP>{c['ctype']}</COLUMN_TYPE_DSP>", f"    <DATA_TYPE>{SQL_TYPES.get(c['ctype'], 'varchar2')}</DATA_TYPE>"]
            if c.get('lov'):
                if c.get('free_text'):
                    L.append('    <FREE_TEXT>Y</FREE_TEXT>')
                L.append(f"    <LOV_QUERY_DSP>{esc(c['lov'])}</LOV_QUERY_DSP>")
            if c.get('default'):
                L.append(f"    <DEFAULT_VALUE>{esc(c['default'])}</DEFAULT_VALUE>")
            if c.get('required'):
                L.append('    <REQUIRED>Y</REQUIRED>')
            if c.get('ro'):
                L.append('    <READ_ONLY>Y</READ_ONLY>')
            if c.get('hidden'):
                L.append('    <HIDDEN>Y</HIDDEN>')
            if c.get('comments'):
                L.append(f"    <COMMENTS>{esc(c['comments'])}</COMMENTS>")
            L.append('   </UPLOAD_COLUMNS_ROW>')
        keys = ', '.join(c['col'].lower() for c in allcols[:3] if not c.get('hidden'))
        stored = self.stored_columns()
        shown = lambda c: f"nvl(xi.{stored[c['col']]},xu.{c['col'].lower()}) {c['col'].lower()}" if c['col'] in stored else f"xu.{c['col'].lower()}"
        src = o.get('success_source')
        if src and not o.get('success_sql'):
            # the uploaded rows read back from the table the upload writes: "from", "where" (outer join on its side) and upload column -> expression
            o = dict(o, success_sql='select\nxu.action_,\nxu.status_,\nxu.message_,\nxu.modified_columns_,\n' + ''.join((f"{src['columns'][c['col']]} {c['col'].lower()}" if c['col'] in src.get('columns', {}) else f"xu.{c['col'].lower()}") + ',\n' for c in allcols)
                     + f"xu.upload_row\nfrom\n$view$ xu,\n{src['from']}\nwhere\nxu.status_code_=xxen_upload.status_success and\n{src['where']}")
            unknown = sorted(set(src.get('columns', {})) - {c['col'] for c in allcols})
            if unknown:
                self.todo.append('success_source names columns the upload does not have: ' + ', '.join(unknown))
        success = o.get('success_sql') or 'select\nxu.action_,\nxu.status_,\nxu.message_,\nxu.modified_columns_,\n' + ''.join(shown(c) + ',\n' for c in allcols) + 'xu.upload_row\nfrom\n$view$ xu' + (
            f',\n{self.target.lower()} xi\nwhere\nxu.status_code_=xxen_upload.status_success and\nchartorowid(xu.interface_rowid)=xi.rowid(+)' if stored else '\nwhere\nxu.status_code_=xxen_upload.status_success')
        L += ['  </UPLOAD_COLUMNS>', '  <UPLOAD_PARAMETERS>', '  </UPLOAD_PARAMETERS>', '  <UPLOAD_SQLS>', '   <UPLOAD_SQLS_ROW>', '    <SQL_TYPE>Error SQL</SQL_TYPE>', '   </UPLOAD_SQLS_ROW>', '   <UPLOAD_SQLS_ROW>', '    <SQL_TYPE>Order By</SQL_TYPE>',
              f"    <SQL_TEXT>{esc(o.get('order_by') or 'upload_row' + (', ' + keys if keys else ''))}</SQL_TEXT>", '   </UPLOAD_SQLS_ROW>', '   <UPLOAD_SQLS_ROW>', '    <SQL_TYPE>Success SQL</SQL_TYPE>', f"    <SQL_TEXT>{esc(success.replace('$view$', getattr(self, 'view', '$view$')))}</SQL_TEXT>", '   </UPLOAD_SQLS_ROW>', '  </UPLOAD_SQLS>',
              ' </REPORTS_ROW>']
        return L

    def assignment_rows(self):
        """Function assignments for the integrator's own FORM functions. The responsibilities of its other functions are listed in the notes
        and become Responsibility assignments only with the override "assignments": "responsibility"."""
        funcs = self.g.responsibilities() or {}
        own = {k: v for k, v in funcs.items() if k[0] not in GENERIC_FUNCTIONS}
        rows = [('Function', fn, None) for (fn, ft, _) in sorted(own) if ft == 'FORM']
        self.users = []
        f = self.g.folder / f'{self.g.code}_responsibilities.txt'
        for l in (f.read_text(encoding='utf-8', errors='replace').splitlines()[1:] if own and not rows else []):
            r = l.rstrip('\r\n').split('|')
            if len(r) >= 6 and r[0] not in GENERIC_FUNCTIONS and ('Responsibility', r[5], r[3]) not in self.users:
                self.users.append(('Responsibility', r[5], r[3]))
        if self.over.get('assignments') == 'responsibility':
            rows += self.users
        self.assigned = rows
        L = []
        for level, value, app in rows:
            L += [' <ASSIGNMENTS_ROW>', f'  <REPORT_NAME>{esc(self.name)}</REPORT_NAME>', '  <INCLUDE_EXCLUDE>I</INCLUDE_EXCLUDE>', f'  <ASSIGNMENT_LEVEL>{level}</ASSIGNMENT_LEVEL>', f'  <LEVEL_VALUE>{esc(value)}</LEVEL_VALUE>']
            if app:
                L.append(f'  <APPLICATION_SHORT_NAME>{esc(app)}</APPLICATION_SHORT_NAME>')
            L += ['  <FORM_PARAMETERS>', '  </FORM_PARAMETERS>', '  <USERS>', '  </USERS>', ' </ASSIGNMENTS_ROW>']
        return L

    def all_columns(self):
        cols = list(self.sheet) + self.page_cols
        for e in self.extra:
            x = {'col': e['name'].upper(), 'ctype': e.get('type', 'Char'), 'hidden': e.get('hidden', False), 'ro': e.get('read_only', False), 'default': e.get('default'), 'lov': e.get('lov'), 'required': e.get('required', False), 'template': e.get('template', True)}
            pos = next((i for i, c in enumerate(cols) if c['col'] == (e.get('after') or '').upper()), len(cols) - 1)
            cols.insert(pos + 1, x)
        if self.kind == 'Table' and not any(c['col'] == 'INTERFACE_ROWID' for c in cols):
            cols.append({'col': 'INTERFACE_ROWID', 'ctype': 'Char', 'hidden': True, 'template': False})
        return cols

    def stored_columns(self):
        """Sheet columns a table interface stores unchanged: upload column -> interface column."""
        if self.kind != 'Table':
            return {}
        return {c['col']: c['name'].lower() for c in self.cols if not c['alias'] and c.get('role') == 'sheet' and not c.get('idlist') and self.value(c) == f"c.{c['col'].lower()}"}

    def description(self):
        g = self.g
        how = f"inserts each row into the interface table {self.target}" if self.kind == 'Table' else f"calls {self.target} for each row"
        progs = ', '.join(p for _, p in g.programs())
        d = [f'Uploads the data of the WebADI integrator {g.name} ({g.code}): it {how}' + (f' and then runs the import {progs}' if progs else '') + ', as the integrator does.']
        d.append('The file is processed as a whole: when one row is rejected, no row is uploaded and every row shows a message.' if self.commit == 'All Rows' else 'Each row is processed and committed on its own.')
        if len(self.layouts) > 1:
            d.append('Each WebADI layout is a template: ' + ', '.join(l['name'] for l in self.layouts) + '.')
        return '\n\n'.join(d)

    def group_columns(self):
        out = []
        for step, _, _, rows in self.g.importer():
            if step.upper() == 'GROUP':
                out += [self.source_column(n) for n, _, _ in rows]
        return [c for c in out if c]

    def source_column(self, source):
        """The interface column an importer reference (<API>.<parameter> or <TABLE>.<COLUMN>) names."""
        name = source.split('.')[-1].upper()
        if self.kind != 'Table':
            item = next((n for n, p, _, _, _ in self.args if p.upper() == name), None)
            c = next((c for c in self.cols if item and c['param_item'] == item), None)
            if c:
                return c
        return self.byname.get(name)

    def procedure(self):
        g, all_rows = self.g, self.commit == 'All Rows'
        P = self.proc
        table = self.kind == 'Table'
        D = ['type l_rowid_tab_type is table of rowid index by pls_integer;', 'type l_message_tab_type is table of varchar2(4000) index by pls_integer;', 'type l_status_tab_type is table of varchar2(1) index by pls_integer;',
             'l_rowids l_rowid_tab_type;', 'l_messages l_message_tab_type;', 'l_statuses l_status_tab_type;', 'l_count pls_integer:=0;']
        if all_rows:
            D.append('l_failed boolean:=false;')
        if table:
            D += ['type l_char_tab_type is table of varchar2(18) index by pls_integer;', 'l_interface_rowids l_char_tab_type;']
        D.append('l_message varchar2(4000);')
        B = [f"  write_log('{P} entry');"]
        for var, typ, expr, why in self.runs:
            D.append(f'{var} {typ};')
            B.append(f'  --{why}')
            if expr.lstrip().startswith('select'):
                B += [f'  for d in ({self.value_alias(expr)}) loop', f'    {var}:=d.value_;', '  end loop;']
            else:
                B.append(f'  {var}:={expr};')
        ids = [c for c in self.sheet if c.get('idlist')]
        for c in ids:
            D.append(f"{c['var']} {'number' if c['type'] == 'Number' else 'varchar2(4000)'};")
        dffs = [(k, fg) for k, fg in self.flexgroups.items() if any(s['vtype'].upper() == 'DESCFLEXSEG' and s.get('role') == 'sheet' for s in fg['segs'])]
        if dffs:
            D.append('l_dff xxen_fnd_upload.g_attribute_rec_type;')
            for app in sorted({(fg['ph'] or fg['segs'][0])['flex_app'] or '0' for _, fg in dffs}):
                D.append(f'l_application_{app} varchar2(50);')
                B += [f'  --the application of the descriptive flexfield, which the WebADI definition names by its id', f'  for d in (select fa.application_short_name value_ from fnd_application fa where fa.application_id={app}) loop', f'    l_application_{app}:=d.value_;', '  end loop;']
        if all_rows:
            B.append('  savepoint upload_file;')
        B += ['  for c in (', '  select', '  x.*', '  from', '  (', '  select', '  xu.*,', "  max(case when xu.status_code_=xxen_upload.status_error then 'Y' end) over () file_invalid", '  from', '  $view$ xu', '  ) x', '  where', '  x.status_code_=xxen_upload.status_valid',
              '  order by', '  x.upload_row', '  ) loop', '    l_count:=l_count+1;', '    l_rowids(l_count):=c.upload_rowid;', '    l_messages(l_count):=null;'] + (['    l_interface_rowids(l_count):=null;'] if table else [])
        if all_rows:
            B.append('    l_failed:=l_failed or c.file_invalid is not null;')
        B.append('    begin')
        if not all_rows:
            B.append('      savepoint upload_row;')
        for c in ids:
            B += [f"      {c['var']}:=null;", f"      for l in ({c['resolve']}) loop", f"        {c['var']}:=l.id;", '      end loop;']
        for k, fg in dffs:
            ph = fg['ph'] or fg['segs'][0]
            B.append('      l_dff:=null;')
            if fg['ctx'] and fg['ctx'].get('role') == 'sheet':
                B.append(f"      l_dff.attribute_category:=c.{fg['ctx']['col'].lower()};")
            for s in fg['segs']:
                n = re.search(r'(\d+)$', s['name'])
                if n and s.get('role') == 'sheet' and int(n.group(1)) <= 30:
                    B.append(f"      l_dff.attribute{n.group(1)}:=c.{s['col'].lower()};")
                    s['dffvar'] = f'l_dff.attribute{n.group(1)}'
            if fg['ctx'] and fg['ctx'].get('role') == 'sheet':
                fg['ctx']['dffvar'] = 'l_dff.attribute_category'
            B += [f"      xxen_fnd_upload.validate_dff_attributes(l_application_{ph['flex_app'] or '0'},'{ph['flex']}','V','I','{fg['family']}',l_dff,l_message);", '      if l_message is not null then', '        raise_application_error(-20001,l_message);', '      end if;']
        B.append('      fnd_message.clear;')
        val = lambda c: c.get('dffvar') or self.value(c)
        if table:
            ins = [c for c in self.cols if not c['alias'] and c.get('role') in ('sheet', 'run', 'fixed', 'rowseq')]
            B += [f'      insert into {self.target.lower()}', '      (']
            B += [f"      {c['name'].lower()}{',' if i < len(ins) - 1 else ''}" for i, c in enumerate(ins)]
            B += ['      )', '      values', '      (']
            B += [f"      {val(c)}{',' if i < len(ins) - 1 else ''}" for i, c in enumerate(ins)]
            B += ['      )', '      returning rowidtochar(rowid) into l_interface_rowids(l_count);']
        else:
            bycol = {c['param_item']: c for c in self.cols if c['param_item']}
            call, outs = [], []
            for n, p, t, d, lit in self.args:
                c = bycol.get(n)
                if 'OUT' in d.upper():
                    var = 'l_' + ident(p, 28).lower()
                    D.append(f"{var} {'number' if t.upper() == 'NUMBER' else 'date' if t.upper() == 'DATE' else 'varchar2(4000)'};")
                    outs.append((p, var))
                    if 'IN' in d.upper() and c:
                        B.append(f'      {var}:={val(c)};')
                    call.append(f'{p.lower()}=>{var}')
                elif c:
                    call.append(f'{p.lower()}=>{val(c)}')
                elif lit:
                    call.append(f'{p.lower()}=>{lit}')
                else:
                    call.append(f'{p.lower()}=>null')
            fn = self.kind.lower() == 'function'
            B.append(f"      {'l_message:=' if fn else ''}{self.target.lower()}(")
            B += [f"      {x}{',' if i < len(call) - 1 else ''}" for i, x in enumerate(call)]
            B.append('      );')
            if fn:
                B += ['      if l_message is not null then', '        raise_application_error(-20001,l_message);', '      end if;']
                self.todo.append('the API is a function: the draft reads a non-null return value as the row error, as WebADI does; confirm in its source')
            if outs:
                self.todo.append('the API has OUT parameters (' + ', '.join(p for p, _ in outs) + '): decide whether a value goes back to the sheet (a hidden column written in the status update) or into the message')
        B += ['      l_statuses(l_count):=xxen_upload.status_success;', '    exception', '      when others then', f"        write_exception('{P} error in upload row '||c.upload_row);"]
        if not all_rows:
            B.append('        rollback to upload_row;')
        else:
            B.append('        l_failed:=true;')
        B += ['        l_statuses(l_count):=xxen_upload.status_error;', "        l_messages(l_count):=coalesce(fnd_message.get,regexp_replace(sqlerrm,'^ORA-20[0-9]{3}: '));", '    end;', '  end loop;']
        if all_rows:
            B += ['  if l_failed then', '    rollback to upload_file;', '    for i in 1..l_count loop', '      l_statuses(i):=xxen_upload.status_error;', "      l_messages(i):=nvl(l_messages(i),'Not uploaded because other rows of the file were rejected.');"] + (['      l_interface_rowids(i):=null;'] if table else []) + ['    end loop;', '  end if;']
        upd = ['  forall i in 1..l_count', '    update $view$ xu set', '    xu.status_code_=l_statuses(i),', '    xu.message_=l_messages(i)' + (',' if table else '')] + (['    xu.interface_rowid=l_interface_rowids(i)'] if table else []) + ['    where', '    xu.upload_rowid=l_rowids(i);']
        B += upd
        imp = self.importer(D)
        if imp:
            B += [f"  if {'not l_failed and ' if all_rows else ''}l_count>0 then"] + imp + ['  end if;']
        head = [f'procedure {P} is'] + D + ['begin'] + B + [f'end {P};']
        return '\n'.join(head) + '\n'

    @staticmethod
    def value_alias(sql):
        """A single-column default query with its column named value_."""
        t, depth, quote = re.sub(r'\s+', ' ', sql).strip().rstrip(';'), 0, False
        for m in re.finditer(r"'|\(|\)|\bfrom\b", t, re.I):
            tok = m.group(0)
            if tok == "'":
                quote = not quote
            elif not quote and tok == '(':
                depth += 1
            elif not quote and tok == ')':
                depth -= 1
            elif not quote and depth == 0 and tok.lower() == 'from':
                return f"select {F.strip_alias(t[6:m.start()].strip())} value_ {t[m.start():]}"
        return t

    def errored_rows(self, sql, look):
        """The rows a table interface's importer rejected (ERRORED_ROWS) and their message (ERROR_LOOKUP), read back through the staged rowid."""
        flat = lambda s: re.sub(r'\s+', ' ', s).strip()
        m = re.match(r'(?is)\s*select\s+\*\s+from\s+([A-Za-z0-9_.$#]+)\s+where\s+(.*)$', sql)
        t = self.target.lower()
        if not m or m.group(1).split('.')[-1].lower() != t.split('.')[-1]:
            self.todo.append('table interface with an ERRORED_ROWS step the generator cannot read: complete the marked block so that each rejected row gets status error and its message')
            return [f'      --review: rows the importer rejected, WebADI step ERRORED_ROWS: {flat(sql)}'] + ([f'      --review: their message, WebADI step ERROR_LOOKUP: {flat(look)}'] if look else [])
        names = {c['name'].upper() for c in self.cols}
        cond = [x for x in re.split(r'\s+and\s+', lower_code(m.group(2))) if '$param$' not in x.lower()]
        cond = [re.sub(r'(?<![.\w$:\'])([a-z_][a-z0-9_$#]*)(?![\w(\'])', lambda w: 'xi.' + w.group(1) if w.group(1).upper() in names else w.group(1), x) for x in cond]
        msg = 'xi.message' if 'MESSAGE' in names else 'null'
        lm = re.match(r'(?is)\s*select\s+([A-Za-z0-9_]+)\s+from\s+fnd_lookups\s+where\s+lookup_type\s*=\s*(\'[^\']+\')\s+and\s+lookup_code\s*=\s*\$param\$\.([A-Za-z0-9_]+)\s*$', look)
        if lm and lm.group(1).lower() == 'meaning' and lm.group(3).upper() in names:
            code = f'xi.{lm.group(3).lower()}'
            msg = f"coalesce((select flv.meaning from fnd_lookups flv where flv.lookup_type={lm.group(2)} and {code}=flv.lookup_code),{msg + ',' if msg != 'null' else ''}{code})"
        elif look:
            self.todo.append('ERROR_LOOKUP step the generator cannot read: take the message of a rejected row from it')
            msg = f'{msg} --review: WebADI step ERROR_LOOKUP: {flat(look)}'
        self.todo.append('table interface with an ERRORED_ROWS step: the draft reports each rejected row; decide from the importer source whether it processes the other rows of the group then, and if not, set them to error as well')
        return ['      --the rows the importer rejected', '      for e in (', '      select', '      xu.upload_rowid,', f'      {msg} message', '      from', '      $view$ xu,', f'      {t} xi', '      where', '      xu.status_code_=xxen_upload.status_success and',
                '      chartorowid(xu.interface_rowid)=xi.rowid' + (' and' if cond else '')] + [f"      {x}{' and' if i < len(cond) - 1 else ''}" for i, x in enumerate(cond)] + [
                '      ) loop', '        update $view$ xu set xu.status_code_=xxen_upload.status_error, xu.message_=e.message where xu.upload_rowid=e.upload_rowid;', '      end loop;',
                '      --review: does the importer process the other rows of the group when it rejects one? If not, set them to error as well']

    def importer(self, D):
        """The importer steps, run once per group after the rows are committed."""
        g, table = self.g, self.kind == 'Table'
        steps = g.importer()
        if not steps:
            return []
        groups = self.group_columns()
        gsheet = [c for c in groups if c.get('role') == 'sheet']
        pcols = {}
        local, I = {}, []

        def arg_value(attrs, value):
            at = dict(re.findall(r'(\d+)=(\S+)', attrs))
            src, ref_ = (at.get('7') or at.get('3') or '').upper(), at.get('8') or at.get('4') or ''
            if src == 'IMPORT':
                if ref_.lower() in local:
                    return local[ref_.lower()]
                c = self.source_column(ref_)
                if c is None:
                    self.todo.append(f'importer argument source `{ref_}` is not an interface column or an earlier importer value')
                    return 'null'
                return f"g.{c['col'].lower()}" if c.get('role') == 'sheet' else self.value(c)
            if src == 'REQUEST':
                pc = self.param_cols.get(ref_.lower())
                if not pc:
                    self.todo.append(f'importer argument from upload page parameter `{ref_}`: no hidden column carries it (add the parameter and a hidden column that defaults from it)')
                    return 'null'
                pcols[pc['col']] = pc
                return f"g.{pc['col'].lower()}"
            lit = at.get('5')
            if lit is None or lit in ("''", 'CHR(0)'):
                return None
            return lit.lower() if lit.upper() in ('TRUE', 'FALSE') else lit
        success = None
        for step, code, desc, rows in steps:
            su = step.upper()
            if su == 'SEQUENCE' and rows:
                var = 'l_' + ident(rows[0][0], 28).lower().replace('l_l_', 'l_')
                var = var if var.startswith('l_') else 'l_' + var
                D.append(f'{var} number;')
                local[rows[0][0].lower()] = var
                I.append(f'      {var}:={rows[0][1].lower()}.nextval;')
            elif su in ('PLSQL', 'CLEANUP_PLSQL') and rows:
                at = dict(re.findall(r'(\d+)=(\S+)', rows[0][2]))
                call = []
                for name, value, attrs in rows[1:]:
                    d = dict(re.findall(r'(\d+)=(\S+)', attrs))
                    if 'OUT' in (d.get('3') or '').upper():
                        var = 'l_' + ident(name, 28).lower()
                        D.append(f"{var} {'number' if (d.get('2') or '').upper() == 'NUMBER' else 'varchar2(4000)'};")
                        local[name.lower()] = var
                        call.append(f'{name.lower()}=>{var}')
                    else:
                        call.append(f'{name.lower()}=>{arg_value(attrs, value) or "null"}')
                target = (at.get('2') or rows[0][0]).lower()
                I += [f'      {target}('] + [f"      {x}{',' if i < len(call) - 1 else ''}" for i, x in enumerate(call)] + ['      );'] if call else [f'      {target};']
            elif su == 'CONCURRENT_REQUEST':
                vals, argn = {}, []
                for name, value, attrs in rows:
                    at = dict(re.findall(r'(\d+)=(\S+)', attrs))
                    key = (at.get('1') or '').upper()
                    if key in ('APPLICATION', 'PROGRAM', 'DESCRIPTION', 'RUN_DATE', 'SUB_REQUEST', 'END') or not at.get('2') or at.get('1') == "''":
                        vals[key] = (at.get('5') or '').strip("'")
                    else:
                        argn.append(arg_value(attrs, value) or 'null')
                for v in ('l_request_id number;', 'l_request_status varchar2(80);'):
                    if v not in D:
                        D.append(v)
                local['requestid'] = 'l_request_id'
                prog = vals.get('PROGRAM', '')
                I += ['      l_request_id:=fnd_request.submit_request(', f"      application=>'{vals.get('APPLICATION', '')}',", f"      program=>'{prog}'{',' if argn else ''}"]
                I += [f"      argument{i}=>{x}{',' if i < len(argn) else ''}" for i, x in enumerate(argn, 1)]
                I += ['      );', '      commit;', '      if l_request_id=0 then', f"        l_message:='{prog} was not submitted: '||fnd_message.get;", '        update $view$ xu set xu.status_code_=xxen_upload.status_error, xu.message_=l_message where xu.status_code_=xxen_upload.status_success$group$;',
                      "      elsif xxen_util.wait_for_request(l_request_id,l_request_status,l_message)='Error' then", f"        l_message:='{prog} request '||l_request_id||' completed with status '||l_request_status||'. '||l_message;",
                      '        update $view$ xu set xu.status_code_=xxen_upload.status_error, xu.message_=l_message where xu.status_code_=xxen_upload.status_success$group$;', '      end if;',
                      f'      --review: {prog} reports per row in its own tables or its output: read each row\'s result back here and set xu.status_code_ and xu.message_ row by row']
                self.todo.append(f"importer program `{prog}` ({vals.get('APPLICATION', '')}): the draft submits it per group, waits and sets one message; add the per-row result from the tables the program writes; the application is the one the WebADI importer names, which manifest.txt confirms for a program gathered in the same run (the gathered program export can name another)")
            elif su == 'ERRORED_ROWS' and table:
                sqls = [v for n, v, _ in rows if n.upper() == 'SQL']
                look = next((v for s, _, _, r in steps if s.upper() == 'ERROR_LOOKUP' for n, v, _ in r if n.upper() == 'SQL'), '')
                I += self.errored_rows(sqls[0] if sqls else '', look)
            elif su == 'SUCCESS_MESSAGE':
                success = desc
            elif su not in ('GROUP', 'ROW_MAPPING', 'ERROR_LOOKUP'):
                self.todo.append(f'importer step {step} is not converted: add it to the procedure')
        if success:
            msg = "'" + re.sub(r'\s+', ' ', success).strip().replace("'", "''") + "'"
            msg = re.sub(r'\$import\$\.([A-Za-z0-9_]+)', lambda m: "'||" + local.get(m.group(1).lower(), 'null') + "||'", msg, flags=re.I)
            msg = re.sub(r"\|\|''$", '', re.sub(r"^''\|\|", '', msg))
            I.append(f'      update $view$ xu set xu.message_={msg} where xu.status_code_=xxen_upload.status_success$group$;')
        if not I:
            return []
        I = ['      begin', '        fnd_message.clear;'] + ['  ' + x for x in I] + ['      exception', '        when others then', f"          write_exception('{self.proc} importer error');", "          l_message:=coalesce(fnd_message.get,regexp_replace(sqlerrm,'^ORA-20[0-9]{3}: '));",
             '          update $view$ xu set xu.status_code_=xxen_upload.status_error, xu.message_=l_message where xu.status_code_=xxen_upload.status_success$group$;', '      end;']
        cur = gsheet + [c for c in pcols.values() if c not in gsheet]
        pred = ''.join(f" and xu.{c['col'].lower()}=g.{c['col'].lower()}" for c in gsheet)
        I = [x.replace('$group$', pred) for x in I]
        if cur:
            sel = ',\n    '.join((f"xu.{c['col'].lower()}" if c in gsheet else f"max(xu.{c['col'].lower()}) {c['col'].lower()}") for c in cur)
            grp = ['    group by', '    ' + ',\n    '.join(f"xu.{c['col'].lower()}" for c in gsheet)] if gsheet and len(cur) > len(gsheet) else [] if gsheet else ['    having', '    count(*)>0']
            head = ['    for g in (', f"    select{' distinct' if not grp and gsheet else ''}", '    ' + sel, '    from', '    $view$ xu', '    where', '    xu.status_code_=xxen_upload.status_success'] + grp + ['    ) loop']
            return head + I + ['    end loop;']
        return [x[2:] for x in I]

    def notes(self):
        g = self.g
        L = [f'# Upload notes: {self.name}\n', f'Generated by `webadi_upload.py` from WebADI integrator `{g.asn}:{g.code}` ({g.name}). The XML is rewritten on every run: put decisions into `{g.code}_upload.json`, never into the XML. The procedure file is yours once written.\n',
             '| Item | Value |\n|---|---|', f'| Upload | {self.name} (GUID `{self.guid}`, category `Custom Uploads {self.abbr}`) |', f"| Procedure | `{self.proc}`, single call for the whole file |", f'| Writes through | {self.kind} `{self.target}` |',
             f'| Commit | {self.commit} |', f"| Importer | {', '.join(s[0] for s in g.importer()) or 'none'} |", f"| Templates | {', '.join(l['name'] for l in self.layouts) or 'Default'} |\n", '## Columns\n',
             '| # | Column | Heading | Interface column | Type | Flags | Default |\n|---|---|---|---|---|---|---|']
        for i, c in enumerate(self.all_columns(), 5):
            flags = ', '.join(f for f, on in (('required', c.get('required')), ('read only', c.get('ro')), ('hidden', c.get('hidden')), ('list', c.get('lov')), ('free text', c.get('lov') and c.get('free_text')), ('id resolved in the procedure', c.get('idlist'))) if on)
            L.append(f"| {i} | {c['col']} | {'(segment names)' if c['col'] in self.dynamic else F.md(self.heading[c['col']])} | {c.get('name', '(added)')} | {c['ctype']} | {flags} | {F.md(c.get('default') or '', 90)} |")
        if self.rules:
            L += ['\n## Column headings\n', f'{len(self.rules)} column translation rule(s), restricted to this upload, in the column headings file: import it after the upload file, since the import skips a rule whose upload does not exist yet.\n']
            L += [f'- {t}' for t in self.hnotes]
        L += ['\n## Interface columns outside the sheet\n', '| Interface column | Value in the procedure | Why |\n|---|---|---|']
        why = {'run': 'evaluated once per upload', 'fixed': 'constant, profile or session default', 'rowseq': 'sequence per row', 'none': 'no value', 'drop': 'not converted', 'flex': 'flexfield cell, replaced by its segment columns'}
        for c in self.cols:
            if c.get('role') != 'sheet':
                L.append(f"| {c['name']}{' (alias)' if c['alias'] else ''} | `{c.get('expr', 'null')}` | {why.get(c.get('role'), '')} |")
        L += ['\n## Parameters\n', '| Parameter | WebADI | Type | Default |\n|---|---|---|---|', '| Upload Mode | - | LOV | |']
        L += [f"| {p['name']} | {p['source']} parameter `{p['webadi']}` | {p['type']} | {F.md(p['default'] or '')} |" for p in self.params]
        asg = getattr(self, 'assigned', [])
        table = lambda rows: ['| Level | Value | Application |\n|---|---|---|'] + [f"| {lv} | {F.md(v)} | {a or ''} |" for lv, v, a in rows]
        users = getattr(self, 'users', [])
        L += ['\n## Assignments\n'] + (table(asg) if asg else
                                        ['None. No form function opens this integrator, and an upload is assigned at Function level only. Its own functions are on the menus of the responsibilities below: the customer assigns the upload in the setup form, '
                                         'or the override `"assignments": "responsibility"` writes them into the file as Responsibility assignments.\n'] + table(users) if users else
                                        ['None: only the generic Create Document functions open this integrator, so the definition does not say who uses it. Ask the customer which responsibilities need the upload.'])
        todo = list(dict.fromkeys(self.todo + [f'{c}: {k} `{cls}`' for c, cls, k in dict.fromkeys(g.java) if not any(c in t for t in self.todo)]))
        L += ['\n## Decide or verify\n'] + [f'- {t}' for t in todo] + ['- the Success SQL echoes the uploaded rows: source it from the tables the upload writes once the keys are known',
                                                                         '- read the API and importer source for what the definition does not hold: how a row error is reported, what one run id or batch may contain, which results come back per row']
        return '\n'.join(L) + '\n'


def document(abbr, uploads):
    """One import file: the category, the uploads and their assignments."""
    cat = f'Custom Uploads {abbr}'
    L = ['<ROOT>', '<CATEGORIES>', ' <CATEGORIES_ROW>', f'  <BASE_CATEGORY>{esc(cat)}</BASE_CATEGORY>', '  <CATEGORY_TRANSLATIONS>', '   <CATEGORY_TRANSLATIONS_ROW>', '    <LANGUAGE>US</LANGUAGE>', f'    <CATEGORY>{esc(cat)}</CATEGORY>',
         '   </CATEGORY_TRANSLATIONS_ROW>', '  </CATEGORY_TRANSLATIONS>', ' </CATEGORIES_ROW>', '</CATEGORIES>', '<REPORTS>']
    asg = []
    for u in uploads:
        L += u.report_row()
        asg += u.assignment_rows()
    L.append('</REPORTS>')
    if asg:
        L += ['<ASSIGNMENTS>'] + asg + ['</ASSIGNMENTS>']
    return '\n'.join(L + ['</ROOT>']) + '\n'


def rules_document(uploads):
    """A second import file: the column translation rules that head the uploads' columns, each restricted to its upload."""
    L = ['<ROOT>', '<DYNAMIC_COLUMN_TRANSLATION_RULES>']
    for u in uploads:
        for name, sql in u.rules:
            L += [f'<!-- loader xml for Enginatics Blitz Report translation rule: {esc(name)} -->', ' <DYNAMIC_COLUMN_TRANSLATION_RULES_ROW>', f'  <RULE_NAME>{esc(name)}</RULE_NAME>', f'  <RULE_SQL>{esc(sql)}</RULE_SQL>', '  <ENABLED>Y</ENABLED>',
                  '  <REPORTS>', '   <REPORTS_ROW>', f'    <GUID>{u.guid}</GUID>', '   </REPORTS_ROW>', '  </REPORTS>', ' </DYNAMIC_COLUMN_TRANSLATION_RULES_ROW>']
    return '\n'.join(L + ['</DYNAMIC_COLUMN_TRANSLATION_RULES>', '</ROOT>']) + '\n'


def view_expr(name, g):
    base = re.sub(r'[^a-zA-Z0-9]+', '_', name).encode('utf-8')[:18].decode('utf-8', 'ignore').strip('_').lower()
    return f"'xxen_{base}_'||lpad(ora_hash(hextoraw('{g}'),9999),4,'0')||'_u'"


def write(path, text):
    path.write_text(text.replace('\r\n', '\n').replace('\n', '\r\n'), encoding='utf-8', newline='')


HEADER = '''/***********************************************************************************************/
/*  Upload procedures of the Blitz Uploads converted from WebADI integrators.                  */
/*  Each procedure processes one uploaded file through the integrator's own interface.         */
/***********************************************************************************************/'''
HELPERS = '''procedure write_log(p_text in varchar2) is
begin
  if fnd_profile.value('XXEN_REPORT_DEBUG')='Y' then
    xxen_report.write_log(replace(p_text,chr(0),' '));
  end if;
end write_log;


procedure write_exception(p_text in varchar2) is
begin
  xxen_report.write_log(replace(p_text,chr(0),' ')||chr(10)||dbms_utility.format_error_stack||dbms_utility.format_error_backtrace);
end write_exception;'''


def assemble(package, out, procs, views):
    pk = package.lower()
    spec = [f'create or replace package apps.{pk} authid definer is', HEADER, '']
    body = [f'create or replace package body apps.{pk} as', HEADER, '', '', HELPERS]
    open_items = []
    for code, text in procs:
        text = text.replace('\r\n', '\n').strip('\n')
        if '$view$' in text and code not in views:
            open_items.append(f'{code}: no view name (run upload_views.sql on the build instance and pass its output as --views)')
        text = text.replace('$view$', views.get(code, '$view$'))
        n = len(re.findall(r'--review:', text))
        if n:
            open_items.append(f'{code}: {n} --review: marker(s) left in the procedure')
        m = re.match(r'procedure\s+(\w+)', text)
        spec += [f'procedure {m.group(1)};', '']
        body += ['', '', text]
    spec += [f'end {pk};', '/', '']
    body += ['', '', f'end {pk};', '/', '']
    write(out / f'{package.upper()}.pks', '\n'.join(spec))
    write(out / f'{package.upper()}.pkb', '\n'.join(body))
    return open_items


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('path')
    ap.add_argument('--abbr', help='customer abbreviation (default: manifest.txt)')
    ap.add_argument('--package', help='assemble this package from the procedure files')
    ap.add_argument('--out', help='output folder (default: next to the definitions)')
    ap.add_argument('--views', help='file with <INTEGRATOR>=<view name> lines, the output of upload_views.sql')
    ap.add_argument('--force', action='store_true', help='rewrite existing procedure files')
    args = ap.parse_args()
    path = pathlib.Path(args.path)
    if path.is_file():
        ldts, root = [path], path.parent
    else:
        ldts, root = sorted(path.glob('*_integrator.ldt')) or sorted(path.glob('*/*_integrator.ldt')), path
    if not ldts:
        sys.exit(f'no *_integrator.ldt under {path}')
    meta_dir = root if (root / 'manifest.txt').exists() else root.parent
    meta = F.manifest(meta_dir)
    prefixes = [p.strip() for p in re.split(r'[,;\s]+', meta.get('custom_object_prefix', '')) if p.strip()]
    abbr = args.abbr or meta.get('customer_abbreviation', '')
    if not abbr:
        sys.exit('no customer abbreviation: pass --abbr')
    out = pathlib.Path(args.out) if args.out else root
    views = {}
    if args.views:
        for line in pathlib.Path(args.views).read_text(encoding='utf-8', errors='replace').splitlines():
            if '=' in line:
                k, v = line.split('=', 1)
                views[k.strip()] = v.strip().lower()
    vsql, procs, done = ['set heading off feedback off pagesize 0 linesize 200'], [], []
    for ldt in ldts:
        integ = F.Integrator(ldt, prefixes)
        if integ.kind != 'Upload':
            continue
        folder = out / integ.code if args.out else ldt.parent
        folder.mkdir(parents=True, exist_ok=True)
        of = folder / f'{integ.code}_upload.json'
        over = json.loads(of.read_text(encoding='utf-8')) if of.exists() else {}
        u = Upload(integ, abbr, over)
        u.package = args.package
        pf = folder / f'{integ.code}_procedure.sql'
        draft = u.procedure()
        if args.force or not pf.exists():
            write(pf, draft)
        u.view = views.get(integ.code, '$view$')
        base = re.sub(r'[^A-Za-z0-9]+', '_', u.name).strip('_')
        write(folder / f'{base}.xml', document(abbr, [u]))
        if u.rules:
            write(folder / f'{base}_column_headings.xml', rules_document([u]))
        done.append(u)
        write(folder / f'UPLOAD_NOTES_{integ.code}.md', u.notes())
        vsql.append(f"select '{integ.code}='||{view_expr(u.name, u.guid)} from dual;")
        procs.append((integ.code, pf.read_text(encoding='utf-8')))
        print(f"{integ.code}: {u.name}, {len(u.all_columns())} columns, {len(u.layouts) or 1} template(s), {len(u.params)} parameter(s), {len(set(u.todo))} point(s) to decide")
    write(out / 'upload_views.sql', '\n'.join(vsql) + '\n')
    if done:
        write(out / f'uploads_Custom_Uploads_{abbr}.xml', document(abbr, done))
    if any(u.rules for u in done):
        write(out / f'uploads_Custom_Uploads_{abbr}_column_headings.xml', rules_document(done))
    if args.package:
        for item in assemble(args.package, out, procs, views):
            print('open:', item)
        print(f'wrote {out / (args.package.upper() + ".pkb")}')


if __name__ == '__main__':
    main()
