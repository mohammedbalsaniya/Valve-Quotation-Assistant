from pathlib import Path

import pymupdf as fitz

from src.company_datasheet_dataset import (
    load_company_datasheet_dataset,
    save_company_datasheet_dataset,
    search_company_datasheet_candidates,
)


def _datasheet(path: Path) -> None:
    document = fitz.open()
    page = document.new_page(width=612, height=792)
    page.insert_text((60, 50), "VALVE DATA SHEETS FOR BALL VALVE REV 1")
    page.insert_text((60, 70), "PAGE NO.")
    page.insert_text((60, 80), "1")
    page.insert_text((60, 90), "COMMODITY CODE")
    page.insert_text((60, 100), "BV123")
    page.insert_text((60, 120), "REV")
    page.insert_text((60, 130), "1")
    rows = [
        ("VALVE RATING", "ANSI CLASS 150", "DESIGN CODE", "API 6D"),
        ("SIZE RANGE", "NPS 2 TO NPS 8", "BORE TYPE", "FULL BORE"),
        ("END CONNECTIONS", "FLANGED TO ASME B16.5", "BODY/BONNET", "ASTM A216 WCB"),
        ("BALL", "ASTM A182 F316", "OPERATOR", "LEVER"),
    ]
    for index, (left_label, left_value, right_label, right_value) in enumerate(rows):
        y = 160 + index * 20
        page.insert_text((72, y), left_label)
        page.insert_text((164, y), ":")
        page.insert_text((176, y), left_value)
        page.insert_text((299, y), right_label)
        page.insert_text((412, y), ":")
        page.insert_text((423, y), right_value)
    document.save(path)
    document.close()


def test_dataset_extracts_structured_values_with_source_and_search_scope(tmp_path: Path):
    source = tmp_path / "Ball Valve Datasheet.pdf"
    _datasheet(source)

    dataset_path = tmp_path / "company_datasheets.json"
    dataset = save_company_datasheet_dataset(tmp_path, dataset_path)
    dataset = load_company_datasheet_dataset(dataset_path)

    assert dataset["record_count"] == 1
    record = dataset["documents"][0]["records"][0]
    assert record["pdf_page"] == 1
    assert record["sheet_page"] == 1
    assert record["commodity_code"] == "BV123"
    assert record["revision"] == "1"
    assert record["valve_family"] == "Ball Valve"
    assert any(
        field.get("spec_field") == "body_material"
        and field["value"] == "ASTM A216 WCB"
        for field in record["fields"]
    )

    candidates = search_company_datasheet_candidates(
        {"description": "Ball Valve 6 inch 150#"},
        dataset,
        "body_material",
    )
    assert candidates
    assert candidates[0]["value"] == "ASTM A216 WCB"
    assert candidates[0]["source_filename"] == source.name
    assert candidates[0]["pdf_page"] == 1
    assert candidates[0]["commodity_code"] == "BV123"


def test_dataset_does_not_match_an_unrelated_valve_family(tmp_path: Path):
    source = tmp_path / "Ball Valve Datasheet.pdf"
    _datasheet(source)
    dataset = save_company_datasheet_dataset(tmp_path, tmp_path / "company_datasheets.json")

    candidates = search_company_datasheet_candidates(
        {"description": "Gate Valve 6 inch 150#"},
        dataset,
        "body_material",
    )

    assert candidates == []
