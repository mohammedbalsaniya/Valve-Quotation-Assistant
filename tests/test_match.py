from src.match import (
    build_match_query,
    fill_specs_from_mapping,
    find_match,
    load_mapping,
    parse_size_inches,
    parse_size_range,
    score_match,
)


def _entry():
    return {
        "commodity_code": "HVBA10A5012B4AG00AAC",
        "valve_family": "Ball Valve",
        "size_range": '1/2" TO 12"',
        "rating": "300#",
        "valve_rating": "ANSI CLASS 300",
        "end_connections": "FLANGED TO ASME B16.5, RF",
        "body_bonnet": "ASTM A216 GR. WCB",
        "bore": "FULL BORE",
        "operator": "WORM GEAR",
        "detail_page": 42,
        "ball": "ASTM A182 F316",
        "stem": "ASTM A182 F316",
        "body_seat": "ASTM A182 F316",
        "wedge_material": "ASTM A182 F316",
        "seat": "RPTFE",
        "seal_material": "Viton AED",
        "gland_packing": "Flexible graphite",
        "spring_seat_and__antistatic": "Inconel X718",
        "body___closure_bolts": "ASTM A193 GR. B7",
        "body___closure_nuts": "ASTM A194 GR. 2H",
        "nace_requirements": "YES",
        "ndt_and__hardness_requirement": "RT/UT/LPT",
        "design_code": "API 6D",
        "valve_construction_type": "Trunnion mounted",
    }


def test_load_mapping_uses_project_relative_path_and_contains_generated_records():
    mapping = load_mapping()

    assert len(mapping) == 415
    assert mapping["HVGA10A5032B1AG10AYL"]["document"] == "AD-3000-M-20101"


def test_size_parsing_handles_mixed_fractions_and_datasheet_ranges():
    assert parse_size_inches("1 1/2 inch") == 1.5
    assert parse_size_inches('3/4"') == 0.75
    assert parse_size_range('1/2" TO 1 1/2"') == (0.5, 1.5)


def test_match_scoring_uses_family_size_class_ends_body_bore_and_operation():
    entry = _entry()
    query = {
        "valve_type": "Ball Valve",
        "size": "6 inch",
        "class": "300",
        "ends": "Flanged / RF",
        "body": "ASTM A216 WCB",
        "bore_type": "Full Bore",
        "operation": "Gear Operator",
    }

    assert score_match(query, entry) == 80
    matched, score = find_match(query, {entry["commodity_code"]: entry})
    assert matched == entry
    assert score == 80


def test_match_rejects_wrong_family_or_size_outside_datasheet_range():
    entry = _entry()
    mapping = {entry["commodity_code"]: entry}

    matched, score = find_match(
        {"valve_type": "Gate Valve", "size": "6 inch", "class": "300"},
        mapping,
    )
    assert matched is None
    assert score == 0

    matched, score = find_match(
        {"valve_type": "Ball Valve", "size": "24 inch", "class": "300"},
        mapping,
    )
    assert matched is None
    assert score == 0


def test_match_query_uses_original_customer_columns_and_extracted_fields():
    query = build_match_query(
        [{"field": "operation", "normalized_value": "Gear"}],
        customer_fields={
            "Valve Type": "Ball Valve",
            "Size": '12" 300# RTJ',
            "MOC": "ASTM A216 WCB",
        },
        description="Full bore, trunnion mounted",
    )

    assert query["valve_type"] == "Ball Valve"
    assert query["size"] == '12" 300# RTJ'
    assert query["class"] == "300"
    assert query["ends"] == "RTJ"
    assert query["body"] == "ASTM A216 WCB"
    assert query["operation"] == "Gear"


def test_mapping_fills_only_empty_fields_as_unapproved_reviewable_suggestions():
    entry = _entry()
    specs = [
        {"field": "stem_material", "normalized_value": "Client-provided stem", "status": "Needs Review"},
        {"field": "ball_disc_material", "normalized_value": "", "status": "Missing"},
    ]

    fill_specs_from_mapping(specs, entry)
    by_field = {spec["field"]: spec for spec in specs}

    assert by_field["stem_material"]["normalized_value"] == "Client-provided stem"
    assert by_field["ball_disc_material"]["normalized_value"] == "ASTM A182 F316"
    assert by_field["ball_disc_material"]["reference_suggestion"] == "ASTM A182 F316"
    assert by_field["ball_disc_material"]["reference_page"] == 42
    assert by_field["ball_disc_material"]["accepted"] is False
    assert by_field["seat_retainer"]["normalized_value"] == "ASTM A182 F316"
    assert by_field["bolting"]["normalized_value"] == "ASTM A193 GR. B7 / ASTM A194 GR. 2H"
    assert by_field["design_standard"]["normalized_value"] == "API 6D"
