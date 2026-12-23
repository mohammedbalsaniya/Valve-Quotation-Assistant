from io import BytesIO
from pathlib import Path

from reportlab.pdfgen import canvas

from src.reference_manager import ReferenceManager
from src.reference_matcher import search_references


def _pdf(text: str) -> bytes:
    output=BytesIO()
    document=canvas.Canvas(output)
    document.drawString(40,760,text)
    document.save()
    return output.getvalue()


def test_local_reference_index_is_page_searchable_and_idempotent(tmp_path:Path):
    source=tmp_path/"Ball Valve Datasheet.pdf"
    source.write_bytes(_pdf("Ball Valve API 6D ASTM A216 WCB"))
    manager=ReferenceManager(tmp_path/"local_index")

    record,changed=manager.index_local_pdf(source)
    assert changed
    assert record["source_filename"]==source.name
    assert record["source_type"]=="local_company_file"
    assert record["source_url"]==""
    assert record["page_count"]==1
    assert "API 6D" in record["pages"][0]["text"]
    matches=search_references("Ball Valve API 6D",manager.list_references())
    assert matches[0]["source_document"]==source.name
    assert matches[0]["page_number"]==1

    same_record,changed=manager.index_local_pdf(source)
    assert not changed
    assert same_record["source_sha256"]==record["source_sha256"]


def test_local_reference_index_refreshes_changed_pdf(tmp_path:Path):
    source=tmp_path/"Gate Valve Datasheet.pdf"
    source.write_bytes(_pdf("Gate Valve API 600"))
    manager=ReferenceManager(tmp_path/"local_index")
    first,_=manager.index_local_pdf(source)

    source.write_bytes(_pdf("Gate Valve API 600 ASTM A216 WCB"))
    updated,changed=manager.index_local_pdf(source)

    assert changed
    assert updated["id"]==first["id"]
    assert updated["source_sha256"]!=first["source_sha256"]
    assert "ASTM A216 WCB" in updated["pages"][0]["text"]
