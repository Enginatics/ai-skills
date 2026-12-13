"""Write the SQL*Plus script that runs one upload test without a workbook: it stages the rows as the Excel add-in does, submits the upload, waits and prints each row's status and message.

usage: python webadi_test.py <test.json> [--out <test.sql>]

<test.json>:
  {"upload": "<upload name>", "template": "<template name>",
   "user": "<FND user name>", "responsibility_key": "<responsibility key>",
   "init": ["<PL/SQL statement run after apps_initialize>;"],
   "wait_seconds": 600,
   "rows": [{"<UPLOAD COLUMN NAME>": "<value>", ...}],
   "checks": ["<select ... where x.run_id=:run_id>"]}

A row names the upload's SQL column names. A value is what the sheet cell would hold: the display value of a list column, a date as YYYY-MM-DD
(with HH24:MI:SS for a date with time), a number with a period as decimal separator. ACTION_ takes the code C (the default), U or D.
MODIFIED_COLUMNS_ defaults to every column the row gives a value for, as for a typed or pasted row; set it to test an update of single columns.
Column defaults are not applied by this path on every build: give each row every hidden and defaulted column the procedure needs.
The checks are queries printed after the run; :run_id and :request_id are the upload's run and request.
The script starts with a connect-free SQL*Plus header: run it as the apps user of the build instance, as your environment file describes.
"""
import argparse
import json
import pathlib
import sys


def q(text):
    return "'" + str(text).replace("'", "''") + "'"


def script(test):
    rows = test['rows']
    assign = []
    for i, row in enumerate(rows, 2):
        for name, value in row.items():
            if value is None or value == '':
                continue
            if len(name.encode()) > 30:
                sys.exit(f'{name}: an upload column name has at most 30 bytes')
            assign.append(f"  l_rows({i})({q(name.upper())}):={q(value)};")
        if not row:
            sys.exit(f'row {i - 1} is empty')
    init = ''.join(f'  {x.rstrip().rstrip(";")};\n' for x in test.get('init', []))
    checks = ''.join(f'{x.rstrip().rstrip(";")};\n' for x in test.get('checks', []))
    template = q(test['template']) if test.get('template') else 'null'
    return f'''set serveroutput on size 1000000
set linesize 4000
set trimspool on
set feedback off
set define off
variable run_id number
variable request_id number
declare
type row_type is table of varchar2(4000) index by varchar2(30);
type rows_type is table of row_type index by pls_integer;
l_rows rows_type;
l_records xxen_upload_records_tab:=xxen_upload_records_tab();
l_report_id pls_integer:=xxen_report.report_id({q(test['upload'])});
l_line varchar2(32767);
l_modified varchar2(4000);
l_value varchar2(4000);
l_message varchar2(4000);
l_phase varchar2(80);
l_status varchar2(80);
l_dev_phase varchar2(80);
l_dev_status varchar2(80);
l_done boolean;
begin
  for c in (
  select
  fu.user_id,
  fr.responsibility_id,
  fr.application_id
  from
  fnd_user fu,
  fnd_responsibility fr
  where
  fu.user_name={q(test['user'])} and
  fr.responsibility_key={q(test['responsibility_key'])}
  ) loop
    fnd_global.apps_initialize(c.user_id,c.responsibility_id,c.application_id);
  end loop;
  fnd_profile.put('XXEN_REPORT_ACCESS','S'); --a function assignment matches only when the upload is opened from its form
{init}{chr(10).join(assign)}
  for i in 1..{len(rows) + 1} loop
    l_line:=null;
    l_modified:=',';
    for c in (
    select
    xuc.column_number,
    xuc.column_name
    from
    xxen_upload_columns xuc
    where
    xuc.report_id=l_report_id and
    xuc.column_name<>'UPLOAD_ROW'
    order by
    xuc.column_number
    ) loop
      if i>1 and (c.column_number<3 or l_rows(i).exists(c.column_name)) then
        l_modified:=l_modified||c.column_number||',';
      end if;
    end loop;
    for c in (
    select
    xuc.column_number,
    xuc.column_name,
    xuc.column_type
    from
    xxen_upload_columns xuc
    where
    xuc.report_id=l_report_id and
    xuc.column_name<>'UPLOAD_ROW'
    order by
    xuc.column_number
    ) loop
      l_value:=case when i=1 then c.column_name when l_rows(i).exists(c.column_name) then l_rows(i)(c.column_name) end;
      if i>1 then
        l_value:=
        case
        when c.column_name='ACTION_' then xxen_upload.action_meaning(nvl(l_value,xxen_upload.action_create))
        when c.column_name='STATUS_' then xxen_upload.status_meaning(nvl(l_value,xxen_upload.status_valid))
        when c.column_name='MODIFIED_COLUMNS_' then nvl(l_value,l_modified)
        when c.column_type like 'Date%' then fnd_number.number_to_canonical(to_date(l_value,'YYYY-MM-DD HH24:MI:SS')-to_date('1899-12-30','YYYY-MM-DD'))
        else l_value
        end;
      end if;
      l_line:=l_line||case when c.column_number>1 then chr(10) end||l_value;
    end loop;
    l_records.extend;
    l_records(i):=xxen_upload_records(i,l_line);
  end loop;
  :run_id:=xxen_upload.stage_upload_rows(l_report_id,null,l_records);
  l_message:=xxen_upload.submit_upload_process({q(test['upload'])},{template},null,:request_id,:run_id);
  commit;
  dbms_output.put_line('run_id: '||:run_id||', request_id: '||:request_id||' '||l_message);
  if :request_id>0 then
    l_done:=fnd_concurrent.wait_for_request(:request_id,5,{int(test.get('wait_seconds', 600))},l_phase,l_status,l_dev_phase,l_dev_status,l_message);
    for c in (select fcr.request_id from fnd_concurrent_requests fcr where fcr.parent_request_id=:request_id) loop
      l_done:=fnd_concurrent.wait_for_request(c.request_id,5,{int(test.get('wait_seconds', 600))},l_phase,l_status,l_dev_phase,l_dev_status,l_message);
    end loop;
    for c in (
    select
    fcr.request_id,
    fcr.phase_code,
    fcr.status_code,
    fcr.completion_text,
    fcr.logfile_name,
    fcr.outfile_name
    from
    fnd_concurrent_requests fcr
    where
    fcr.request_id=:request_id or
    fcr.parent_request_id=:request_id
    order by
    fcr.request_id
    ) loop
      dbms_output.put_line('request '||c.request_id||': phase '||c.phase_code||', status '||c.status_code||' '||substrb(c.completion_text,1,150));
      dbms_output.put_line('log: '||c.logfile_name);
      dbms_output.put_line('output: '||c.outfile_name);
    end loop;
  end if;
  for c in (
  select
  xud.upload_row,
  xxen_upload.status_meaning(xud.column2) status,
  xud.column3 message
  from
  xxen_upload_data xud
  where
  xud.run_id=:run_id
  order by
  xud.upload_row
  ) loop
    dbms_output.put_line('row '||(c.upload_row-1)||': '||c.status||' | '||substrb(replace(c.message,chr(10),' '),1,200));
  end loop;
end;
/
set pagesize 200
set feedback on
{checks}exit
'''


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('test')
    ap.add_argument('--out')
    args = ap.parse_args()
    test = json.loads(pathlib.Path(args.test).read_text(encoding='utf-8'))
    out = pathlib.Path(args.out) if args.out else pathlib.Path(args.test).with_suffix('.sql')
    out.write_bytes(script(test).replace('\r\n', '\n').encode('utf-8'))  # LF: a CRLF script piped into SQL*Plus on Linux does not end at its / line
    print(out)


if __name__ == '__main__':
    main()
