---
name: migrate-webadi
description: Convert a customer's Oracle WebADI integrators, gathered by the Blitz Report Custom Reports Converter (Include WebADI Integrators), into Blitz Uploads - inventory the gathered zip, generate a form analysis document per integrator from its definition, decide between a template of a shipped upload and a new upload, draft each new upload (definition, procedure, review notes) with the generator, finish it keeping the integrator's commit behaviour and importer, test it without a workbook through the test script generator, and prove it against the customer's own spreadsheet on an instance of the customer's release.
metadata:
  title: Migrate WebADI Integrators
  category: Migration
---

## When to use

A customer ran the **Blitz Report Custom Reports Converter** with Include WebADI Integrators and selected integrators of program type WebADI Integrator. The gathered zip (`CONV_<ABBR>_<request id>_<timestamp>/`) holds one folder per integrator. This skill turns each one into a Blitz Upload, a template of a shipped upload, a report, or a documented "nothing to convert".

Read `webadi-migration` skill first: it holds the decisions (category, commit behaviour), the gathered file layout and the WebADI metadata facts this skill relies on. The build itself follows `upload-development` skill and the `upload-builder` skill; this skill supplies their input and the WebADI-specific steps.

## Arguments

- The customer abbreviation (category `Custom Uploads <ABBR>`).
- The gathered zip or its unzipped folder.
- Optionally one integrator code to process only that one.

## Instance

Build and test on an instance of the customer's EBS release where you can compile packages and import content. The integrator's API must exist there: several Oracle integrators exist only on 12.2 (Quoting - Create Quote, Field Service Debrief), and a customer integrator needs its gathered objects compiled first. Check before building: `select ao.object_name, ao.status from all_objects ao where ao.object_name='<API PACKAGE>' and ao.object_type='PACKAGE BODY'`.

Preparing the build instance for a customer-built integrator:

- Compile the gathered `.sql` files of every integrator and program folder in dependency order (sequences and tables, then views and package specs, then bodies), and recompile until the invalid count stops falling. What stays invalid names objects outside the gather: ask for them (step 1.4).
- The gather holds database objects and FNDLOAD definitions, not the customer's setup: the custom application, descriptive flexfields, lookups, profile values and importer programs exist on the build instance only when you load them. A test there reaches the row API and stops where the code needs that setup (flexfield validation, program submission, a chart of accounts or organization id the customer's code names as a literal). Record per integrator how far the build instance took the test; the rest is proven on the customer's test instance.
- Define each customer descriptive flexfield on the build instance from the customer's definition before testing its upload. Without it the flexfield validation rejects every row before the row API is called, so the test never reaches the path of a row that succeeds, and the sheet shows the build instance's headings instead of the customer's.

## Workflow

### 1. Inventory

1. Unzip into a working folder; read `manifest.txt` (abbreviation, custom object prefix) and `gather_summary.txt`.
2. Run `python ${CLAUDE_PLUGIN_ROOT}/skills/migrate-webadi/webadi_fad.py <gathered folder> [--content <folder of shipped upload XMLs>]`. It writes `webadi_inventory.md` into the folder, `FAD_<INTEGRATOR>.md` into each integrator folder that uploads data, and `<INTEGRATOR>_download_sql.md` for each download-only integrator. `--content` (or the environment variable `BLITZ_CONTENT_DIR`) points at exported shipped uploads (`content/r12/uploads` in the Blitz Report repository), so that the document names shipped uploads that already cover the integrator.
3. Route each integrator by its kind in the inventory:

| Kind | Meaning | Route |
|---|---|---|
| Upload | an interface of type Table, API or Java upload class | steps 2 to 6 |
| Download only | every interface is download only: WebADI fills a sheet from SQL and uploads nothing | a report: convert `<INTEGRATOR>_download_sql.md` with the `migrate-custom-reports` skill |
| No interface | no interface and no SQL download: a shell, or an integrator driven entirely by Java | nothing to convert; ask the customer what they upload with it |

4. Ask the customer, in one message, for what the definition cannot give:
   - per integrator, the layout they use and one spreadsheet they uploaded, with its row count: the acceptance reference of step 5, and the only evidence of which columns they really fill;
   - for every importer program the document flags as customer-built: a converter run that selects that program as a concurrent program, so that its definition and executable are gathered;
   - the source of every customer Java class the document names (validators, defaults, download classes).
   - for every importer program: the argument text of one request the integrator submitted (report FND Concurrent Requests), the reference for flag and constant arguments;
   - for every customer descriptive flexfield the document names: its definition, through the report FND Descriptive Flexfields (Name, the flexfield names semicolon-separated, Show LOV Query Yes). Its segment names head the upload's columns, and the build instance needs the flexfield to test the upload.
   - where the inventory's next step says re-gather: a converter run after upgrading Blitz Report, and meanwhile the DDL of the objects the documents list as not gathered, through the report DBA Objects (`webadi-migration` skill, Gathered files).

### 2. Review the form analysis document

The document is generated: verify each section against the API source before building on it.

- Read the package the interface calls (section 6) and the importer (section 7): a customer package from the gathered `.sql` files, an Oracle one from the instance. Establish what the row procedure does (stages into a table or calls a public API), how it reports an error (raises, returns a status, writes an error table), what groups rows into one importer call (the GROUP columns, often a record id from a sequence), and what the cleanup procedure deletes.
- Section 2 is the sheet the user sees: the column order, read-only columns and defaults of the layout the customer uses.
- Every Java validator or default in section 12 is logic WebADI ran outside the database. Find what it checks in the API source first (the API often repeats the check); otherwise read the class, and reproduce it in the upload package as a row error.
- Section 5 drafts each list of values from the WebADI table validation. Replace a draft with a shared Blitz Report list wherever one covers the same table, and copy the shipped list's where clause for a security-scoped table (`upload-development` skill, Reuse Existing LOVs).
- Tokens without a known equivalent are listed under Open questions; resolve every one.
- For a customer-built integrator write a source review before finishing its procedure, every statement with file and line: the row call and its arguments against the package spec; what the row call writes (the staging table, its key and the sequence that assigns it); how an error is reported (raised, message stack, status column); the state the package keeps between rows; what groups rows into one importer run; each importer step with its arguments and the status, message and result columns the importer program fills; the download; the setup the code depends on (flexfields, lookups, profiles, ids written as literals); the conversion risks. One review per integrator is independent work: run them in parallel.

### 3. Classify

- A shipped upload that covers the columns of section 2: deliver a template of it, in its own category (decision in `webadi-migration` skill). A few missing columns are an enhancement of that upload: raise it as a product change, never as a customer-specific copy.
- A customer-built integrator (section 1) names the customer's own package or table, so the shipped candidates of section 11 match it only by product code. Classify it by what that package writes: read its row and importer procedures, and when they stage into an Oracle interface table or call an Oracle public API that a shipped upload already feeds, compare the columns with that upload. The customer's own validations and derivations in the package are logic to keep, as for a Java validator.
- Otherwise a new upload in category `Custom Uploads <ABBR>`.

### 4. Build

1. Draft every new upload: `python ${CLAUDE_PLUGIN_ROOT}/skills/migrate-webadi/webadi_upload.py <gathered folder> --abbr <ABBR> --package XXEN_<ABBR>_UPLOAD --out <build folder>`. Per integrator it writes the upload XML (rewritten on every run), the procedure draft `<INTEGRATOR>_procedure.sql` (written once, then yours) and `UPLOAD_NOTES_<INTEGRATOR>.md` with the columns, the parameters and every point to decide or verify; into the build folder the category file holding every upload, `upload_views.sql` and the assembled package. A decision goes into `<INTEGRATOR>_upload.json` next to the procedure (keys in the script header), never into the generated XML, so that a rerun keeps it.
2. Import the category file on the build instance, which creates the upload views, then the column headings file, run `upload_views.sql` there and pass its output as `--views`, so that the package names the views, then compile spec and body. The XML comes first: the package does not compile before its views exist.
3. Finish each procedure from the source review (below), rerun the generator, and keep the per-upload XMLs clean under `${CLAUDE_PLUGIN_ROOT}/scripts/lint_upload_xml.py` and the package under `${CLAUDE_PLUGIN_ROOT}/scripts/lint_plsql.py`.
4. Follow the `upload-builder` skill for everything the draft leaves open (shared lists, descriptions, the main SQL of a download), and keep the processing WebADI used: call the integrator's own API or interface, never a reimplementation of it.

What the draft already decides:

- Both commit modes run in the single-call mode. All Rows: one savepoint before the first row, a file-level flag that a row the framework rejected also sets, and on any failure a rollback to the savepoint with every row in error, the cause on the failing rows. Each Row: a savepoint per row.
- An id the API takes is resolved in the procedure from the cell's display value with the list's own query.
- A default WebADI evaluates once per document (the sequence default of a run or batch id in the context or header block) is evaluated once per upload, before the first row.
- The row message is the FND message stack, else the error text without its `ORA-20nnn` prefix; the stack is cleared before each row call.
- A table interface row is inserted by the procedure, its rowid kept in the hidden Char column `INTERFACE_ROWID`.
- The importer steps run in the same procedure after the row statuses are written, in a block of their own: WebADI commits the uploaded rows before the importer runs, so the savepoint covers the row phase only, and once the importer has started nothing is rolled back.
- A parameter of the WebADI upload page that the importer takes becomes an upload parameter and a hidden column holding its value, which the procedure reads from the rows.
- Each layout becomes a template with the layout's columns.
- Each column is headed by the prompt its WebADI sheet shows, and each flexfield segment column by its segment names with the segments per context as its cell comment, through the column translation rules of the headings file (`webadi-migration` skill, Column headings).
- Assignments are written at Function level only.

What you finish by hand:

- Every `--review:` marker of the draft.
- The key that ties a sheet row to what it wrote. Where the row procedure assigns one from a sequence, read `<sequence>.currval` directly after the row call into the hidden Char column `STAGING_KEY` (override `extra_columns`), written in the status `forall`; otherwise use the run or batch id of the upload plus the business key of the row. A row the API skips by design gets no key: report it as skipped, not as an error.
- The importer's result per row. After the wait, join the upload view to the staging table by the key (outer join, restricted to this run and request) and set status and message row by row: a rejected row gets the importer's message, a processed row the document number the importer stored, else the WebADI success message, and a row left untouched by a failed request the request's status. A message never shows an internal id.
- Every argument of the row call and of each importer step against the package spec. A WebADI checkbox parameter passes Y or blank: pass what the program's code tests for, which the program's value set does not tell (the Submit Request form enforces it, a submission from code does not). The argument text of a request the customer's WebADI submitted is the reference.
- The application an importer program is submitted with: the importer's `APPLICATION` attribute, confirmed by `manifest.txt` (`webadi-migration` skill).
- A context field the layouts default differently (a document type per layout): WebADI enters it once per document, and one upload column has one default, so derive it in the procedure from the template or make it a required list column, and reject a file that mixes values where the importer reads one.
- A display value that can match several ids (a customer name, an item in several organizations): raise a row error naming the column instead of taking the first match.
- The Success SQL: source it from the table the upload wrote, joined by the key (override `success_source`).
- The flexfield columns, from the customer's definition: `flex_columns` for a flexfield defined on other columns than `ATTRIBUTE<n>`, `"template": false` for each segment column no context displays, and another heading (override `heading`) where the notes report a prompt that several columns share.

The finishing of one procedure can be delegated to another agent with the draft, the notes, the source review and the gathered source. Treat what comes back as a proposal: check each change against the source, then compile and test it. A finish done without the instance typically goes wrong on the program's application (taken from the gathered program export), on flag values (taken from the value set), and on messages that show ids.

The mapping:

| WebADI | Blitz Upload |
|---|---|
| Line block columns, in layout order | Upload columns, headed by the prompt the sheet shows |
| Context and header block columns | An upload parameter when the value scopes the whole file (ledger, budget, organization), otherwise a column repeated on every row; the Database context value is dropped |
| Required interface column outside the layout | A hidden column with its default, or set in the procedure |
| Alias column (interface column type 2) | A column the user sees that feeds a flexfield or list; not passed to the API |
| Document parameter (`$PARAM$`) | An upload parameter; defaults and lists read it as `:$flex$.<parameter name>` |
| Upload page parameter the importer takes (`7=REQUEST`) | An upload parameter and a hidden column holding its value |
| Layout | A template with the layout's columns |
| Table validation | A list of values: the shared list, else the section 5 draft |
| Key flexfield (and its segments) | Concatenated segments with segment lists (`xxen_util.kff_segment_lov`); a combination id resolved in the procedure |
| Descriptive flexfield (and its segments) | Attribute columns with segment lists and validation, headed by their segment names; what the draft leaves open follows the `add-dff-to-upload` skill |
| Expanded SQL column set (period amounts) | One row per expanded value (a period and its amount), or fixed columns when the set is fixed |
| Java validator or default | A check or derivation in the procedure, from what the class does |
| SQL, constant, profile, parameter or environment default | `DEFAULT_VALUE` from section 4 |
| Sequence default per row | Assigned in the procedure |
| Sequence default of a context or header field (run id, batch id) | Assigned once per upload in the procedure |
| API interface (types 2 and 5) | The upload procedure calls the API once per row with the section 6 parameters, and turns its error into the row message; with a staging table, the row's key goes into the hidden column `STAGING_KEY` |
| Table interface (type 1) | The procedure inserts the interface row, keeping its rowid in the hidden column `INTERFACE_ROWID`; the Success SQL reads the interface row back |
| Importer with GROUP columns | A loop in the upload procedure over the distinct group values of the uploaded rows, after the row phase |
| Sequence importer step | Read once per group, its value passed to the later steps that name it |
| PL/SQL importer step | Called once per group, in step order |
| Concurrent request importer step | Submitted per group with the mapped arguments, committed, waited for, its result read back row by row |
| Errored rows and error lookup steps | A cursor after the importer that reads each row's error from the interface table and sets the row message |
| Cleanup PL/SQL | Called at the end of the group's importer steps |
| Commit All Rows | Single-call mode with one savepoint for the whole file: one rejected row errors every row and the importer does not run |
| Commit Each Row | Row by row |
| Download content SQL | The main SQL, for Create and Update |
| FORM functions of the responsibilities file | Function assignments; with none, the update function of the form that maintains the entity, or no assignment. The responsibilities of the file become Responsibility assignments only on the product owner's decision (override `"assignments": "responsibility"`) |

Section 11 of the document names the package the upload procedure goes into (decision in `webadi-migration` skill):

- An integrator that writes an Oracle API or table: the module package `XXEN_<MODULE>_UPLOAD` in `sql/extensions`, the module being the product code of that API or table (`ASO_WEBADI_PVT` gives `XXEN_ASO_UPLOAD`, `GL_BUDGET_INTERFACE` gives `XXEN_GL_UPLOAD`). Add the procedure to the existing package, else create it. The package ships to every customer, so call an API that not every release it ships to has (the 12.2-only `ASO_WEBADI_PVT` in a package that also runs on 12.1.3) through `execute immediate` only: a static reference makes the whole module package invalid wherever the object is missing. Compile it on every release it ships to before delivery.
- An integrator that writes through the customer's own package or table: `XXEN_<ABBR>_UPLOAD`, delivered with the uploads to that customer only and kept out of `sql/extensions`, in the layout of a converted report's package (`custom-reports-migration` skill). It compiles only where the customer's objects exist, so it calls them statically; compile those objects on the build instance first.

Every package is `${CLAUDE_PLUGIN_ROOT}/scripts/lint_plsql.py` clean.

### 5. Test

`python ${CLAUDE_PLUGIN_ROOT}/skills/migrate-webadi/webadi_test.py <test.json> --out <test.sql>` writes a SQL*Plus script that stages rows as the Excel add-in does, submits the upload, waits for it and its child requests, and prints each row's status and message and your check queries. It needs no workbook, so it also runs on an instance you reach only over SQL. Give each row every hidden and defaulted column the procedure needs, and list values as the sheet shows them. Keep one JSON per case in the build folder: together they are the regression set after every change.

Cases per upload, in addition to the test matrix of `upload-development` skill (section J):

- One row the API rejects: the API's own message arrives as the row message.
- For All Rows: a file with one row outside a list creates nothing (a check query on the table the upload writes) and reports every row.
- A clean file through every importer step, with the result read back per row.
- For a group importer: two groups in one file, each processed once.
- The customer's spreadsheet, row for row through the Blitz upload, and the same rows through WebADI on the build instance where the integrator runs there; compare the records each creates.

### 6. Deliver

- New uploads: one XML per category with every upload of it, the column headings XML, plus the package files. Install order: import the uploads XML, then the column headings XML, then compile the package spec and body.
- A template of a shipped upload: as an Outcome 1 template of `custom-reports-migration` skill, the shipped upload's XML with the template and without an `ASSIGNMENTS` block.
- Per integrator, a line in the delivery mail with its route (upload, template, report, nothing to convert), the input still open from step 1, and what the build instance could not prove.
- Tell the customer where the upload behaves differently from the integrator: a run or batch id WebADI kept per document is new for every upload, so a duplicate check keyed on it no longer stops a second upload of the same file; a failed All Rows file shows an error on every row, with the cause on the rows that failed. Tell them as well what deleting an upload leaves behind (`webadi-migration` skill, Column headings).
