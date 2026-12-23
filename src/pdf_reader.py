"""Page-aware PDF text and table extraction with scanned-document detection."""
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any
import pymupdf as fitz
import pdfplumber, io
from pdfplumber.utils.exceptions import PdfminerException

@dataclass
class PDFPage:
    page_number: int
    text: str
    tables: list[list[list[str | None]]]
@dataclass
class PDFExtraction:
    filename: str
    page_count: int
    pages: list[PDFPage]
    has_selectable_text: bool
    scanned_likely: bool
    message: str
    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "pages": [asdict(page) for page in self.pages]}

def extract_pdf(source: str | Path | bytes, filename: str | None = None) -> PDFExtraction:
    if isinstance(source, bytes):
        data, name = source, filename or "uploaded.pdf"
    else:
        path = Path(source); data, name = path.read_bytes(), filename or path.name
    if not data:
        raise ValueError("The uploaded PDF is empty.")
    try:
        with fitz.open(stream=data, filetype="pdf") as pdf:
            texts, count = [page.get_text("text") or "" for page in pdf], len(pdf)
    except (fitz.FileDataError, RuntimeError) as exc:
        raise ValueError(f"Unable to read PDF: {exc}") from exc
    tables = [[] for _ in range(count)]; warning = ""
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for index, page in enumerate(pdf.pages):
                tables[index] = page.extract_tables() or []
    except (OSError, ValueError, RuntimeError, PdfminerException) as exc:
        warning = f" Table extraction warning: {exc}"
    pages = [PDFPage(index + 1, text, tables[index]) for index, text in enumerate(texts)]
    has_text = any(text.strip() for text in texts)
    message = "Selectable text extracted successfully." if has_text else "No selectable text found; this may be a scanned PDF. OCR is not implemented."
    return PDFExtraction(name, count, pages, has_text, not has_text, message + warning)
