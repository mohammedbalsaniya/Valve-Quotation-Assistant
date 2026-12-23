from src.specification_extractor import extract_specifications, refresh_item_specifications
from src.validation_engine import validate_specifications
SAMPLE="Ball Valve, FP, TRUN, CL150, 8 inch, ASTM B148 C95800, TRIM: AL-BRONZE, SEAT: RPTFE, Packing: Graphite, Worm Gear Operator."
def by_field(text): return {r["field"]:r for r in extract_specifications(text,"line 1")}
def test_sample_extracts_customer_values():
    result=by_field(SAMPLE); expected={"valve_type":"Ball Valve","bore_type":"Full Bore","construction":"Trunnion Mounted","size":"8 inch","pressure_class":"150","body_material":"ASTM B148 C95800","trim_material":"Aluminium Bronze","seat_material":"RPTFE","packing":"Graphite","operation":"Worm Gear"}
    assert {k:result[k]["normalized_value"] for k in expected}==expected
def test_pressure_variants_and_unknown_terms():
    result=by_field("BV 200 mm CL-300 body Unobtainium")
    assert result["valve_type"]["normalized_value"]=="Ball Valve" and result["pressure_class"]["normalized_value"]=="300"
    assert result["size"]["normalized_value"]=="200 mm" and "Unobtainium" not in result
    assert by_field("Ball Valve CL.300")["pressure_class"]["normalized_value"]=="300"
def test_missing_fields_not_invented():
    result=by_field("Ball Valve CL150")
    assert "body_material" not in result and "nace" not in result
def test_conflicting_pressure_requirements():
    row=by_field("Ball Valve CL150 / CL300")["pressure_class"]
    assert row["status"]=="Conflicting" and validate_specifications([row])[0]["status"]=="Conflicting"

def test_unapproved_reference_mapping_keeps_reference_found_status_until_review():
    suggestion={
        "field":"stem_material",
        "normalized_value":"ASTM A182 F316",
        "reference_suggestion":"ASTM A182 F316",
        "original_text":"",
        "reviewed":False,
        "accepted":False,
    }

    assert validate_specifications([suggestion])[0]["status"]=="Reference Found"
    suggestion["rejected"]=True
    assert validate_specifications([suggestion])[0]["status"]=="Needs Review"
def test_multiple_valve_families_and_quotation_details():
    result=by_field('BFV 6" 300# A216 WCB, Soft Seat: RPTFE, Seat Retainer: SS316, Gear Operator')
    assert result["valve_type"]["normalized_value"]=="Butterfly Valve"
    assert result["pressure_class"]["normalized_value"]=="300"
    assert result["soft_seat"]["normalized_value"]=="RPTFE"
    assert result["seat_retainer"]["normalized_value"]=="SS316"
    assert "seat_material" not in result

def test_compact_class_end_connection_and_material_designations():
    result=by_field('Butterfly Valve | BFV 6" 300#FF A216 WCB')
    assert result["pressure_class"]["normalized_value"]=="300"
    assert result["end_connection"]["normalized_value"]=="FF"
    assert result["body_material"]["normalized_value"]=="ASTM A216 WCB"

    result=by_field('Ball Valve | BV 10" 150#RF A 351 Gr CF8M')
    assert result["pressure_class"]["normalized_value"]=="150"
    assert result["end_connection"]["normalized_value"]=="RF"
    assert result["body_material"]["normalized_value"]=="ASTM A351 CF8M"
    assert "nde" not in result

def test_size_is_found_even_if_pdf_table_text_has_a_joined_character():
    result=by_field('Butterfly Valve | BRuFVb b6"150#FF A216 WCB')
    assert result["size"]["normalized_value"]=="6 inch"
    assert result["pressure_class"]["normalized_value"]=="150"

def test_refresh_adds_new_extractions_without_losing_human_review():
    item={"item_number":"1","source_page":1,"description":'BV 6" 150#RF A216 WCB',"specifications":[
        {"field":"valve_type","original_text":"BV","normalized_value":"Ball Valve","method":"dictionary_exact","reviewed":True,"accepted":True,"status":"Customer Provided"},
        {"field":"operation","original_text":"","normalized_value":"Manual Choice","method":"manual","reviewed":False,"accepted":False,"status":"Needs Review"},
    ]}
    refreshed=refresh_item_specifications(item)
    fields={spec["field"]:spec for spec in refreshed}
    assert fields["valve_type"]["reviewed"] and fields["valve_type"]["accepted"]
    assert fields["pressure_class"]["normalized_value"]=="150"
    assert fields["end_connection"]["normalized_value"]=="RF"
    assert fields["operation"]["normalized_value"]=="Manual Choice"
