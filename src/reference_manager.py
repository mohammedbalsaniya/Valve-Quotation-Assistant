"""Local technical-reference library backed by structured JSON and optional PDFs."""
import hashlib, json, logging
from datetime import date
from pathlib import Path
from typing import Any
from src.pdf_reader import extract_pdf
logger=logging.getLogger(__name__)
class ReferenceManager:
    def __init__(self,directory: str|Path|None=None):
        self.directory=Path(directory or Path(__file__).resolve().parents[1]/"data/references"); self.directory.mkdir(parents=True,exist_ok=True)
    def list_references(self)->list[dict[str,Any]]:
        result=[]
        for path in sorted(self.directory.glob("*.json")):
            try:
                record=json.loads(path.read_text(encoding="utf-8"))
                if isinstance(record,dict): record.setdefault("id",path.stem); record.setdefault("metadata_path",str(path)); result.append(record)
            except (OSError,json.JSONDecodeError): logger.exception("Invalid reference metadata: %s",path); raise
        return result
    def add_pdf(self,content:bytes,metadata:dict[str,Any])->dict[str,Any]:
        if not metadata.get("title") or not metadata.get("source_url"):
            raise ValueError("Reference title and source URL are required for provenance.")
        result=extract_pdf(content,metadata.get("filename","reference.pdf"))
        record={**metadata,"id":metadata.get("id",Path(metadata.get("filename","reference")).stem),"page_count":result.page_count,
                "pages":[{"page_number":p.page_number,"text":self._page_text(p)} for p in result.pages],"content_type":"pdf"}
        safe="".join(c for c in str(record["id"]) if c.isalnum() or c in "-_") or "reference"
        if (self.directory/f"{safe}.json").exists():
            raise ValueError(f"Reference ID already exists: {safe}")
        self._write_record(record)
        return record

    @staticmethod
    def _page_text(page:Any)->str:
        sections=[page.text.strip()] if page.text.strip() else []
        for table in page.tables:
            for row in table:
                cells=[str(cell).strip() for cell in row if cell and str(cell).strip()]
                if cells:
                    sections.append(" | ".join(cells))
        return "\n".join(sections)

    def _write_record(self,record:dict[str,Any])->None:
        safe="".join(c for c in str(record["id"]) if c.isalnum() or c in "-_") or "reference"
        destination=self.directory/f"{safe}.json"
        temporary=destination.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(record,indent=2),encoding="utf-8")
        temporary.replace(destination)

    def index_local_pdf(self,path:str|Path)->tuple[dict[str,Any],bool]:
        """Index a local PDF without copying it; return its record and whether it changed."""
        source=Path(path).expanduser().resolve()
        if not source.is_file() or source.suffix.lower()!=".pdf":
            raise ValueError(f"Local reference is not a PDF file: {source.name}")
        content=source.read_bytes()
        digest=hashlib.sha256(content).hexdigest()
        identifier=f"{source.stem}-{hashlib.sha256(str(source).encode('utf-8')).hexdigest()[:12]}"
        safe="".join(c for c in identifier if c.isalnum() or c in "-_") or "reference"
        destination=self.directory/f"{safe}.json"
        if destination.exists():
            try:
                current=json.loads(destination.read_text(encoding="utf-8"))
            except (OSError,json.JSONDecodeError):
                logger.exception("Unable to read local reference index %s",destination)
                raise
            if isinstance(current,dict) and current.get("source_sha256")==digest:
                return current,False
        result=extract_pdf(content,source.name)
        families=self._valve_families(source.name)
        record={
            "id":safe,
            "title":source.stem,
            "manufacturer":"",
            "valve_family":", ".join(families) if families else "Industrial Valves",
            "valve_families":families,
            "document_type":"Company datasheet",
            "source_url":"",
            "source_filename":source.name,
            "source_type":"local_company_file",
            "source_sha256":digest,
            "download_date":date.today().isoformat(),
            "page_count":result.page_count,
            "has_selectable_text":result.has_selectable_text,
            "scanned_likely":result.scanned_likely,
            "extraction_message":result.message,
            "pages":[{"page_number":page.page_number,"text":self._page_text(page)} for page in result.pages],
            "content_type":"pdf",
            "disclaimer":"Internal local reference. Search matches require engineer verification and do not establish applicability.",
        }
        self._write_record(record)
        return record,True

    @staticmethod
    def _valve_families(filename:str)->list[str]:
        name=filename.casefold()
        families=[]
        for markers,label in [
            (("ball valve",),"Ball Valve"),
            (("idbb","double block","bleed"),"Double Block & Bleed"),
            (("cast gate","forged gate","gate valve"),"Gate Valve"),
            (("globe",),"Globe Valve"),
            (("swing check","lift check","dual plate check","check valve"),"Check Valve"),
        ]:
            if any(marker in name for marker in markers) and label not in families:
                families.append(label)
        return families
    def add_metadata(self,metadata:dict[str,Any])->dict[str,Any]:
        if not metadata.get("title"): raise ValueError("Reference title is required.")
        if not metadata.get("source_url"):
            raise ValueError("Reference source URL is required for provenance.")
        safe="".join(c for c in str(metadata.get("id",metadata["title"].lower().replace(" ","-"))) if c.isalnum() or c in "-_") or "reference"
        destination=self.directory/f"{safe}.json"
        if destination.exists(): raise ValueError(f"Reference ID already exists: {safe}")
        record={**metadata,"id":safe}; self._write_record(record); return record
