"""Layout-tolerant RFQ line-item extraction preserving original descriptions."""
import re
from typing import Any
from src.text_normalizer import normalize_text
ITEM_RE = re.compile(r"^\s*(?P<item>\d{1,4})[.)\s]+(?P<body>.+)$")
QTY_RE = re.compile(r"\b(?:QTY|QUANTITY)\s*[:=]?\s*(?P<qty>\d+)\b", re.I)
TAG_RE = re.compile(r"\bTAG\s*(?:NO\.?|NUMBER)?\s*[:=]?\s*([A-Z0-9./_-]+)", re.I)
DETAIL_START_RE = re.compile(r"^\s*(?:Ball|Butterfly|Gate|Globe|Check|Monoflange)\s+Valve\b", re.I)
SHORT_DESCRIPTION_RE = re.compile(r"^\s*(?:BFV|BV|GV|GLV|GOV|CV|MFV)\s+.*\d\s*[\"″].*(?:#|CL)", re.I)

def _cell_text(value: Any) -> str:
    return normalize_text("" if value is None else str(value))

def _header_kind(value: Any) -> str | None:
    key = re.sub(r"[^a-z0-9]+", "", _cell_text(value).lower())
    if key in {"slno", "sno", "srno", "itemno", "lineno", "linenumber"}: return "item_number"
    if "tag" in key: return "tag_number"
    if key in {"qty", "quantity", "orderqty", "totalqty"}: return "quantity"
    if key in {"pid", "pandid", "pipingandinstrumentationdiagram"}: return "pid"
    if "commentcode" in key: return "comment_code"
    if "detailedpage" in key: return "detailed_page"
    if "documentno" in key or "documentnumber" in key or key == "docno": return "document_number"
    if key in {"moc", "materialofconstruction"}: return "moc"
    if key == "service": return "service"
    if "corrosionallowance" in key: return "corrosion_allowance"
    if key in {"size", "nps", "nominalsize"}: return "size"
    if key in {"valvetype","typeofvalve","itemname","productname"}: return "valve_type"
    if "detaileddescription" in key or "longdescription" in key or key in {"details","technicaldetails"}: return "detailed"
    if "shortdescription" in key: return "short"
    if key in {"item", "product"}: return "item"
    if "description" in key: return "detailed"
    return None

def _parse_tables(pages: list[dict[str, Any]] | list[Any]) -> list[dict[str, Any]]:
    items = []
    for page_obj in pages:
        page_num = page_obj.get("page_number", 1) if isinstance(page_obj, dict) else page_obj.page_number
        tables = page_obj.get("tables", []) if isinstance(page_obj, dict) else getattr(page_obj, "tables", [])
        for table in tables:
            if not table: continue
            header_index = None
            headers: dict[str, int] = {}
            for row_index, row in enumerate(table[:5]):
                current = {}
                for column_index, value in enumerate(row):
                    kind = _header_kind(value)
                    if kind and kind not in current: current[kind] = column_index
                if len(current) >= 2 and any(key in current for key in ("item", "valve_type", "short", "detailed")):
                    header_index, headers = row_index, current
                    break
            if header_index is None: continue
            for row in table[header_index + 1:]:
                values = [_cell_text(value) for value in row]
                if not any(values): continue
                get = lambda key: values[headers[key]] if key in headers and headers[key] < len(values) else ""
                description_parts = [
                    get(key) for key in ("item", "valve_type", "short", "detailed")
                    if get(key) and not (key == "item" and re.fullmatch(r"\d+", get(key)))
                ]
                description = " | ".join(dict.fromkeys(description_parts))
                if not description or re.fullmatch(r"\d+(?:\.\d+)?", description): continue
                item_number = get("item_number") or (get("item") if re.fullmatch(r"\d+", get("item")) else str(len(items) + 1))
                quantity_text = get("quantity")
                quantity_match = re.search(r"\d+", quantity_text)
                quantity = int(quantity_match.group()) if quantity_match else 1
                tag_number = get("tag_number")
                source_parts = [value for value in values if value]
                source_fields={
                    _cell_text(table[header_index][column_index]):values[column_index]
                    for key,column_index in headers.items()
                    if key not in {"item_number","item","short","detailed","quantity","tag_number"}
                    and column_index<len(values)
                    and column_index<len(table[header_index])
                    and _cell_text(table[header_index][column_index])
                    and (values[column_index] or key=="valve_type")
                }
                if "item" in headers and not re.fullmatch(r"\d+",get("item")):
                    source_fields.setdefault("Valve Type",get("item"))
                items.append({
                    "item_number": item_number,
                    "tag_number": tag_number,
                    "description": description,
                    "original_text": " | ".join(source_parts),
                    "quantity": quantity,
                    "source_page": page_num,
                    "customer_fields":source_fields,
                    "manually_edited": False,
                })
    return items

def _enrich_pdf_details_text(text: str, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    lines=text.splitlines()
    for total_index,line in enumerate(lines):
        if line.strip().lower()!="total":
            continue
        start=total_index+1
        if start<len(lines) and re.fullmatch(r"\s*\d[\d,]*\s*",lines[start]):
            start+=1
        details=[]; short_overrides={}; pending=[]; current=[]
        for source_line in lines[start:]:
            if len(details)>=len(items)-1 and re.fullmatch(r"\s*[A-Z]\s*",source_line):
                break
            if DETAIL_START_RE.match(source_line):
                if current:
                    details.append(" ".join(current))
                    current=[]
                if pending:
                    short_overrides[len(details)]= " ".join(pending)
                    pending=[]
                if len(details)>=len(items):
                    break
                current=[normalize_text(source_line)]
            elif SHORT_DESCRIPTION_RE.match(source_line):
                if current:
                    details.append(" ".join(current))
                    current=[]
                pending.append(normalize_text(source_line))
            elif current and normalize_text(source_line):
                current.append(normalize_text(source_line))
        if current:
            details.append(" ".join(current))
        if len(details)<len(items):
            continue
        for index,item in enumerate(items):
            if item.get("manually_edited"):
                continue
            parts=[part.strip() for part in item.get("description","").split("|") if part.strip()]
            valve_name=parts[0] if parts else ""
            short_description=short_overrides.get(index) or (parts[1] if len(parts)>1 else "")
            detail=details[index]
            item["description"]=" | ".join(part for part in (valve_name,short_description,detail) if part)
            item["original_text"]=" | ".join(part for part in (
                item.get("item_number",""),valve_name,short_description,detail,str(item.get("quantity",""))
            ) if part)
        return items
    return items

def enrich_items_from_pdf_text(text: str, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach selectable-text detail blocks to table-parsed line items."""
    return _enrich_pdf_details_text(text,items)

def _enrich_with_pdf_details(pages: list[dict[str, Any]] | list[Any], items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    text="\n".join(
        page_obj.get("text","") if isinstance(page_obj,dict) else page_obj.text
        for page_obj in pages
    )
    return enrich_items_from_pdf_text(text,items)

def parse_line_items(pages: list[dict[str, Any]] | list[Any]) -> list[dict[str, Any]]:
    table_items = _parse_tables(pages)
    if table_items:
        return _enrich_with_pdf_details(pages,table_items)
    rows = []
    for page_obj in pages:
        page_num = page_obj.get("page_number", 1) if isinstance(page_obj, dict) else page_obj.page_number
        text = page_obj.get("text", "") if isinstance(page_obj, dict) else page_obj.text
        for raw in text.splitlines():
            line = normalize_text(raw)
            if not line or re.match(r"^(item|description|valve description)\b", line, re.I): continue
            match = ITEM_RE.match(line)
            if match:
                body = match.group("body").strip(); qty = QTY_RE.search(body); tag = TAG_RE.search(body)
                description = TAG_RE.sub("", QTY_RE.sub("", body)).strip(" ,|;")
                rows.append({"item_number":match.group("item"), "tag_number":tag.group(1) if tag else "",
                    "description":description, "original_text":line, "quantity":int(qty.group("qty")) if qty else 1,
                    "source_page":page_num, "manually_edited":False})
            elif rows and re.search(r"\b(?:BALL|GATE|GLOBE|CHECK)\s+VALVE\b|\b(?:SEAT|TRIM|PACKING|MATERIAL|OPERATOR|ACTUATOR|CLASS|BORE|END CONNECTION)\s*[:=]?", line, re.I):
                quantity = QTY_RE.search(line)
                if quantity:
                    rows[-1]["quantity"] = int(quantity.group("qty"))
                continuation = QTY_RE.sub("", line).strip(" ,|;")
                rows[-1]["description"] = (rows[-1]["description"] + " " + continuation).strip()
                rows[-1]["original_text"] += " " + line
    if not rows:
        for page_obj in pages:
            page_num = page_obj.get("page_number", 1) if isinstance(page_obj, dict) else page_obj.page_number
            text = page_obj.get("text", "") if isinstance(page_obj, dict) else page_obj.text
            for line in text.splitlines():
                line = normalize_text(line)
                if re.search(r"\b(?:BALL\s+VALVE|BV)\b", line, re.I) and not re.match(r"^(item|description)\b", line, re.I):
                    rows.append({"item_number":str(len(rows)+1), "tag_number":"", "description":line,
                        "original_text":line, "quantity":1, "source_page":page_num, "manually_edited":False})
    return rows
