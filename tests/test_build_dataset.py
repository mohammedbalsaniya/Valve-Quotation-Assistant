from src.build_dataset import extract_detail_ball, extract_detail_gate_globe


def test_gate_globe_extraction_pairs_labels_and_values_within_each_block():
    text = """\
GENERAL SPECIFICATION
SEAT LEAKAGE RATE
OTHER SUPPLEMENTARY TESTS
FUGITIVE EMISSION REQUIREMENT
API 598, SECTION 10.14
API 598 AND AD-3000-M-20100
YES, ISO 15848
MATERIAL SPECIFICATION
BODY/BONNET
WEDGE MATERIAL
ASTM A216 WCB
ASTM A351 CF8M + STELLITE 6
"""

    result = extract_detail_gate_globe(text)

    assert result == {
        "seat_leakage_rate": "API 598, SECTION 10.14",
        "other_supplementary_tests": "API 598 AND AD-3000-M-20100",
        "fugitive_emission_requirement": "YES, ISO 15848",
        "body_bonnet": "ASTM A216 WCB",
        "wedge_material": "ASTM A351 CF8M + STELLITE 6",
    }


def test_ball_extraction_keeps_label_value_parser():
    text = """\
BODY/BONNET :
ASTM A216 WCB
DESIGN CODE :
API 6D
"""

    assert extract_detail_ball(text) == {
        "body_bonnet": "ASTM A216 WCB",
        "design_code": "API 6D",
    }


def test_gate_globe_falls_back_when_equal_length_blocks_are_semantically_misaligned():
    text = """\
MATERIAL SPECIFICATION
STEM
LIFTING LUGS
REQUIRED FOR VALVE WEIGHING 250 KG AND ABOVE
FORGED, ANTI BLOW-OUT - ASTM A182 GR.F316
"""

    result = extract_detail_gate_globe(text)

    assert result["stem"] == "FORGED, ANTI BLOW-OUT - ASTM A182 GR.F316"
    assert result["lifting_lugs"] == "REQUIRED FOR VALVE WEIGHING 250 KG AND ABOVE"


def test_gate_globe_fallback_recognizes_forged_valve_material_values():
    text = """\
MATERIAL SPECIFICATION
BODY/BONNET
WEDGE MATERIAL
SEAT
BODY SEAT
NDT & HARDNESS REQUIREMENT
INSPECTION CERTIFICATION
BACK SEAT
STEM
H2S: H20: C02: BTEX: CHLORIDE:
NOT APPLICABLE
ASTM A105N
ASTM A182 F316 + STELLITE 6
RENEWABLE - ASTM A182 F316 + STELLITE 6
ASTM A182 Gr.F316 + STELLITE 6
ASTM A182 F316 + STELLITE 6
ANTI BLOW-OUT - ASTM A182 F316
"""

    result = extract_detail_gate_globe(text)

    assert result["body_bonnet"] == "ASTM A105N"
    assert result["wedge_material"] == "ASTM A182 F316 + STELLITE 6"
    assert result["seat"] == "RENEWABLE - ASTM A182 F316 + STELLITE 6"
    assert result["body_seat"] == "ASTM A182 Gr.F316 + STELLITE 6"
    assert result["back_seat"] == "ASTM A182 F316 + STELLITE 6"
    assert result["stem"] == "ANTI BLOW-OUT - ASTM A182 F316"
