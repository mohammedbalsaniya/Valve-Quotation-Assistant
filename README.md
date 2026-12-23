# Valve Quotation Assistant

A local, engineer-in-the-loop prototype for processing valve RFQs. It accepts selectable-text PDFs, Excel requirement schedules, and CSV schedules; identifies line items; extracts conservative technical fields with editable JSON dictionaries and regexes; stores requirements/review state in SQLite; searches authorized company datasheets and other local references; and exports a generic, unbranded Excel quotation workbook.

This prototype uses no paid APIs or hosted AI services. Company datasheet PDFs are read from the configured local folder and indexed locally; neither the PDFs nor their extracted text index are sent to a service. The source folder and generated private index are git-ignored. Extraction is not engineering approval. Fuzzy matches and technical references are candidate aids only. Values are never filled from a reference without explicit human action; unsupported and unresolved quotation cells stay blank.

## Requirements and run

Python 3.11+ is recommended (the project is compatible with Python 3.12).

```bash
python -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

A secret-free `.env` is included for local configuration. `.env.example` documents the same defaults. Edit `DATABASE_PATH`, `REFERENCE_DIR`, `LOCAL_REFERENCE_INDEX_DIR`, `COMPANY_DATASHEET_DIR`, or `MAX_UPLOAD_MB` as needed. Relative paths resolve from the project directory. SQLite is initialized automatically under `data/database/`.

## Workflow

1. In **Upload RFQ**, upload a text-based PDF, XLSX, or CSV schedule, or select the included PDF sample. Uploads are processed in memory and source files are not retained. It supports both numbered descriptions and varied schedule columns such as `Valve Type`, `Size`, `P&ID`, `Comment Code`, `Detailed Page`, `Document Number`, `Description`, `MOC`, `Service`, `Corrosion Allowance`, `TOTAL QTY`, `Commodity Code`, and `Tag No`. Non-valve notes, document references, compliance rows, and rows without a recognized valve family and nominal size are excluded from quotation items. Unrecognized source columns are retained in the workbook's **Customer Source** sheet. Scanned PDFs are identified but OCR is not included.
2. In **Extracted Requirements**, correct item, tag, description, and quantity; editing a description reruns extraction. Original source text remains visible.
3. In **Review Specifications**, inspect each extracted field and source, edit values, add blank missing fields, and mark customer values reviewed/accepted. Possible reference matches can be attached as suggestions; an engineer must verify the datasheet applies and accept a suggestion before its value appears in an exported quotation.
4. **Technical Reference Library** indexes PDFs in `COMPANY_DATASHEET_DIR` automatically on the local machine and supports other local PDFs and structured JSON metadata. Use **Build/update structured datasheet dataset** to extract searchable label/value rows from the five company PDFs into `data/datasets/company_datasheets.json`, retaining document revision, commodity code, and PDF page citations. In **Review Specifications**, select a quotation field to search the dataset and attach a candidate value for review. A match does not establish suitability or applicability; the engineer must confirm the valve family, size, class, commodity code, and cited page before accepting it.
5. **Export Quotation** offers two separate draft workbooks: the generic technical format and the friend's company schema (`Sr no`, `Tag Nos`, `Valve Type`, `Bore Type`, `Size`, `Class`, `Design Type`, `Seat Type`, `Ends`, `Design Std`, `Body`, `Ball / Disc`, `Seat Retainer`, `Stem`, `Trims`, `Soft Seat`, `Seals`, `Packing`, `Spring`, `Bolting`, `NACE`, `NDE`, `Operation`, `Qty`, `Offers`, `Total`). An imported `Valve Type`, `Type of Valve`, or `Item Name` is kept as the base value, and an available design is appended when it is not already included; an explicitly blank source cell stays blank for human completion. Datasheet-derived technical values appear only after engineer approval. The generic workbook includes source and review sheets; prices stay blank.

Company mapping lookups first use a valid `HV...` Commodity Code from the customer's source columns; an absent, unrecognized, or unmatched code falls back to family/size/class/ends/body/bore/operation matching. Mapping values populate only blank review fields and remain unapproved until an engineer accepts them. Quotation exports normalize nominal size, pressure class, end facing, bore, and operation labels; commercial offer and total fields remain blank.

The separate offline `src/build_dataset.py` utility reads the page-text JSON files in `data/database/local_company_references/` and writes the Commodity Code lookup to `data/database/valve_mapping.json`. Run it from the project directory with `python3 src/build_dataset.py`. Gate/globe label and value blocks are paired positionally only when their counts and recognizable field types agree; irregular extracted blocks use the existing content-based field matcher instead. Ball-valve label/value extraction and index-page parsing remain separate.

## Project layout

- `app.py` — Streamlit interface
- `src/` — PDF reader, parser, normalization/dictionary matching, extraction, references, validation, SQLite, export
- `data/dictionaries/*.json` — editable valve and technical vocabulary
- `data/references/` — public/other reference metadata
- `data/database/local_company_references/` — generated local-only text index for authorized company datasheets (git-ignored)
- `data sheet/` — local authorized company datasheet PDFs (git-ignored; configure the exact folder path in `.env`)
- `samples/sample_rfq.pdf` — generated demonstration RFQ
- `tests/` — unit tests for PDF, dictionaries, extraction, parsing, and Excel export

To run tests: `pytest -q`.

## Scope and limitations

Supported valve-family detection includes Ball, Butterfly, Double Block & Bleed, Gate, Globe, Check, and Monoflange valves. RFQ parsing and reference search are heuristic, so users should verify and correct every line. OCR, automatic drawing/image interpretation, live web fetching, client-specific quotation layouts, and paid integrations are out of scope. Scanned datasheets are listed but cannot be searched until OCR is added. The generic workbook does not invent prices; Unit Price and Total remain blank for manual completion.
