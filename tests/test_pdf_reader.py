from io import BytesIO
from PIL import Image, ImageDraw
from reportlab.lib import colors
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle
from src.pdf_reader import extract_pdf
from pdfplumber.utils.exceptions import PdfminerException

def create_pdf(lines=(), table=False, scanned=False):
    out=BytesIO(); c=canvas.Canvas(out)
    for i,line in enumerate(lines): c.drawString(40,780-i*20,line)
    if table:
        grid=Table([["Item","Description","Quantity"],["1","Ball Valve","2"]],colWidths=[70,250,100],rowHeights=24)
        grid.setStyle(TableStyle([("GRID",(0,0),(-1,-1),1,colors.black)])); grid.wrapOn(c,500,100); grid.drawOn(c,40,680)
    if scanned:
        image=Image.new("RGB",(900,200),"white"); ImageDraw.Draw(image).text((20,50),"Scanned Ball Valve RFQ",fill="black")
        c.drawImage(ImageReader(image),40,500,width=450,height=100)
    c.save(); return out.getvalue()

def test_selectable_text_and_page_number():
    result=extract_pdf(create_pdf(["1 Ball Valve CL150"]),"test.pdf")
    assert result.has_selectable_text and result.page_count==1 and "Ball Valve" in result.pages[0].text
    assert result.pages[0].page_number==1

def test_pdf_table_is_extracted():
    result=extract_pdf(create_pdf(table=True),"table.pdf")
    assert result.has_selectable_text and result.pages[0].tables
    assert any("Ball Valve" in str(cell) for table in result.pages[0].tables for row in table for cell in row)

def test_image_only_pdf_reports_scanned_likely():
    result=extract_pdf(create_pdf(scanned=True),"scan.pdf")
    assert result.scanned_likely and "OCR is not implemented" in result.message

def test_pdf_table_parser_failure_keeps_selectable_text(monkeypatch):
    def fail_table_parser(*args,**kwargs):
        raise PdfminerException("No /Root object")
    monkeypatch.setattr("src.pdf_reader.pdfplumber.open",fail_table_parser)
    result=extract_pdf(create_pdf(["A readable valve datasheet page"]),"repaired.pdf")
    assert result.has_selectable_text
    assert "A readable valve datasheet page" in result.pages[0].text
    assert "Table extraction warning" in result.message
