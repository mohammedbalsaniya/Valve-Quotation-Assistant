"""Streamlit UI for the local Valve Quotation Assistant MVP."""
from __future__ import annotations
import json, logging, os, re, time
from pathlib import Path
import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from src.database import Database
from src.pdf_reader import extract_pdf
from src.rfq_parser import enrich_items_from_pdf_text, parse_line_items
from src.rfq_importer import is_valid_valve_row, parse_requirement_spreadsheet
from src.specification_extractor import extract_item_specifications, refresh_item_specifications
from src.validation_engine import validate_specifications
from src.reference_manager import ReferenceManager
from src.reference_matcher import search_references
from src.match import (
    build_match_query as _build_match_query,
    fill_specs_from_mapping as _fill_specs_from_mapping,
    find_match,
    load_mapping,
)
from src.company_datasheet_dataset import (
    SPEC_FIELD_TO_QUOTE_COLUMN,
    load_company_datasheet_dataset,
    save_company_datasheet_dataset,
    search_company_datasheet_candidates,
)
from src.excel_exporter import build_quotation_rows, export_friend_quotation, export_quotation, prepare_draft_quotation_items, QUOTATION_FIELDS

ROOT=Path(__file__).resolve().parent
load_dotenv(ROOT/".env")
logging.basicConfig(level=logging.INFO)
logger=logging.getLogger(__name__)
def configured_path(name,default):
    value=Path(os.getenv(name,default)); return value if value.is_absolute() else ROOT/value
DB=Database(configured_path("DATABASE_PATH","data/database/valve_assistant.db"))
REFERENCES=ReferenceManager(configured_path("REFERENCE_DIR","data/references"))
LOCAL_REFERENCES=ReferenceManager(configured_path("LOCAL_REFERENCE_INDEX_DIR","data/database/local_company_references"))
COMPANY_DATASHEET_DIR=configured_path("COMPANY_DATASHEET_DIR","data sheet")
COMPANY_DATASHEET_DATASET=ROOT/"data/datasets/company_datasheets.json"
MAX_UPLOAD_MB=int(os.getenv("MAX_UPLOAD_MB","20"))
SPEC_FIELDS=["valve_type","bore_type","construction","size","pressure_class","body_material","ball_material","ball_disc_material","seat_retainer","stem_material","trim_material","seat_material","soft_seat","seals","packing","spring","bolting","operation","end_connection","design_standard","nace","nde","others"]

@st.cache_data(max_entries=2)
def cached_company_datasheet_dataset(path:str,modified_ns:int,size:int):
    return load_company_datasheet_dataset(path)

st.set_page_config(page_title="Valve Quotation Assistant",page_icon="🔧",layout="wide")
st.markdown("""<style>
.block-container{padding-top:1.6rem;max-width:1450px}.hero{padding:1.25rem 1.6rem;background:linear-gradient(110deg,#102b46,#205780);border-radius:12px;color:white;margin-bottom:1rem}
.hero h1{color:white;margin:0}.hero p{color:#d8e6f0;margin:.4rem 0 0}.stMetric{border:1px solid #e5e9ef;border-radius:10px;padding:12px;background:#fff}
</style>""",unsafe_allow_html=True)
st.markdown('<div class="hero"><h1>Valve Quotation Assistant</h1><p>RFQ extraction • engineer-led technical review • structured quotation export</p></div>',unsafe_allow_html=True)
with st.sidebar:
    st.markdown("### Navigation")
    page=st.radio("Go to",["Dashboard","Upload RFQ","Extracted Requirements","Technical Reference Library","Review Specifications","Export Quotation","Settings"],label_visibility="collapsed")
    rfqs=DB.list_rfqs()
    if rfqs:
        choices={f'#{r["id"]} · {r["filename"]} · {r["created_at"]}':r["id"] for r in rfqs}
        labels=list(choices); default=next((i for i,label in enumerate(labels) if choices[label]==st.session_state.get("rfq_id")),0)
        selection=st.selectbox("Active RFQ",labels,index=default)
        st.session_state["rfq_id"]=choices[selection]
    else:
        st.caption("Upload a PDF to create the first RFQ.")
    st.caption("Local processing only · no paid AI services")

def get_items():
    if not st.session_state.get("rfq_id"):
        return []
    rfq_id=st.session_state["rfq_id"]
    items=DB.get_items(rfq_id)
    rfq=DB.get_rfq(rfq_id)
    if rfq and Path(rfq["filename"]).suffix.lower()==".pdf":
        enrich_items_from_pdf_text(rfq.get("extracted_text",""),[item for item in items if not item.get("manually_edited")])
    for item in items:
        original_description=item.get("description")
        original_text=item.get("original_text")
        updated=refresh_item_specifications(item)
        specifications_changed=updated != item["specifications"]
        if specifications_changed:
            item["specifications"]=updated
        if specifications_changed or original_description != item.get("description") or original_text != item.get("original_text"):
            DB.update_item(item)

    mapping = load_mapping()
    for item in items:
        specs = item.get("specifications", [])
        original_specs = json.dumps(specs, ensure_ascii=False, sort_keys=True)
        customer_fields = item.get("customer_fields", {})
        cc = str(item.get("commodity_code", "") or "").strip()
        if not cc:
            for name, value in customer_fields.items():
                if re.sub(r"[^a-z0-9]", "", str(name).casefold()) == "commoditycode":
                    cc = str(value or "").strip()
                    break
        for spec in specs:
            if spec.get("field") in {"commodity_code", "Commodity Code"}:
                cc = str(spec.get("normalized_value", "") or "").strip()
                break
        # ← ADD THESE 4 LINES:
        if not cc:
            original = item.get("original_text", "") or ""
            cc_match = re.search(r'(HV[A-Z0-9]{10,})', original)
            if cc_match:
                cc = cc_match.group(1).strip()


        if not re.fullmatch(r"HV[A-Z0-9]{10,}", cc, re.IGNORECASE):
            cc = ""
        matched = mapping.get(cc) if cc else None
        score = 100 if matched else 0
        if matched is None:
            match_query = _build_match_query(
                specs,
                customer_fields=customer_fields,
                description=item.get("description", ""),
            )
            matched, score = find_match(match_query, mapping, threshold=30)

        if matched:
            _fill_specs_from_mapping(specs, matched)
            item["specifications"] = specs
            item["match_cc"] = matched["commodity_code"]
            item["match_score"] = score
            if json.dumps(specs, ensure_ascii=False, sort_keys=True) != original_specs:
                DB.update_item(item)

    return items

def get_page_text(extraction):
    return "\n\n".join(f"--- Page {p.page_number} ---\n{p.text}" for p in extraction.pages)

def discover_company_datasheet_dir():
    if COMPANY_DATASHEET_DIR.is_dir():
        return COMPANY_DATASHEET_DIR
    if COMPANY_DATASHEET_DIR.name.strip().casefold()=="data sheet":
        matches=[
            path for path in ROOT.iterdir()
            if path.is_dir() and path.name.strip().casefold()=="data sheet"
        ]
        if len(matches)==1:
            return matches[0]
        if len(matches)>1:
            raise ValueError("More than one local data sheet folder was found; set COMPANY_DATASHEET_DIR in .env.")
    return COMPANY_DATASHEET_DIR

def index_local_company_pdf(path:Path):
    indexer=getattr(LOCAL_REFERENCES,"index_local_pdf",None)
    if not callable(indexer):
        raise RuntimeError("The reference indexer is outdated in this Streamlit process. Restart the app and try again.")
    return indexer(path)

def render_dashboard():
    stats=DB.dashboard_stats(); cols=st.columns(5)
    for col,label,value in zip(cols,["RFQs processed","Valve line items","Specifications identified","Fields needing review","Average processing time"],[stats["rfqs"],stats["items"],stats["specifications"],stats["review"],f'{stats["avg_processing_seconds"]} s']): col.metric(label,value)
    st.subheader("Recent RFQs")
    if rfqs:
        st.dataframe(pd.DataFrame(rfqs)[["id","filename","created_at","page_count","processing_seconds"]],hide_index=True,width="stretch",alt="Recent RFQ files with creation times, page counts, and processing durations.")
    else: st.info("Start by uploading an RFQ PDF or loading the included sample RFQ.")
    st.warning("All extracted and reference-suggested specifications require engineer review. Missing values are intentionally left blank.")

def render_upload():
    st.subheader("Upload a customer RFQ")
    st.caption(f"PDF, XLSX, or CSV · maximum {MAX_UPLOAD_MB} MB. Uploaded files are processed in memory; file contents are not retained.")
    upload=st.file_uploader("Choose a customer requirements file",type=["pdf","xlsx","csv"])
    sample=st.checkbox("Use the included demonstration RFQ")
    if upload:
        st.write(f"**File:** {upload.name} · **Size:** {upload.size/1024:.1f} KB")
    if st.button("Extract requirements",type="primary",disabled=not (upload or sample)):
        try:
            if sample:
                sample_path=ROOT/"samples/sample_rfq.pdf"
                if not sample_path.exists(): st.error("Sample RFQ PDF is missing."); return
                content=sample_path.read_bytes(); filename=sample_path.name
            else:
                if upload.size>MAX_UPLOAD_MB*1024*1024: st.error(f"File exceeds the {MAX_UPLOAD_MB} MB limit."); return
                content=upload.getvalue(); filename=Path(upload.name).name
            started=time.perf_counter()
            if Path(filename).suffix.lower()==".pdf":
                result=extract_pdf(content,filename)
                if result.scanned_likely:
                    st.error(result.message); st.info("Use a PDF with selectable text; OCR is not implemented."); return
                line_items=parse_line_items(result.pages)
                page_count=result.page_count
                source_pages=[{"page_number":p.page_number,"text":p.text} for p in result.pages]
                source_text=get_page_text(result)
                message=result.message
            else:
                line_items,source_text=parse_requirement_spreadsheet(content,filename)
                page_count=0
                source_pages=[{"page_number":1,"text":source_text}]
                message="Customer requirement schedule imported. Verify all extracted line items and specifications."
            if not line_items:
                st.error("No line items were detected. Check the document has a readable item description or requirements table.")
                return
            for item in line_items:
                item["specifications"] = extract_item_specifications(item)
            line_items = [item for item in line_items if is_valid_valve_row(item)]
            if not line_items:
                st.error("No valid valve rows were found. Include a valve type and nominal size for each line item.")
                return
            elapsed=time.perf_counter()-started
            rid=DB.save_rfq(filename,page_count,elapsed,source_pages,line_items,False)
            st.session_state["rfq_id"]=rid
            st.success(f"Imported {len(line_items)} line item(s) in {elapsed:.2f} seconds.")
            st.info(message)
            st.text_area("Extracted document text",source_text,height=180)
        except (ValueError,OSError) as exc:
            logger.exception("RFQ processing failed"); st.error(f"Could not process RFQ: {exc}")
    if not upload and not sample:
        st.info("Select a PDF or tick the sample option to begin.")

def render_items():
    items=get_items()
    st.subheader("Extracted requirements")
    if not items: st.info("Select an RFQ or upload one first."); return
    st.caption("Edit line item, tag, customer description, and quantity. Changing a description reruns deterministic extraction.")
    original=pd.DataFrame([{ "_item_id":item["id"],**{k:item.get(k) for k in ["item_number","tag_number","description","quantity"]}} for item in items])
    edited=st.data_editor(original,width="stretch",hide_index=True,num_rows="dynamic",key=f'items-{st.session_state["rfq_id"]}',alt="Editable customer valve line items with item number, tag, description, and quantity.",column_config={"_item_id":None,"quantity":st.column_config.NumberColumn(min_value=1,step=1)})
    if st.button("Save line item edits"):
        retained=set()
        for _,row in edited.iterrows():
            raw_id=row.get("_item_id")
            if pd.notna(raw_id):
                item=next(it for it in items if it["id"]==int(raw_id)); retained.add(item["id"])
                old_desc=item.get("description", ""); new_desc=str(row.get("description", "") or "")
                item.update({"item_number":str(row.get("item_number",item["item_number"])),"tag_number":str(row.get("tag_number", "") or ""),"description":new_desc,"quantity":int(row.get("quantity",1) or 1)})
                if new_desc!=old_desc:
                    item["manually_edited"]=True
                    item["specifications"]=extract_item_specifications(item)
                DB.update_item(item)
            elif str(row.get("description", "") or "").strip():
                number=str(row.get("item_number",len(retained)+1) or len(retained)+1)
                description=str(row.get("description", "") or "")
                item={"item_number":number,"tag_number":str(row.get("tag_number", "") or ""),"description":description,"original_text":description,"quantity":int(row.get("quantity",1) or 1),"source_page":None,"manually_edited":True}
                item["specifications"]=extract_item_specifications(item)
                DB.add_item(st.session_state["rfq_id"],item)
        for item in items:
            if item["id"] not in retained: DB.delete_item(item["id"])
        st.success("Line items saved."); st.rerun()
    st.markdown("#### Original customer source")
    for item in items:
        with st.expander(f'Item {item["item_number"]} · page {item.get("source_page") or "unknown"}'):
            st.code(item.get("original_text", ""),language=None)
            st.caption(f'Quantity: {item.get("quantity",1)} · {len(item.get("specifications",[]))} extracted fields')

def render_references():
    st.subheader("Technical reference library")
    st.caption("Public and authorized local company PDFs are indexed on this machine. Matches are discovery aids only and never establish technical applicability.")
    datasheet_dir=discover_company_datasheet_dir()
    local_files=sorted(
        (path for path in datasheet_dir.iterdir() if path.is_file() and path.suffix.lower()==".pdf"),
        key=lambda path:path.name.casefold(),
    ) if datasheet_dir.is_dir() else []
    indexed=unchanged=0
    failures=[]
    if local_files:
        with st.spinner(f"Checking {len(local_files)} local company datasheet(s)…"):
            for path in local_files:
                try:
                    _,changed=index_local_company_pdf(path)
                    indexed+=int(changed)
                    unchanged+=int(not changed)
                except (OSError,ValueError,RuntimeError) as exc:
                    logger.exception("Unable to index local company datasheet %s",path.name)
                    failures.append(f"{path.name}: {exc}")
        st.caption(f"Company datasheets: {indexed} indexed/updated · {unchanged} unchanged · local-only index.")
    elif not datasheet_dir.is_dir():
        st.info(f"No local datasheet folder found at `{datasheet_dir}`. Set `COMPANY_DATASHEET_DIR` in `.env` if the PDFs are elsewhere.")
    if failures:
        st.error("Some company datasheets could not be indexed:\n\n"+"\n".join(f"- {failure}" for failure in failures))
    if local_files:
        if st.button("Build/update structured datasheet dataset",key="build-company-datasheet-dataset"):
            try:
                with st.spinner("Extracting structured specification fields and source pages…"):
                    dataset=save_company_datasheet_dataset(datasheet_dir,COMPANY_DATASHEET_DATASET)
                st.success(
                    f'Built dataset from {len(dataset["documents"])} PDFs: '
                    f'{dataset["record_count"]} page records and {dataset["field_count"]} extracted fields.'
                )
            except (OSError,ValueError,RuntimeError) as exc:
                logger.exception("Unable to build company datasheet dataset")
                st.error(f"Unable to build the structured datasheet dataset: {exc}")
        if COMPANY_DATASHEET_DATASET.is_file():
            try:
                stat=COMPANY_DATASHEET_DATASET.stat()
                dataset=cached_company_datasheet_dataset(
                    str(COMPANY_DATASHEET_DATASET),stat.st_mtime_ns,stat.st_size
                )
                st.caption(
                    f'Structured dataset: {len(dataset["documents"])} PDFs · '
                    f'{dataset["record_count"]} page records · '
                    f'{dataset["field_count"]} extracted field values.'
                )
            except (OSError,ValueError,json.JSONDecodeError) as exc:
                logger.exception("Unable to load company datasheet dataset")
                st.error(f"Unable to load the structured datasheet dataset: {exc}")
        else:
            st.info("Build the structured dataset to look up page-cited values from the local company datasheets.")
    refs=REFERENCES.list_references()+LOCAL_REFERENCES.list_references()
    if refs:
        st.dataframe(pd.DataFrame([{
            "Title":r.get("title"),
            "Source file":r.get("source_filename",""),
            "Valve family":r.get("valve_family"),
            "Document type":r.get("document_type"),
            "Pages":r.get("page_count"),
            "Index status":(
                "OCR needed" if r.get("scanned_likely") else
                "Text indexed; table parser warning" if "Table extraction warning" in r.get("extraction_message","") else
                "Text indexed" if r.get("has_selectable_text",True) else
                "No selectable text"
            ),
            "Source URL":r.get("source_url",""),
        } for r in refs]),hide_index=True,width="stretch",alt="Technical references with source file, valve family, page count, and indexing status.")
    else: st.info("No local references. Add an independent public catalogue or technical document.")
    with st.expander("Add a public reference PDF"):
        st.caption("Authorized company datasheets are indexed from COMPANY_DATASHEET_DIR automatically; use this form for other references.")
        ref_file=st.file_uploader("Reference document",type=["pdf"],key="reference-pdf")
        c1,c2=st.columns(2)
        title=c1.text_input("Document title"); manufacturer=c2.text_input("Manufacturer / publisher")
        c3,c4=st.columns(2); family=c3.text_input("Valve family",value="Ball Valve"); doc_type=c4.text_input("Document type",value="Datasheet / catalogue")
        source_url=st.text_input("Public source URL (required for traceability)"); revision=st.text_input("Revision (optional)")
        if st.button("Extract and add reference",disabled=not (ref_file and title)):
            try:
                record=REFERENCES.add_pdf(ref_file.getvalue(),{"title":title,"manufacturer":manufacturer,"valve_family":family,"document_type":doc_type,"source_url":source_url,"revision":revision,"download_date":time.strftime("%Y-%m-%d"),"filename":Path(ref_file.name).name})
                st.success(f'Added {record["title"]} ({record["page_count"]} pages).'); st.rerun()
            except (ValueError,OSError) as exc: logger.exception("Reference import failed"); st.error(f"Unable to add reference: {exc}")
    with st.expander("Add structured reference metadata"):
        title=st.text_input("Metadata title",key="json-ref-title"); source=st.text_input("Source URL (required)",key="json-ref-url")
        text=st.text_area("Extracted text or searchable excerpt",key="json-ref-text")
        if st.button("Save metadata reference"):
            try:
                REFERENCES.add_metadata({"title":title,"source_url":source,"extracted_text":text,"document_type":"Structured JSON metadata","download_date":time.strftime("%Y-%m-%d"),"disclaimer":"Search match only; applicability is not established."})
                st.success("Reference metadata saved."); st.rerun()
            except ValueError as exc: st.error(str(exc))
    if st.button("Search references for active RFQ"):
        items=get_items(); query=" ".join(i.get("description","") for i in items)
        matches=search_references(query,refs)
        st.session_state["reference_matches"]=matches
    for match in st.session_state.get("reference_matches",[]):
        with st.expander(f'{match["label"]}: {match["title"]} · page {match["page_number"] or "not available"}'):
            st.write(match["applicability_warning"]); st.write("Matched terms:",", ".join(match["matched_terms"])); st.write(match["excerpt"])
            if match.get("source_document"):
                st.caption(f'Local source file: {match["source_document"]}')
            if match["source_url"]: st.markdown(f'[Open source document]({match["source_url"]})')
    if refs and not st.session_state.get("reference_matches"): st.caption("No reference search performed or no text matches found. No specification is inferred from metadata alone.")

def render_review():
    items=get_items(); st.subheader("Engineer specification review")
    if not items: st.info("Select or upload an RFQ first."); return
    item_labels=[f'{it["item_number"]} · {it.get("tag_number") or "untagged"} · {it["description"][:60]}' for it in items]
    index=st.selectbox("Valve line item",range(len(items)),format_func=lambda n:item_labels[n]); item=items[index]
    st.markdown("**Customer source**"); st.code(item.get("original_text",item.get("description","")),language=None)
    if item.get("match_cc"):
        st.success(f"🔗 Matched: {item['match_cc']} (score: {item.get('match_score', 0)})")   
    specs=validate_specifications(item.get("specifications",[]))
    existing={s.get("field") for s in specs}
    add_field=st.selectbox("Add a field for manual capture",["(none)"]+[f for f in SPEC_FIELDS if f not in existing])
    if st.button("Add blank review field",disabled=add_field=="(none)"):
        specs.append({"field":add_field,"original_text":"","normalized_value":"","method":"manual","confidence":"none","status":"Missing","source":f'item {item["item_number"]}',"reference_suggestion":"","reference_source":"","reference_page":None,"reviewed":False,"accepted":False})
        item["specifications"]=specs; DB.update_item(item); st.rerun()
    if not specs: st.info("No supported fields found. Add fields above to record missing requirements."); return
    df=pd.DataFrame([{ "Field":s["field"],"Customer requirement":s.get("original_text",""),"Extracted / approved value":s.get("normalized_value",""),"Reference suggestion":s.get("reference_suggestion",""),"Status":s.get("status","Needs Review"),"Source":s.get("source",""),"Reference source":s.get("reference_source",""),"Reference page":s.get("reference_page"),"Reviewed":bool(s.get("reviewed",False)),"Accept customer value":bool(s.get("accepted",False) and not s.get("reference_suggestion")),"Accept reference suggestion":bool(s.get("accepted",False) and bool(s.get("reference_suggestion"))),"Reject reference suggestion":bool(s.get("rejected",False))} for s in specs])
    edited=st.data_editor(df,width="stretch",hide_index=True,key=f'review-{item["id"]}',alt="Valve specification values, customer evidence, datasheet citations, and engineer review decisions.",disabled=["Field","Customer requirement","Reference suggestion","Source","Reference source","Reference page"],column_config={"Status":st.column_config.SelectboxColumn(options=["Customer Provided","Reference Found","Needs Review","Missing","Conflicting"]),"Reviewed":st.column_config.CheckboxColumn(),"Accept customer value":st.column_config.CheckboxColumn(),"Accept reference suggestion":st.column_config.CheckboxColumn(),"Reject reference suggestion":st.column_config.CheckboxColumn()})
    if st.button("Save review",type="primary"):
        rows=edited.to_dict("records")
        for spec,row in zip(specs,rows):
            spec["normalized_value"]=str(row.get("Extracted / approved value","") or "")
            spec["reviewed"]=bool(row.get("Reviewed",False))
            if bool(row.get("Reject reference suggestion",False)):
                spec["rejected"]=True; spec["accepted"]=False; spec["status"]="Needs Review"
            elif bool(row.get("Accept reference suggestion",False)) and spec.get("reference_suggestion"):
                spec["normalized_value"]=spec["reference_suggestion"]; spec["reviewed"]=True
                spec["accepted"]=True; spec["rejected"]=False; spec["status"]="Reference Found"
            elif bool(row.get("Accept customer value",False)):
                spec["accepted"]=True; spec["reviewed"]=True; spec["rejected"]=False; spec["status"]="Customer Provided"
            else:
                spec["accepted"]=False
                if not spec["normalized_value"]: spec["status"]="Missing"
                elif spec.get("status")!="Conflicting": spec["status"]="Needs Review"
        item["specifications"]=specs; DB.update_item(item); st.success("Review decisions saved."); st.rerun()
    st.markdown("#### Reference lookup for this item")
    if st.button("Find possible references",key=f'find-ref-{item["id"]}'):
        datasheet_dir=discover_company_datasheet_dir()
        if datasheet_dir.is_dir():
            for path in datasheet_dir.iterdir():
                if path.is_file() and path.suffix.lower()==".pdf":
                    try:
                        index_local_company_pdf(path)
                    except (OSError,ValueError,RuntimeError) as exc:
                        logger.exception("Unable to index local company datasheet %s",path.name)
                        st.error(f"Unable to index {path.name}: {exc}")
        references=REFERENCES.list_references()+LOCAL_REFERENCES.list_references()
        st.session_state["item_reference_matches"]=search_references(item["description"],references)
    matches=st.session_state.get("item_reference_matches",[])
    if matches:
        st.caption("Possible matches never replace customer requirements automatically.")
        options=[f'{m["title"]} (page {m["page_number"] or "n/a"}) — {", ".join(m["matched_terms"])}' for m in matches]
        ref_index=st.selectbox("Reference result",range(len(matches)),format_func=lambda n:options[n],key=f'ref-select-{item["id"]}')
        target=st.selectbox("Field to attach suggestion to",[s["field"] for s in specs],key=f'ref-field-{item["id"]}')
        suggested=st.text_input("Suggestion value (engineer must review)",key=f'ref-value-{item["id"]}')
        if st.button("Attach suggestion",key=f'attach-{item["id"]}'):
            match=matches[ref_index]; spec=next(s for s in specs if s["field"]==target)
            citation=match.get("source_document") or match["title"]
            if match.get("source_url"):
                citation+=f' — {match["source_url"]}'
            spec.update({"reference_suggestion":suggested,"reference_source":citation,"reference_page":match["page_number"],"status":"Needs Review","reviewed":False,"accepted":False})
            item["specifications"]=specs; DB.update_item(item); st.success("Suggestion attached for review; it has not been approved."); st.rerun()
    if COMPANY_DATASHEET_DATASET.is_file():
        st.markdown("#### Structured company datasheet lookup")
        st.caption("Use these extracted values as review suggestions only. Confirm the valve family, size, class, commodity code, and source page before accepting.")
        try:
            dataset_stat=COMPANY_DATASHEET_DATASET.stat()
            dataset=cached_company_datasheet_dataset(
                str(COMPANY_DATASHEET_DATASET),dataset_stat.st_mtime_ns,dataset_stat.st_size
            )
        except (OSError,ValueError,json.JSONDecodeError) as exc:
            logger.exception("Unable to load company datasheet dataset for review")
            st.error(f"Unable to load company datasheet values: {exc}")
            dataset={"documents":[]}
        target_fields=list(SPEC_FIELD_TO_QUOTE_COLUMN)
        target_field=st.selectbox(
            "Quotation field to look up",
            target_fields,
            format_func=lambda value:SPEC_FIELD_TO_QUOTE_COLUMN[value],
            key=f'datasheet-field-{item["id"]}',
        )
        candidates=search_company_datasheet_candidates(item,dataset,target_field)
        if candidates:
            def candidate_label(candidate):
                citation=f'{candidate["source_filename"]} · PDF page {candidate["pdf_page"]}'
                if candidate.get("commodity_code"):
                    citation+=f' · commodity {candidate["commodity_code"]}'
                return f'{candidate["value"]} — {candidate["label"]} · {citation}'

            candidate_index=st.selectbox(
                "Extracted datasheet value and citation",
                range(len(candidates)),
                format_func=lambda index:candidate_label(candidates[index]),
                key=f'datasheet-candidate-{item["id"]}-{target_field}',
            )
            candidate=candidates[candidate_index]
            citation=f'{candidate["source_filename"]} · PDF page {candidate["pdf_page"]}'
            if candidate.get("document_number"):
                citation+=f' · {candidate["document_number"]}'
            if candidate.get("revision"):
                citation+=f' Rev {candidate["revision"]}'
            scope=[]
            if candidate.get("size_scope"): scope.append(f'Size scope: {candidate["size_scope"]}')
            if candidate.get("pressure_scope"): scope.append(f'Class scope: {candidate["pressure_scope"]}')
            st.caption("Source: "+citation+(" · "+" · ".join(scope) if scope else ""))
            existing_spec=next((spec for spec in specs if spec.get("field")==target_field),None)
            source_value_present=bool(existing_spec and (
                existing_spec.get("original_text") or existing_spec.get("accepted")
            ))
            if source_value_present:
                st.warning("A customer-provided or already accepted value exists for this field. Keep it as the source of truth; do not replace it with a datasheet suggestion.")
            if st.button(
                "Attach value for engineer review",
                key=f'attach-datasheet-{item["id"]}-{target_field}',
                disabled=source_value_present,
            ):
                if existing_spec is None:
                    existing_spec={
                        "field":target_field,"original_text":"","normalized_value":"",
                        "method":"company_datasheet_dataset","confidence":"reference",
                        "status":"Needs Review","source":"Company datasheet",
                        "reference_suggestion":"","reference_source":"","reference_page":None,
                        "reviewed":False,"accepted":False,"rejected":False,
                    }
                    specs.append(existing_spec)
                existing_spec.update({
                    "reference_suggestion":candidate["value"],
                    "reference_source":citation,
                    "reference_page":candidate["pdf_page"],
                    "reference_label":candidate["label"],
                    "reference_commodity_code":candidate.get("commodity_code",""),
                    "reference_size_scope":candidate.get("size_scope",""),
                    "reference_class_scope":candidate.get("pressure_scope",""),
                    "method":"company_datasheet_dataset",
                    "status":"Needs Review","reviewed":False,"accepted":False,"rejected":False,
                })
                item["specifications"]=specs
                DB.update_item(item)
                st.success("Datasheet value attached. Review and accept it before it can appear in the quotation.")
                st.rerun()
        else:
            st.caption("No field values were found for this valve family in the structured dataset.")


def render_export():
    st.subheader("Quotation workbook")
    items = get_items()
    if not items:
        st.info("Select or upload an RFQ first.")
        return
    rows = prepare_draft_quotation_items(items)
    preview = pd.DataFrame(build_quotation_rows(rows), columns=QUOTATION_FIELDS)
    st.dataframe(preview, hide_index=True, width="stretch",
                 alt="Draft quotation values extracted from the active client requirement schedule.")
    st.warning("This is a draft. Extracted customer requirements are included for quotation preparation but still need engineer review. Reference-derived values are included only after an engineer checks and accepts them in Review Specifications. Unapproved suggestions, missing values, and prices remain blank.")
    st.caption("Use the Technical Reference Library and Review Specifications to check matching company datasheets, attach suggestions, and approve applicable values.")

    download_col1, download_col2 = st.columns(2)
    with download_col1:
        st.download_button(
            "Download generic quotation format",
            data=export_quotation(rows),
            file_name=f'generic_draft_quotation_rfq_{st.session_state["rfq_id"]}.xlsx',
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
        )
    with download_col2:
        st.download_button(
            "Download friend/company format",
            data=export_friend_quotation(rows),
            file_name=f'company_style_draft_quotation_rfq_{st.session_state["rfq_id"]}.xlsx',
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

def render_settings():
    st.subheader("Settings and dictionaries")
    st.write(f"**Database:** `{DB.path}` · **Reference directory:** `{REFERENCES.directory}` · **Upload limit:** {MAX_UPLOAD_MB} MB")
    st.markdown("Dictionaries are editable JSON files in `data/dictionaries/`. Exact aliases are normalized conservatively; fuzzy matches are suggestions only.")
    directory=ROOT/"data/dictionaries"
    for path in sorted(directory.glob("*.json")):
        with st.expander(path.name):
            try: st.json(json.loads(path.read_text(encoding="utf-8")))
            except (OSError,json.JSONDecodeError) as exc: st.error(f"Unable to read dictionary: {exc}")
    st.info("Uploaded source files are not retained. Extracted text, line items, and review state are stored in local SQLite. The sample PDF is illustrative customer-provided demonstration data.")

routes={"Dashboard":render_dashboard,"Upload RFQ":render_upload,"Extracted Requirements":render_items,"Technical Reference Library":render_references,"Review Specifications":render_review,"Export Quotation":render_export,"Settings":render_settings}
routes[page]()
