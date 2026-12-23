from io import BytesIO

from openpyxl import Workbook

from src.rfq_parser import parse_line_items
from src.rfq_importer import is_valid_valve_row, parse_requirement_spreadsheet
from src.specification_extractor import extract_item_specifications


def test_import_xlsx_schedule_with_long_descriptions_and_quantity():
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Sl No.", "Item", "Short Description", "Detailed Description", "Qty"])
    sheet.append([1, "Butterfly Valve", 'BFV 6" 300# A216 WCB', "Butterfly Valve, Gear Operator", 6])
    output = BytesIO()
    workbook.save(output)

    items, transcript = parse_requirement_spreadsheet(output.getvalue(), "requirements.xlsx")

    assert len(items) == 1
    assert items[0]["item_number"] == "1"
    assert items[0]["quantity"] == 6
    assert "Butterfly Valve" in items[0]["description"]
    assert "Gear Operator" in items[0]["description"]
    assert "Detailed Description" in transcript


def test_import_csv_and_reject_unrecognized_layout():
    items, _ = parse_requirement_spreadsheet(
        b"Item,Description,Qty\n1,Gate Valve 2 inch CL150,4\n",
        "requirements.csv",
    )
    assert items[0]["description"] == "Gate Valve 2 inch CL150"
    assert items[0]["quantity"] == 4

    try:
        parse_requirement_spreadsheet(b"Name,Value\nx,y\n", "invalid.csv")
    except ValueError as exc:
        assert "No line items found" in str(exc)
    else:
        raise AssertionError("Expected unrecognized input layout to be rejected")

def test_import_alternate_requirement_schedule_and_keep_source_columns():
    workbook=Workbook()
    sheet=workbook.active
    sheet.append(["Valve Type","Size","P&ID","Comment Code","Detailed Page","Document Number","Details","MOC","Service","Corrosion Allowance","TOTAL QTY","Tag No","UNS No.","Notes","Remarks"])
    sheet.append(["Ball Valve",'3" 300# FLGD',"P-101","A","42","DS-123","Full bore, trunnion mounted","ASTM A216 WCB","Sour gas","3 mm",4,"XV-101","N08020","See drawing","Verify trim"])
    output=BytesIO()
    workbook.save(output)
    items,_=parse_requirement_spreadsheet(output.getvalue(),"customer_schedule.xlsx")

    assert len(items)==1
    item=items[0]
    assert item["tag_number"]=="XV-101"
    assert item["quantity"]==4
    assert item["description"]=="Ball Valve | Full bore, trunnion mounted"
    assert item["customer_fields"]=={
        "Size":'3" 300# FLGD',
        "P&ID":"P-101",
        "Comment Code":"A",
        "Detailed Page":"42",
        "Document Number":"DS-123",
        "MOC":"ASTM A216 WCB",
        "Service":"Sour gas",
        "Corrosion Allowance":"3 mm",
        "UNS No.":"N08020",
        "Notes":"See drawing",
        "Remarks":"Verify trim",
        "Valve Type":"Ball Valve",
    }
    specs={spec["field"]:spec["normalized_value"] for spec in extract_item_specifications(item)}
    assert specs["size"]=="3 inch"
    assert specs["pressure_class"]=="300"
    assert specs["end_connection"]=="Flanged"
    assert specs["body_material"]=="ASTM A216 WCB"

def test_valve_type_headers_are_preserved_exactly_including_empty_cell():
    workbook=Workbook()
    sheet=workbook.active
    sheet.append(["Sr no","Tag Nos","Type of Valve","Size","Qty","Description"])
    sheet.append([1,"XV-1","Ball valve",'3" 300#',2,"CL300 flanged"])
    sheet.append([2,"XV-2","","2 inch",1,"Ball Valve CL150"])
    output=BytesIO()
    workbook.save(output)
    items,_=parse_requirement_spreadsheet(output.getvalue(),"types.xlsx")

    assert len(items)==2
    assert items[0]["customer_fields"]["Type of Valve"]=="Ball valve"
    assert items[1]["customer_fields"]["Type of Valve"]==""
    assert items[0]["tag_number"]=="XV-1"
    assert items[1]["tag_number"]=="XV-2"


def test_import_discards_notes_documents_and_rows_without_valve_size():
    items, _ = parse_requirement_spreadsheet(
        b"Valve Type,Size,Description,Qty,Commodity Code\n"
        b"Ball Valve,12 inch 300# RTJ,CL.300 FLGD TO B16.5,4,HVBB10G5013C2AG10BPL\n"
        b"Ball Valve,,Notes 17 21 23 58 71,,\n"
        b",,AD-3000-M-20103 datasheet reference,,\n"
        b"Compliance,,COMPLIANCE WITH PROJECT SPECIFICATION,,\n"
        b"Gate Valve,,Gate Valve without nominal size,2,\n",
        "requirements.csv",
    )

    assert len(items) == 1
    assert items[0]["customer_fields"]["Commodity Code"] == "HVBB10G5013C2AG10BPL"


def test_valid_valve_row_accepts_size_in_specification_or_source_column():
    assert is_valid_valve_row({
        "description": "Ball Valve, full bore",
        "specifications": [{"field": "size", "normalized_value": "1 1/2 inch"}],
    })
    assert is_valid_valve_row({
        "description": "Butterfly Valve",
        "customer_fields": {"Size": '6" 300# FF'},
    })
    assert not is_valid_valve_row({"description": "Notes 17, 21, 23"})


def test_separate_customer_specification_columns_are_extracted_for_matching_and_export():
    workbook=Workbook()
    sheet=workbook.active
    sheet.append(["Valve Type","Size","Class","Ends","Bore Type","Design Std","Body","Operation","Qty"])
    sheet.append(["Ball Valve","6","300","RTJ","Full","API 6D","ASTM A216 WCB","Gear",2])
    output=BytesIO()
    workbook.save(output)
    items,_=parse_requirement_spreadsheet(output.getvalue(),"separate-columns.xlsx")

    specs={spec["field"]:spec["normalized_value"] for spec in extract_item_specifications(items[0])}

    assert specs["size"]=="6 inch"
    assert specs["pressure_class"]=="300"
    assert specs["end_connection"]=="RTJ"
    assert specs["bore_type"]=="Full Bore"
    assert specs["design_standard"]=="API 6D"
    assert specs["body_material"]=="ASTM A216 WCB"
    assert specs["operation"]=="Gear Operator"


def test_pdf_table_rows_are_parsed_using_headers():
    items = parse_line_items([{
        "page_number": 2,
        "text": "",
        "tables": [[
            ["Sl No.", "Item", "Short Description", "Detailed Description", "Qty"],
            ["3", "Gate Valve", 'GV 4" 150#', "ASTM A351 CF8M", "2"],
        ]],
    }])
    assert len(items) == 1
    assert items[0]["item_number"] == "3"
    assert items[0]["quantity"] == 2
    assert items[0]["source_page"] == 2
    assert "ASTM A351 CF8M" in items[0]["description"]


def test_pdf_table_rows_receive_clean_wrapped_details_in_item_order():
    page={
        "page_number":1,
        "text":(
            "Sl No. Item Short Description Detailed Description Qty\n"
            "1 Ball Valve BV 6\" 150#RF A216 WCB 2\n"
            "2 Ball Valve BV 4\" 300#FF B148 C95800 1\n"
            "Total\n3\n"
            "Ball Valve,FP,TRUB,CL150,RF,ASTM A216 WCB,TRIM:SS316SEAT:RPTFE,Packing:FG,API 6D,Worm Gear Operator\n"
            "BV 4\" 300#FF B148 C95800\n"
            "Ball Valve,REP,TRUB,CL300,FF,ASTM B148 C95800,TRIM:AL-BRONZE,API 6D,Lever\n"
        ),
        "tables":[[
            ["Sl No.","Item","Short Description","Detailed Description","Qty"],
            ["1","Ball Valve",'BV 6" 150#RF A216 WCB',"",2],
            ["2","Ball Valve",'BV 4" 300#FF B148 C95800',"",1],
        ]],
    }
    items=parse_line_items([page])
    assert len(items)==2
    assert 'BV 4" 300#FF B148 C95800' in items[1]["description"]
    first={spec["field"]:spec["normalized_value"] for spec in extract_item_specifications(items[0])}
    second={spec["field"]:spec["normalized_value"] for spec in extract_item_specifications(items[1])}
    assert first["construction"]=="Trunnion Mounted"
    assert first["operation"]=="Worm Gear"
    assert first["seat_material"]=="RPTFE"
    assert second["bore_type"]=="Reduced Bore"
    assert second["operation"]=="Lever"
