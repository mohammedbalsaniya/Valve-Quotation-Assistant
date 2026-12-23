"""Generic technical quotation workbook export."""
from io import BytesIO
import re
from typing import Any
import pandas as pd
from openpyxl.styles import Font,PatternFill,Alignment
from openpyxl.utils import get_column_letter
from src.validation_engine import validate_specifications
QUOTATION_FIELDS=[
    "Item Number","Tag Number","P&ID","Comment Code","Detailed Page","Document Number",
    "Customer Description","Valve Type","Bore Type","Size","Class","Design Type",
    "Seat Type","Ball","Design Std","End Connection","Body","Ball/Disc","Seat Retainer","Stem","Trim",
    "Soft Seat","Seals","Packing","Spring","Bolting","NACE","NDE","Operation","MOC",
    "Service","Corrosion Allowance","Quantity","Others","Unit Price","Total",
]
FRIEND_QUOTATION_FIELDS=[
    "Sr no","Tag Nos","Valve Type","Bore Type","Size","Class","Design Type","Seat Type",
    "Ends","Design Std","Body","Ball / Disc","Seat Retainer","Stem","Trims","Soft Seat",
    "Seals","Packing","Spring","Bolting","NACE","NDE","Operation","Qty","Offers","Total",
]
COMPANY_NAME="BHOLA ENGINEERS PRIVATE LIMITED"
COMPANY_ADDRESS=(
    "Survey No 1025, MYB Estate, Dharewada To Sedran Village Road, "
    "Village Sedrana, Taluka Siddhpur, District Patan - 384151, Gujarat, India."
)
COMMERCIAL_TERMS=[
    (1,"Prices","EXW."),
    (2,"Payment Terms","As agreed in terms & conditions."),
    (3,"Delivery Period","Within Sixteen (16) Weeks After Receipt Approved GA Drawing and QC Documents."),
    (4,"Mode of Despatch","By Sea."),
    (5,"Place of Delivery","BEPL Facility."),
    (6,"MTC","As Per EN 10204 Type 3.1 for valves upto 300# & 3.2 for Valves 600# & above."),
    (8,"Corrosion Allowance","0 MM."),
    (9,"PMI","As Per ADNOC Standard."),
    (10,"Fugitive Emission","ISO 15848 Part 1 & 2."),
    (11,"MESC Requirements","SPE 77/300 (TAT Compliance)."),
    (12,"Origin Of Material","Indian Origin."),
    (13,"PMI","AGES-GL-13-002"),
    (14,"Warranty","Eighteen (18) Months From The Date of Commission Or Twenty Four (24) Months From The Date of Supply."),
    (15,"Painting","As Per 1000482.1-ADD-SP-07-004 ADDENDUM Specs."),
    (16,"Packing","Wooden Packing Included."),
    (17,"Validity","30 Days from the date of quotation."),
    (18,"Manufacturer","Engineers Private Limited, India."),
]
FRIEND_SOURCE_FIELD_COLUMNS={
    "VALVETYPE":"Valve Type",
    "TYPEOFVALVE":"Valve Type",
    "ITEMNAME":"Valve Type",
    "PRODUCTNAME":"Valve Type",
    "ITEM":"Valve Type",
    "OFFERS":"Offers",
}
SOURCE_FIELD_COLUMNS={
    "PID":"P&ID",
    "P&ID":"P&ID",
    "COMMENT CODE":"Comment Code",
    "DETAILED PAGE":"Detailed Page",
    "DOCUMENT NUMBER":"Document Number",
    "DOCUMENT NO":"Document Number",
    "MOC":"MOC",
    "MATERIAL OF CONSTRUCTION":"MOC",
    "SERVICE":"Service",
    "CORROSION ALLOWANCE":"Corrosion Allowance",
}
FIELD_MAP={
    "valve_type":"Valve Type","bore_type":"Bore Type","size":"Size",
    "pressure_class":"Class","construction":"Design Type","seat_material":"Seat Type",
    "ball_material":"Ball","design_standard":"Design Std","end_connection":"End Connection","body_material":"Body",
    "ball_disc_material":"Ball/Disc","seat_retainer":"Seat Retainer","stem_material":"Stem",
    "trim_material":"Trim","soft_seat":"Soft Seat","seals":"Seals","packing":"Packing",
    "spring":"Spring","bolting":"Bolting","nace":"NACE","nde":"NDE",
    "operation":"Operation","others":"Others",
}

def _format_size(value:Any)->str:
    if value is None:
        return ""
    formatted=str(value).strip()
    if not formatted:
        return ""
    if re.search(r"#|\b(?:RTJ|RF|FF|FLGD|FLANGED|CLASS|CL)\b",formatted,re.IGNORECASE):
        size_match=re.match(r"((?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?))\s*(?:inch(?:es)?|in\.?|[\"″])?",formatted,flags=re.IGNORECASE)
        if size_match:
            return f'{size_match.group(1).strip()}"'
    formatted=re.sub(r"\s*(?:inch(?:es)?|in\.?)\s*$","",formatted,flags=re.IGNORECASE).strip()
    if formatted and not formatted.endswith(('"', "″")):
        formatted += '"'
    return formatted

def _format_class(value:Any)->str:
    if value is None:
        return ""
    formatted=str(value).strip()
    if not formatted:
        return ""
    match=re.search(r"(?:ANSI\s*)?(?:CLASS|CL\.?)\s*#?\s*(\d{2,4})|(?<!\d)(\d{2,4})\s*#?",formatted,re.IGNORECASE)
    if match:
        return f'{match.group(1) or match.group(2)}#'
    return formatted if formatted.endswith("#") else f"{formatted}#"

def _format_ends(value:Any)->str:
    if value is None:
        return ""
    formatted=str(value).strip().upper()
    if not formatted:
        return ""
    for end in ("RTJ","RF","FF"):
        if re.search(rf"\b{end}\b",formatted):
            return end
    return formatted

def _format_operation(value:Any)->str:
    if value is None:
        return ""
    formatted=str(value).strip()
    if not formatted:
        return ""
    formatted=re.sub(r"\s+operator\b","",formatted,flags=re.IGNORECASE).strip()
    compact=re.sub(r"[^a-z]","",formatted.casefold())
    if "wormgear" in compact or compact=="gear":
        return "Gear"
    if "handwheel" in compact:
        return "Handwheel"
    if compact=="lever":
        return "Lever"
    if "selfoperated" in compact:
        return "Self Operated"
    return formatted

def _format_bore(value:Any)->str:
    if value is None:
        return ""
    formatted=re.sub(r"\s+(?:bore|port)$","",str(value).strip(),flags=re.IGNORECASE).strip()
    canonical={"full":"Full","reduced":"Reduced","standard":"Standard"}
    return canonical.get(formatted.casefold(),formatted)

def _include_valve_design(valve_type:Any,design_type:Any)->str:
    base=str(valve_type or "").strip()
    design=str(design_type or "").strip()
    if not base or not design or design.casefold() in base.casefold():
        return base
    return f"{base}, {design}"

def prepare_draft_quotation_items(items:list[dict[str,Any]])->list[dict[str,Any]]:
    """Include customer-derived values in a draft without approving reference suggestions."""
    prepared=[]
    for item in items:
        specs=validate_specifications(item.get("specifications",[]))
        draft_specs=[
            spec for spec in specs
            if spec.get("normalized_value")
            and spec.get("status") not in {"Conflicting","Missing"}
            and (spec.get("original_text") or (spec.get("reviewed") and spec.get("accepted")))
        ]
        prepared.append({**item,"specifications":draft_specs})
    return prepared

def _customer_description(item:dict[str,Any])->str:
    description=str(item.get("description","") or "")
    parts=[part.strip() for part in description.split("|") if part.strip()]
    return " | ".join(parts[:2]) if len(parts)>2 else description

def build_quotation_rows(items:list[dict[str,Any]])->list[dict[str,Any]]:
    rows=[]
    for item in items:
        row={key:"" for key in QUOTATION_FIELDS}
        row.update({"Item Number":item.get("item_number",""),"Tag Number":item.get("tag_number",""),"Customer Description":_customer_description(item),"Quantity":item.get("quantity","")})
        for name,value in item.get("customer_fields",{}).items():
            column=SOURCE_FIELD_COLUMNS.get(str(name).strip().upper())
            if column:
                row[column]=value
        for spec in item.get("specifications",[]):
            col=FIELD_MAP.get(spec.get("field"))
            if col and spec.get("normalized_value") and spec.get("status") not in {"Conflicting","Missing"}: row[col]=spec["normalized_value"]
        row["Size"]=_format_size(row.get("Size",""))
        row["Class"]=_format_class(row.get("Class",""))
        row["End Connection"]=_format_ends(row.get("End Connection",""))
        row["Operation"]=_format_operation(row.get("Operation",""))
        row["Bore Type"]=_format_bore(row.get("Bore Type",""))
        rows.append(row)
    return rows

def build_friend_quotation_rows(items:list[dict[str,Any]])->list[dict[str,Any]]:
    """Build the friend's fixed quotation schema, preserving imported valve type verbatim."""
    technical_rows=build_quotation_rows(items)
    rows=[]
    for index,(item,technical) in enumerate(zip(items,technical_rows),start=1):
        source_fields=item.get("customer_fields",{})
        source_by_compact={"".join(char for char in str(key).upper() if char.isalnum()):value for key,value in source_fields.items()}
        source_type_key=next(
            (key for key in ("VALVETYPE","TYPEOFVALVE","ITEMNAME","PRODUCTNAME","ITEM") if key in source_by_compact),
            None,
        )
        source_type=source_by_compact.get(source_type_key,"") if source_type_key else ""
        valve_type=source_type if source_type_key else technical["Valve Type"]
        if valve_type:
            valve_type=_include_valve_design(valve_type,technical["Design Type"])
        row={
            "Sr no":item.get("item_number") or index,
            "Tag Nos":item.get("tag_number",""),
            "Valve Type":valve_type,
            "Bore Type":technical["Bore Type"],
            "Size":technical["Size"] or source_by_compact.get("SIZE",""),
            "Class":technical["Class"],
            "Design Type":technical["Design Type"],
            "Seat Type":technical["Seat Type"],
            "Ends":technical["End Connection"],
            "Design Std":technical["Design Std"],
            "Body":technical["Body"] or technical["MOC"],
            "Ball / Disc":technical["Ball/Disc"],
            "Seat Retainer":technical["Seat Retainer"],
            "Stem":technical["Stem"],
            "Trims":technical["Trim"],
            "Soft Seat":technical["Soft Seat"],
            "Seals":technical["Seals"],
            "Packing":technical["Packing"],
            "Spring":technical["Spring"],
            "Bolting":technical["Bolting"],
            "NACE":technical["NACE"],
            "NDE":technical["NDE"],
            "Operation":technical["Operation"],
            "Qty":item.get("quantity",""),
            "Offers":"",
            "Total":"",
        }
        for key,value in source_fields.items():
            normalized="".join(char for char in str(key).upper() if char.isalnum() or char=="&")
            column=FRIEND_SOURCE_FIELD_COLUMNS.get(normalized)
            if column=="Valve Type" and source_type_key:
                continue
            if column:
                row[column]=value
        row["Size"]=_format_size(row.get("Size",""))
        row["Class"]=_format_class(row.get("Class",""))
        row["Ends"]=_format_ends(row.get("Ends",""))
        row["Operation"]=_format_operation(row.get("Operation",""))
        row["Bore Type"]=_format_bore(row.get("Bore Type",""))
        row["Offers"]=""
        row["Total"]=""
        rows.append(row)
    return rows

def export_quotation(items:list[dict[str,Any]])->bytes:
    output=BytesIO(); data=build_quotation_rows(items)
    with pd.ExcelWriter(output,engine="openpyxl") as writer:
        pd.DataFrame(data,columns=QUOTATION_FIELDS).to_excel(writer,index=False,sheet_name="Quotation")
        source_columns=sorted({
            str(name) for item in items for name in item.get("customer_fields",{})
            if str(name).strip().upper() not in SOURCE_FIELD_COLUMNS
        })
        source_rows=[{
            "Item Number":item.get("item_number",""),
            "Tag Number":item.get("tag_number",""),
            "Quantity":item.get("quantity",""),
            "Parsed description":item.get("description",""),
            "Original customer row":item.get("original_text",""),
            "Source page":item.get("source_page",""),
            "Source sheet":item.get("source_sheet",""),
            **{name:item.get("customer_fields",{}).get(name,"") for name in source_columns},
        } for item in items]
        source_headers=["Item Number","Tag Number","Quantity","Parsed description","Original customer row","Source page","Source sheet",*source_columns]
        pd.DataFrame(source_rows,columns=source_headers).to_excel(writer,index=False,sheet_name="Customer Source")
        review=[]
        for item,row in zip(items,data):
            for spec in item.get("specifications",[]):
                field=FIELD_MAP.get(spec.get("field"))
                if not field:
                    continue
                approved=bool(spec.get("reviewed") and spec.get("accepted"))
                value=spec.get("normalized_value","")
                suggestion=spec.get("reference_suggestion","")
                status=spec.get("status","Needs Review")
                if approved:
                    continue
                if value or status in {"Missing","Conflicting"} or suggestion:
                    action="Conflicting customer values; resolve before quotation" if status=="Conflicting" else "Extracted from customer requirements; engineer review required"
                    if status=="Missing":
                        action="Customer requirement is missing; confirm with customer"
                    elif suggestion:
                        action += "; compare the reference suggestion and verify its applicability"
                    review.append({
                        "Item Number":item.get("item_number",""),
                        "Tag Number":item.get("tag_number",""),
                        "Field":field,
                        "Current value":value,
                        "Status":status,
                        "Reference suggestion":suggestion,
                        "Reference source":spec.get("reference_source",""),
                        "Action":action,
                    })
            for field in ("Unit Price","Total"):
                review.append({
                    "Item Number":item.get("item_number",""),
                    "Tag Number":item.get("tag_number",""),
                    "Field":field,
                    "Current value":"",
                    "Status":"Not entered",
                    "Reference suggestion":"",
                    "Reference source":"",
                    "Action":"Enter commercial pricing before issuing the quotation",
                })
        pd.DataFrame(review,columns=["Item Number","Tag Number","Field","Current value","Status","Reference suggestion","Reference source","Action"]).to_excel(writer,index=False,sheet_name="Review Required")
        for sheet in writer.book.worksheets:
            sheet.freeze_panes="C2" if sheet.title=="Quotation" else "A2"; sheet.auto_filter.ref=sheet.dimensions
            sheet.sheet_view.zoomScale=85
            for cell in sheet[1]:
                cell.font=Font(bold=True,color="FFFFFF"); cell.fill=PatternFill("solid",fgColor="17365D"); cell.alignment=Alignment(wrap_text=True)
            for column in sheet.columns:
                sheet.column_dimensions[get_column_letter(column[0].column)].width=min(max(max(len(str(c.value or "")) for c in column)+2,12),36)
            if sheet.title=="Customer Source":
                for row in sheet.iter_rows(min_row=2):
                    sheet.row_dimensions[row[0].row].height=48
    return output.getvalue()

def export_friend_quotation(items:list[dict[str,Any]])->bytes:
    """Export the alternate friend/company layout without discarding source fields."""
    output=BytesIO()
    rows=build_friend_quotation_rows(items)
    fields=list(FRIEND_QUOTATION_FIELDS)
    for row in rows:
        for field in row:
            if field not in fields:
                fields.append(field)
    header_row=5
    data_start_row=header_row+1
    last_column=get_column_letter(len(fields))
    data_end_row=header_row+len(rows)
    with pd.ExcelWriter(output,engine="openpyxl") as writer:
        pd.DataFrame(rows,columns=fields).to_excel(
            writer,index=False,sheet_name="Company Format",startrow=header_row-1
        )
        sheet=writer.book["Company Format"]
        sheet.merge_cells(f"A1:{last_column}1")
        sheet.merge_cells(f"A2:{last_column}2")
        sheet.merge_cells(f"A3:{last_column}3")
        sheet["A1"]=COMPANY_NAME
        sheet["A2"]=COMPANY_ADDRESS
        sheet["A3"]="VALVE QUOTATION"
        for cell_ref in ("A1","A2","A3"):
            sheet[cell_ref].alignment=Alignment(horizontal="center",vertical="center")
        sheet["A1"].font=Font(bold=True,size=16,color="FFFFFF")
        sheet["A1"].fill=PatternFill("solid",fgColor="17365D")
        sheet["A2"].font=Font(size=9,italic=True,color="404040")
        sheet["A3"].font=Font(bold=True,size=13,color="17365D")
        sheet.row_dimensions[1].height=28
        sheet.row_dimensions[2].height=22
        sheet.row_dimensions[3].height=24

        sheet.freeze_panes=f"C{data_start_row}"
        sheet.auto_filter.ref=f"A{header_row}:{last_column}{data_end_row}"
        sheet.sheet_view.zoomScale=85
        sheet.sheet_properties.pageSetUpPr.fitToPage=True
        sheet.page_setup.orientation="landscape"
        sheet.page_setup.fitToWidth=1
        sheet.page_setup.fitToHeight=0
        sheet.print_title_rows=f"1:{header_row}"

        for cell in sheet[header_row]:
            cell.font=Font(bold=True,color="FFFFFF")
            cell.fill=PatternFill("solid",fgColor="385D3A")
            cell.alignment=Alignment(wrap_text=True,vertical="center")
        sheet.row_dimensions[header_row].height=32
        for row in sheet.iter_rows(min_row=data_start_row,max_row=data_end_row):
            for cell in row:
                cell.alignment=Alignment(vertical="top",wrap_text=True)

        for column_index in range(1,len(fields)+1):
            values=[
                len(str(sheet.cell(row=row_index,column=column_index).value or ""))
                for row_index in range(header_row,data_end_row+1)
            ]
            width=min(max(max(values,default=0)+2,12),48)
            sheet.column_dimensions[get_column_letter(column_index)].width=width

        terms_heading_row=data_end_row+2
        terms_title=sheet.cell(terms_heading_row,1,"COMMERCIAL TERMS & CONDITIONS")
        sheet.merge_cells(
            start_row=terms_heading_row,start_column=1,end_row=terms_heading_row,end_column=len(fields)
        )
        terms_title.font=Font(bold=True,color="FFFFFF",size=11)
        terms_title.fill=PatternFill("solid",fgColor="17365D")
        terms_title.alignment=Alignment(vertical="center")
        sheet.row_dimensions[terms_heading_row].height=22

        terms_start_row=terms_heading_row+1
        label_end_column=min(4,len(fields)-1)
        for offset,(number,label,detail) in enumerate(COMMERCIAL_TERMS):
            row_index=terms_start_row+offset
            sheet.cell(row_index,1,number)
            sheet.cell(row_index,2,label)
            sheet.cell(row_index,label_end_column+1,detail)
            sheet.merge_cells(
                start_row=row_index,start_column=2,end_row=row_index,end_column=label_end_column
            )
            sheet.merge_cells(
                start_row=row_index,start_column=label_end_column+1,end_row=row_index,end_column=len(fields)
            )
            for cell in sheet[row_index][:len(fields)]:
                cell.alignment=Alignment(vertical="top",wrap_text=True)
                if offset%2==1:
                    cell.fill=PatternFill("solid",fgColor="EAF0F5")
            sheet.cell(row_index,1).font=Font(bold=True)
            sheet.cell(row_index,2).font=Font(bold=True)
            sheet.row_dimensions[row_index].height=30 if len(detail)>90 else 20
        sheet.print_area=f"A1:{last_column}{terms_start_row+len(COMMERCIAL_TERMS)-1}"
    return output.getvalue()
