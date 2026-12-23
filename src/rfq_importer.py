"""Import line items from customer-provided Excel and CSV requirement schedules."""
from __future__ import annotations

import csv
from io import BytesIO, StringIO
from pathlib import Path
import re
from typing import Any
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from src.rfq_parser import _cell_text, _header_kind


_VALID_VALVE_TYPES = (
    "ball valve",
    "gate valve",
    "globe valve",
    "check valve",
    "butterfly valve",
    "idbb",
    "double block",
)
_VALVE_TYPE_FIELDS = {"valvetype", "typeofvalve", "itemname", "productname", "item"}
_SIZE_RE = re.compile(
    r"(?:\bNPS\s*(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?)\b|\bDN\s*\d{1,4}\b|(?<![\w.])(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?)\s*(?:\"|″|INCH(?:ES)?\b|IN\.?\b|MM\b))",
    re.IGNORECASE,
)
_NON_VALVE_DESCRIPTION_RE = re.compile(
    r"^(?:AD-\d+|AGES-[A-Z]+|MSS-SP|COMPLIANCE|NOTES?|DOCUMENT)\b",
    re.IGNORECASE,
)


def is_valid_valve_row(item: dict[str, Any]) -> bool:
    """Keep only valve rows with a recognizable family and nominal size."""
    description = str(item.get("description", "") or "").strip()
    if not description or description.casefold().startswith("notes"):
        return False
    if _NON_VALVE_DESCRIPTION_RE.match(description):
        return False

    customer_fields = item.get("customer_fields", {})
    valve_type = str(item.get("valve_type", "") or "").strip()
    if not valve_type:
        for name, value in customer_fields.items():
            compact_name = re.sub(r"[^a-z0-9]", "", str(name).casefold())
            if compact_name in _VALVE_TYPE_FIELDS and str(value or "").strip():
                valve_type = str(value).strip()
                break
    type_text = f"{valve_type} {description}".casefold()
    has_valve_type = any(valid_type in type_text for valid_type in _VALID_VALVE_TYPES)
    if not has_valve_type:
        abbreviation_patterns = (
            r"\bBV\b",
            r"\bGV\b",
            r"\bGLV\b",
            r"\bGOV\b",
            r"\bCV\b",
            r"\bBFV\b",
        )
        has_valve_type = any(re.search(pattern, type_text, re.IGNORECASE) for pattern in abbreviation_patterns)
    if not has_valve_type:
        return False

    missing_size_values = {"", "-", "n/a", "na", "none", "unknown"}
    size = str(item.get("size", "") or "").strip()
    if size.casefold() not in missing_size_values:
        return True
    for spec in item.get("specifications", []):
        if spec.get("field") == "size":
            value = str(spec.get("normalized_value", "") or "").strip()
            if value.casefold() not in missing_size_values:
                return True
    for name, value in customer_fields.items():
        if re.sub(r"[^a-z0-9]", "", str(name).casefold()) in {"size", "nps", "nominalsize"}:
            if str(value or "").strip().casefold() not in missing_size_values:
                return True

    return bool(_SIZE_RE.search(description) or _SIZE_RE.search(str(item.get("original_text", "") or "")))


def _parse_rows(rows: list[tuple[Any, ...]], source: str) -> list[dict[str, Any]]:
    header_index = None
    headers: dict[str, int] = {}
    for row_index, row in enumerate(rows[:20]):
        current = {}
        for column_index, value in enumerate(row):
            kind = _header_kind(value)
            if kind and kind not in current:
                current[kind] = column_index
        if len(current) >= 2 and any(key in current for key in ("item", "valve_type", "short", "detailed")):
            header_index, headers = row_index, current
            break
    if header_index is None:
        return []

    items = []
    raw_headers=rows[header_index]
    core_kinds={"item_number","item","short","detailed","quantity","tag_number","valve_type"}
    for row in rows[header_index + 1:]:
        values = [_cell_text(value) for value in row]
        if not any(values):
            continue
        get = lambda key: values[headers[key]] if key in headers and headers[key] < len(values) else ""
        description_parts = [
            get(key) for key in ("item", "valve_type", "short", "detailed")
            if get(key) and not (key == "item" and re.fullmatch(r"\d+", get(key)))
        ]
        description = " | ".join(dict.fromkeys(description_parts))
        if not description or re.fullmatch(r"\d+(?:\.\d+)?", description):
            continue
        quantity_match = re.search(r"\d+", get("quantity"))
        source_fields={}
        for column_index,header in enumerate(raw_headers):
            label=_cell_text(header)
            kind=_header_kind(header)
            if not label or kind in core_kinds and kind!="valve_type" or column_index>=len(values):
                continue
            if values[column_index] or kind=="valve_type":
                source_fields[label]=values[column_index]
        if "item" in headers and not re.fullmatch(r"\d+",get("item")):
            source_fields.setdefault("Valve Type",get("item"))
        items.append({
            "item_number": get("item_number") or (get("item") if re.fullmatch(r"\d+", get("item")) else str(len(items) + 1)),
            "tag_number": get("tag_number"),
            "description": description,
            "original_text": " | ".join(value for value in values if value),
            "quantity": int(quantity_match.group()) if quantity_match else 1,
            "source_page": None,
            "source_sheet": source,
            "customer_fields":source_fields,
            "manually_edited": False,
        })
    return [item for item in items if is_valid_valve_row(item)]


def parse_requirement_spreadsheet(data: bytes, filename: str) -> tuple[list[dict[str, Any]], str]:
    """Return parsed items and a readable source transcript; reject unsupported layouts."""
    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("CSV must be encoded as UTF-8.") from exc
        rows = list(csv.reader(StringIO(text)))
        items = _parse_rows(rows, Path(filename).name)
        transcript = "\n".join(" | ".join(_cell_text(value) for value in row if _cell_text(value)) for row in rows)
    elif suffix == ".xlsx":
        try:
            workbook = load_workbook(BytesIO(data), read_only=True, data_only=True)
        except (OSError, ValueError, BadZipFile, InvalidFileException) as exc:
            raise ValueError(f"Unable to read Excel workbook: {exc}") from exc
        items = []
        transcript_parts = []
        try:
            for sheet in workbook.worksheets:
                rows = list(sheet.iter_rows(values_only=True))
                items.extend(_parse_rows(rows, sheet.title))
                transcript_parts.append(f"--- Sheet: {sheet.title} ---")
                transcript_parts.extend(
                    " | ".join(_cell_text(value) for value in row if _cell_text(value))
                    for row in rows if any(_cell_text(value) for value in row)
                )
        finally:
            workbook.close()
        transcript = "\n".join(transcript_parts)
    else:
        raise ValueError("Supported customer requirement formats are PDF, XLSX, and CSV.")
    if not items:
        raise ValueError("No line items found. Include a header row with item/description and quantity columns.")
    return items, transcript
