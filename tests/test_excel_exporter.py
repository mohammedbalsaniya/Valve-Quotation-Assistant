from io import BytesIO
from openpyxl import load_workbook
from src.excel_exporter import (
    FRIEND_QUOTATION_FIELDS,
    build_friend_quotation_rows,
    build_quotation_rows,
    export_friend_quotation,
    export_quotation,
    prepare_draft_quotation_items,
    QUOTATION_FIELDS,
    _format_bore,
    _format_class,
    _format_ends,
    _format_operation,
    _format_size,
)
from src.rfq_parser import parse_line_items
def test_export_blank_fields_stay_blank_and_flagged():
    raw=export_quotation([{"item_number":"1","quantity":1,"specifications":[{"field":"valve_type","normalized_value":"Ball Valve","status":"Needs Review"}]}])
    wb=load_workbook(BytesIO(raw),data_only=True); ws=wb["Quotation"]
    columns={cell.value:cell.column for cell in ws[1]}
    assert ws.max_column==len(QUOTATION_FIELDS)
    assert ws.cell(2,columns["Valve Type"]).value=="Ball Valve"
    assert ws.cell(2,columns["Body"]).value is None
    assert wb["Review Required"].max_row>1
def test_multiple_line_items_quantity_tag():
    items=parse_line_items([{"page_number":1,"text":"1 TAG: XV-1 Ball Valve CL150 QTY 2\n2 Ball Valve CL300"}])
    assert len(items)==2 and items[0]["tag_number"]=="XV-1" and items[0]["quantity"]==2

def test_generic_quotation_columns_map_customer_specifications_without_prices():
    row=build_quotation_rows([{
        "item_number":"4","tag_number":"XV-4","quantity":6,
        "specifications":[
            {"field":"valve_type","normalized_value":"Butterfly Valve","status":"Customer Provided"},
            {"field":"body_material","normalized_value":"ASTM A216 WCB","status":"Customer Provided"},
            {"field":"seat_retainer","normalized_value":"SS316","status":"Customer Provided"},
        ],
    }])[0]
    assert row["Valve Type"]=="Butterfly Valve"
    assert row["Body"]=="ASTM A216 WCB"
    assert row["Seat Retainer"]=="SS316"
    assert row["Unit Price"]=="" and row["Total"]==""
    assert "Design Std" in QUOTATION_FIELDS and "NACE" in QUOTATION_FIELDS

def test_draft_includes_unreviewed_customer_values_but_not_unapproved_reference_values():
    item={"item_number":"1","quantity":1,"description":"BV 6 inch","specifications":[
        {"field":"valve_type","original_text":"BV","normalized_value":"Ball Valve","status":"Needs Review"},
        {"field":"operation","original_text":"","normalized_value":"Gear Operator","reference_suggestion":"Gear Operator","status":"Needs Review","reviewed":False,"accepted":False},
    ]}
    prepared=prepare_draft_quotation_items([item])
    row=build_quotation_rows(prepared)[0]
    assert row["Valve Type"]=="Ball Valve"
    assert row["Operation"]==""

def test_export_flags_included_unreviewed_values_for_engineer_review():
    item={"item_number":"1","quantity":2,"specifications":[
        {"field":"valve_type","original_text":"BV","normalized_value":"Ball Valve","status":"Needs Review","reviewed":False,"accepted":False},
    ]}
    workbook=load_workbook(BytesIO(export_quotation([item])),data_only=True)
    review=workbook["Review Required"]
    assert any(review.cell(row,5).value=="Needs Review" for row in range(2,review.max_row+1))

def test_source_sheet_keeps_original_customer_row_and_quote_description_is_compact():
    item={"item_number":"2","tag_number":"","quantity":6,"description":"Butterfly Valve | BFV 6 inch 150#FF | garbled full detail","original_text":"2 | Butterfly Valve | BFV 6 inch 150#FF | garbled full detail | 6","specifications":[]}
    workbook=load_workbook(BytesIO(export_quotation([item])),data_only=True)
    quote=workbook["Quotation"]
    headers={cell.value:cell.column for cell in quote[1]}
    assert quote.cell(2,headers["Customer Description"]).value=="Butterfly Valve | BFV 6 inch 150#FF"
    source=workbook["Customer Source"]
    assert source.cell(2,5).value==item["original_text"]

def test_quote_preserves_alternate_customer_schedule_fields():
    item={
        "item_number":"1","tag_number":"XV-101","quantity":4,
        "description":"Ball Valve | Full bore, trunnion mounted",
        "customer_fields":{
            "Size":'3" 300# FLGD',"P&ID":"P-101","Comment Code":"A",
            "Detailed Page":"42","Document Number":"DS-123","MOC":"ASTM A216 WCB",
            "Service":"Sour gas","Corrosion Allowance":"3 mm","Custom Field":"original value",
        },
        "specifications":[
            {"field":"valve_type","normalized_value":"Ball Valve","status":"Needs Review","original_text":"Ball Valve"},
            {"field":"size","normalized_value":"3 inch","status":"Needs Review","original_text":'3"'},
            {"field":"pressure_class","normalized_value":"300","status":"Needs Review","original_text":"300#"},
            {"field":"body_material","normalized_value":"ASTM A216 WCB","status":"Needs Review","original_text":"ASTM A216 WCB"},
        ],
    }
    workbook=load_workbook(BytesIO(export_quotation([item])),data_only=True)
    quote=workbook["Quotation"]
    headers={cell.value:cell.column for cell in quote[1]}
    row=2
    assert quote.cell(row,headers["Tag Number"]).value=="XV-101"
    assert quote.cell(row,headers["P&ID"]).value=="P-101"
    assert quote.cell(row,headers["Comment Code"]).value=="A"
    assert quote.cell(row,headers["Detailed Page"]).value=="42"
    assert quote.cell(row,headers["Document Number"]).value=="DS-123"
    assert quote.cell(row,headers["MOC"]).value=="ASTM A216 WCB"
    assert quote.cell(row,headers["Service"]).value=="Sour gas"
    assert quote.cell(row,headers["Corrosion Allowance"]).value=="3 mm"
    source=workbook["Customer Source"]
    source_headers={cell.value:cell.column for cell in source[1]}
    assert source.cell(2,source_headers["Custom Field"]).value=="original value"

def test_friend_format_preserves_its_columns_and_can_be_downloaded_separately():
    item={
        "item_number":"1","tag_number":"XV-101","quantity":4,
        "description":"Ball Valve | BV 3 inch 300# FLGD | full detailed description",
        "customer_fields":{
            "Size":'3" 300# FLGD',"P&ID":"P-101","Comment Code":"A",
            "Detailed Page":"42","Document Number":"DS-123","MOC":"ASTM A216 WCB",
            "Service":"Sour gas","Corrosion Allowance":"3 mm","TOTAL QTY":"4",
            "UNS No.":"N08020","Notes":"See drawing","Remarks":"Verify trim",
            "Customer Extension":"keep this",
        },
        "specifications":[
            {"field":"valve_type","normalized_value":"Ball Valve","status":"Needs Review","original_text":"Ball Valve"},
            {"field":"size","normalized_value":"3 inch","status":"Needs Review","original_text":'3"'},
            {"field":"pressure_class","normalized_value":"300","status":"Needs Review","original_text":"300#"},
            {"field":"body_material","normalized_value":"ASTM A216 WCB","status":"Needs Review","original_text":"ASTM A216 WCB"},
        ],
    }
    row=build_friend_quotation_rows([item])[0]
    assert list(row)[:len(FRIEND_QUOTATION_FIELDS)]==FRIEND_QUOTATION_FIELDS
    assert row["Valve Type"]=="Ball Valve"
    assert row["Sr no"]=="1"
    assert row["Tag Nos"]=="XV-101"
    assert row["Size"]=='3"'
    assert row["Body"]=="ASTM A216 WCB"
    assert row["Qty"]==4
    assert row["Offers"]=="" and row["Total"]==""

    workbook=load_workbook(BytesIO(export_friend_quotation([item])),data_only=True)
    assert workbook.sheetnames==["Company Format"]
    sheet=workbook["Company Format"]
    headers={cell.value:cell.column for cell in sheet[5]}
    assert list(headers)==FRIEND_QUOTATION_FIELDS
    assert sheet.cell(6,headers["Tag Nos"]).value=="XV-101"
    assert sheet.cell(6,headers["Valve Type"]).value=="Ball Valve"

def test_company_format_normalizes_quote_size_class_ends_bore_and_operation():
    item={
        "item_number":"1","quantity":1,"description":"Ball Valve",
        "customer_fields":{"Size":'12" 300# RTJ'},
        "specifications":[
            {"field":"size","normalized_value":"12 inch","status":"Needs Review","original_text":"12 inch"},
            {"field":"pressure_class","normalized_value":"300","status":"Needs Review","original_text":"300"},
            {"field":"end_connection","normalized_value":"Flanged / RTJ","status":"Needs Review","original_text":"Flanged / RTJ"},
            {"field":"bore_type","normalized_value":"Full Bore","status":"Needs Review","original_text":"Full Bore"},
            {"field":"operation","normalized_value":"Worm Gear Operator","status":"Needs Review","original_text":"Worm Gear Operator"},
        ],
    }

    row=build_friend_quotation_rows([item])[0]

    assert row["Size"]=='12"'
    assert row["Class"]=="300#"
    assert row["Ends"]=="RTJ"
    assert row["Bore Type"]=="Full"
    assert row["Operation"]=="Gear"
    assert row["Offers"]=="" and row["Total"]==""


def test_format_helpers_handle_mixed_fraction_and_common_operation_labels():
    assert _format_size("1 1/2 inch")=='1 1/2"'
    assert _format_size('12"-300# RTJ')=='12"'
    assert _format_class("ANSI CLASS 150")=="150#"
    assert _format_ends("Flanged to ASME B16.5, RF")=="RF"
    assert _format_bore("Reduced Bore")=="Reduced"
    assert _format_operation("Hand Wheel Operated")=="Handwheel"

def test_friend_format_copies_imported_valve_type_verbatim_or_leaves_empty_for_human():
    specs=[{"field":"valve_type","normalized_value":"Ball Valve","status":"Needs Review","original_text":"BV"}]
    with_value={
        "item_number":"1","quantity":1,"description":"Ball Valve",
        "customer_fields":{"Valve Type":"Ball valve"},
        "specifications":specs,
    }
    empty_value={
        "item_number":"2","quantity":1,"description":"Unclassified requirement",
        "customer_fields":{"Type of Valve":""},
        "specifications":specs,
    }
    absent_value={
        "item_number":"3","quantity":1,"description":"Ball Valve",
        "customer_fields":{},
        "specifications":specs,
    }
    rows=build_friend_quotation_rows([with_value,empty_value,absent_value])
    assert rows[0]["Valve Type"]=="Ball valve"
    assert rows[1]["Valve Type"]==""

def test_friend_format_includes_design_in_nonempty_valve_type_without_filling_explicitly_blank_type():
    construction={"field":"construction","normalized_value":"Trunnion Mounted","status":"Needs Review","original_text":"TRUN"}
    with_type={
        "item_number":"1","quantity":1,"description":"Ball Valve",
        "customer_fields":{"Valve Type":"Ball Valve"},
        "specifications":[
            {"field":"valve_type","normalized_value":"Ball Valve","status":"Needs Review","original_text":"Ball Valve"},
            construction,
        ],
    }
    explicitly_blank={
        "item_number":"2","quantity":1,"description":"Ball Valve",
        "customer_fields":{"Valve Type":""},
        "specifications":[
            {"field":"valve_type","normalized_value":"Ball Valve","status":"Needs Review","original_text":"Ball Valve"},
            construction,
        ],
    }

    rows=build_friend_quotation_rows([with_type,explicitly_blank])

    assert rows[0]["Valve Type"]=="Ball Valve, Trunnion Mounted"
    assert rows[1]["Valve Type"]==""

def test_friend_format_includes_reference_values_only_after_engineer_approval():
    suggestion={
        "field":"body_material","original_text":"","normalized_value":"",
        "reference_suggestion":"ASTM A216 WCB","reference_source":"Gate valve datasheet",
        "reference_page":12,"status":"Needs Review","reviewed":False,"accepted":False,
    }
    item={"item_number":"1","quantity":1,"specifications":[suggestion]}
    unapproved=build_friend_quotation_rows(prepare_draft_quotation_items([item]))[0]
    assert unapproved["Body"]==""

    approved_item={**item,"specifications":[{
        **suggestion,"normalized_value":"ASTM A216 WCB","reviewed":True,"accepted":True,
    }]}
    approved=build_friend_quotation_rows(prepare_draft_quotation_items([approved_item]))[0]
    assert approved["Body"]=="ASTM A216 WCB"
