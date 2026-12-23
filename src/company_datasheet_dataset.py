"""Build and query a local, page-cited dataset from company valve datasheets."""
from __future__ import annotations

import hashlib
import json
import re
import statistics
from pathlib import Path
from typing import Any

import pymupdf as fitz

DATASET_VERSION = 1

SPEC_FIELD_TO_QUOTE_COLUMN = {
    "bore_type": "Bore Type",
    "pressure_class": "Class",
    "construction": "Design Type",
    "seat_material": "Seat Type",
    "end_connection": "Ends",
    "design_standard": "Design Std",
    "body_material": "Body",
    "ball_disc_material": "Ball / Disc",
    "seat_retainer": "Seat Retainer",
    "stem_material": "Stem",
    "trim_material": "Trims",
    "soft_seat": "Soft Seat",
    "seals": "Seals",
    "packing": "Packing",
    "spring": "Spring",
    "bolting": "Bolting",
    "nace": "NACE",
    "nde": "NDE",
    "operation": "Operation",
}

_LABEL_TO_SPEC_FIELD = {
    "BORE": "bore_type",
    "BORETYPE": "bore_type",
    "VALVERATING": "pressure_class",
    "PRESSURECLASS": "pressure_class",
    "VALVECONSTRUCTION": "construction",
    "VALVECONSTRUCTIONTYPE": "construction",
    "BALLMOUNTING": "construction",
    "SEATTYPE": "seat_material",
    "SEATMATERIAL": "seat_material",
    "SEAT": "seat_material",
    "SOFTSEAT": "soft_seat",
    "ENDCONNECTION": "end_connection",
    "ENDCONNECTIONS": "end_connection",
    "DESIGNCODE": "design_standard",
    "DESIGNSTANDARD": "design_standard",
    "BODY": "body_material",
    "BODYMATERIAL": "body_material",
    "BODYBONNET": "body_material",
    "BODYCOVER": "body_material",
    "BALL": "ball_disc_material",
    "BALLMATERIAL": "ball_disc_material",
    "DISC": "ball_disc_material",
    "DISCMATERIAL": "ball_disc_material",
    "DISCDISCSEAT": "ball_disc_material",
    "WEDGEMATERIAL": "ball_disc_material",
    "SEATRETAINER": "seat_retainer",
    "STEM": "stem_material",
    "STEMMATERIAL": "stem_material",
    "TRIM": "trim_material",
    "TRIMS": "trim_material",
    "TRIMMATERIAL": "trim_material",
    "SEALS": "seals",
    "SEAL": "seals",
    "SEALMATERIAL": "seals",
    "PACKING": "packing",
    "GLANDPACKING": "packing",
    "STEMPACKING": "packing",
    "SPRING": "spring",
    "SPRINGSEATANTISTATIC": "spring",
    "BODYCLOSUREBOLTS": "bolting",
    "BODYCLOSURENUTS": "bolting",
    "BOLTING": "bolting",
    "NACEREQUIREMENTS": "nace",
    "NACE": "nace",
    "NDEREQUIREMENT": "nde",
    "NDETESTING": "nde",
    "OPERATOR": "operation",
    "OPERATION": "operation",
}

_FAMILY_PATTERNS = (
    ("Double Block & Bleed", re.compile(r"\b(?:IDBB|DOUBLE BLOCK(?:\s*(?:AND|&)\s*BLEED)?)\b", re.I)),
    ("Dual Plate Check Valve", re.compile(r"\bDUAL\s+PLATE(?:\s+CHECK)?\b", re.I)),
    ("Swing Check Valve", re.compile(r"\bSWING\s+CHECK(?:\s+VALVES?)?\b", re.I)),
    ("Lift Check Valve", re.compile(r"\bLIFT\s+CHECK(?:\s+VALVES?)?\b", re.I)),
    ("Butterfly Valve", re.compile(r"\b(?:BUTTERFLY\s+VALVE|BFV)\b", re.I)),
    ("Ball Valve", re.compile(r"\b(?:BALL\s+VALVES?|BV)\b", re.I)),
    ("Gate Valve", re.compile(r"\b(?:GATE\s+VALVES?|GV)\b", re.I)),
    ("Globe Valve", re.compile(r"\b(?:GLOBE\s+VALVES?|GLV)\b", re.I)),
    ("Check Valve", re.compile(r"\b(?:CHECK\s+VALVES?|CV)\b", re.I)),
)


def _normalized_label(value: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "", value.upper())


def _family_from_text(text: str) -> str:
    upper = text.upper()
    title_match = re.search(
        r"VALVE DATA SHEETS? FOR\s+(.+?)(?:\s+REV(?:ISION)?\s+\d|\s+PROJECT\s+)",
        " ".join(upper.split()),
    )
    source = title_match.group(1) if title_match else upper
    for family, pattern in _FAMILY_PATTERNS:
        if pattern.search(source):
            return family
    return ""


def _family_from_filename(filename: str) -> str:
    for family, pattern in _FAMILY_PATTERNS:
        if pattern.search(filename):
            return family
    if "CAST GATE" in filename.upper() or "FORGED GATE" in filename.upper():
        return "Gate Valve"
    if "GLOBE" in filename.upper():
        return "Globe Valve"
    if "CHECK" in filename.upper():
        return "Check Valve"
    return ""


def _line_groups(words: list[tuple[Any, ...]]) -> list[list[tuple[Any, ...]]]:
    lines: list[list[tuple[Any, ...]]] = []
    for word in words:
        y = (float(word[1]) + float(word[3])) / 2
        line = next(
            (candidate for candidate in lines if abs(candidate[0][5] - y) < 2.8),
            None,
        )
        if line is None:
            lines.append([(word[0], word[1], word[2], word[3], word[4], y)])
        else:
            line.append((word[0], word[1], word[2], word[3], word[4], y))
    return sorted(lines, key=lambda line: min(float(word[1]) for word in line))


def _colon_centers(words: list[tuple[Any, ...]], page_width: float) -> list[float]:
    colon_positions = sorted(float(word[0]) for word in words if word[4].strip() == ":")
    if not colon_positions:
        return []
    tolerance = max(10.0, page_width * 0.025)
    clusters: list[list[float]] = []
    for position in colon_positions:
        if clusters and position - clusters[-1][-1] <= tolerance:
            clusters[-1].append(position)
        else:
            clusters.append([position])
    strongest = sorted(clusters, key=len, reverse=True)[:2]
    if len(strongest) < 2:
        return []
    return sorted(statistics.median(cluster) for cluster in strongest)


def extract_field_rows(page: Any) -> list[dict[str, str]]:
    """Extract same-line label/value pairs from two-column datasheet forms."""
    words = page.get_text("words", sort=True)
    centers = _colon_centers(words, float(page.rect.width))
    if len(centers) != 2:
        return []
    left_colon, right_colon = centers
    middle = (left_colon + right_colon) / 2
    tolerance = max(12.0, float(page.rect.width) * 0.03)
    rows: list[dict[str, str]] = []

    for line in _line_groups(words):
        tokens = sorted(line, key=lambda word: (float(word[1]), float(word[0])))
        colon_x = [
            float(word[0]) for word in tokens
            if word[4].strip() == ":"
        ]
        has_left = any(abs(position - left_colon) <= tolerance for position in colon_x)
        has_right = any(abs(position - right_colon) <= tolerance for position in colon_x)
        if not has_left and not has_right:
            continue

        def joined(start: float, end: float, *, omit_row_numbers: bool = False) -> str:
            return " ".join(
                str(word[4]).strip()
                for word in tokens
                if start <= float(word[0]) < end and str(word[4]).strip() != ":"
                and not (omit_row_numbers and re.fullmatch(r"\d+", str(word[4]).strip()))
            ).strip()

        if has_left:
            label = joined(0, left_colon, omit_row_numbers=True)
            value = joined(left_colon + 0.1, middle)
            if label and value:
                rows.append({"label": label, "value": value})
        if has_right:
            label = joined(middle, right_colon, omit_row_numbers=True)
            value = joined(right_colon + 0.1, float(page.rect.width) + 1)
            if label and value:
                rows.append({"label": label, "value": value})

    for row in rows:
        spec_field = _LABEL_TO_SPEC_FIELD.get(_normalized_label(row["label"]))
        if spec_field:
            row["spec_field"] = spec_field
            row["quote_field"] = SPEC_FIELD_TO_QUOTE_COLUMN[spec_field]
    return rows


def _page_metadata(text: str, physical_page: int) -> dict[str, Any]:
    normalized = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    code = re.search(r"COMMODITY CODE\s*\n\s*([A-Z0-9-]+)", normalized, re.I)
    printed_page = re.search(r"PAGE NO\.?\s*\n\s*(\d+)", normalized, re.I)
    lines = normalized.splitlines()
    revision_value = ""
    for index, line in enumerate(lines):
        if line.upper() != "REV":
            continue
        following = next(
            (candidate for candidate in lines[index + 1:index + 4] if candidate.strip()),
            "",
        )
        if re.fullmatch(r"\d+", following):
            revision_value = following
    return {
        "pdf_page": physical_page,
        "sheet_page": int(printed_page.group(1)) if printed_page else None,
        "commodity_code": code.group(1) if code else "",
        "revision": revision_value,
        "valve_family": _family_from_text(text),
    }


def build_company_datasheet_dataset(directory: str | Path) -> dict[str, Any]:
    """Build a citation-preserving dataset from text-based local company PDFs."""
    root = Path(directory).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Company datasheet folder does not exist: {root}")
    pdf_paths = sorted(
        (path for path in root.iterdir() if path.is_file() and path.suffix.lower() == ".pdf"),
        key=lambda path: path.name.casefold(),
    )
    if not pdf_paths:
        raise ValueError(f"No PDF datasheets found in: {root}")

    documents = []
    for path in pdf_paths:
        content = path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        with fitz.open(stream=content, filetype="pdf") as pdf:
            records = []
            for page_index, page in enumerate(pdf):
                text = page.get_text("text") or ""
                field_rows = extract_field_rows(page)
                if len(field_rows) < 4:
                    continue
                metadata = _page_metadata(text, page_index + 1)
                filename_upper=path.name.upper()
                if "IDBB" in filename_upper:
                    family="Double Block & Bleed"
                elif "DUAL PLATE" in filename_upper:
                    family="Dual Plate Check Valve"
                else:
                    family = metadata["valve_family"] or _family_from_filename(path.name)
                records.append({
                    **metadata,
                    "valve_family": family,
                    "fields": field_rows,
                })
            documents.append({
                "source_filename": path.name,
                "source_sha256": digest,
                "document_number": (
                    re.search(r"AD-3000-M-\d{5}", path.name, re.I).group(0)
                    if re.search(r"AD-3000-M-\d{5}", path.name, re.I)
                    else ""
                ),
                "valve_families": sorted({
                    record["valve_family"] for record in records if record["valve_family"]
                }),
                "page_count": len(pdf),
                "records": records,
            })

    return {
        "schema_version": DATASET_VERSION,
        "documents": documents,
        "record_count": sum(len(document["records"]) for document in documents),
        "field_count": sum(
            len(record["fields"])
            for document in documents
            for record in document["records"]
        ),
    }


def save_company_datasheet_dataset(
    directory: str | Path,
    output_path: str | Path,
) -> dict[str, Any]:
    dataset = build_company_datasheet_dataset(directory)
    destination = Path(output_path).expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(
        json.dumps(dataset, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(destination)
    return dataset


def load_company_datasheet_dataset(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    if not source.is_file():
        return {"schema_version": DATASET_VERSION, "documents": [], "record_count": 0, "field_count": 0}
    try:
        dataset = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise
    if not isinstance(dataset, dict) or dataset.get("schema_version") != DATASET_VERSION:
        raise ValueError(f"Unsupported company datasheet dataset: {source}")
    return dataset


def _family_matches(item_text: str, record_family: str) -> bool:
    item_family = next(
        (family for family, pattern in _FAMILY_PATTERNS if pattern.search(item_text)),
        "",
    )
    if not item_family:
        return False
    if item_family == "Check Valve":
        return record_family in {
            "Check Valve", "Dual Plate Check Valve", "Swing Check Valve", "Lift Check Valve",
        }
    if item_family == "Dual Plate Check Valve":
        return record_family in {"Dual Plate Check Valve", "Check Valve"}
    return item_family == record_family


def _size_number(value: str) -> float | None:
    text = value.upper().replace("NPS", " ").replace("INCHES", " ").replace("INCH", " ")
    text = text.replace('"', " ").replace("″", " ")
    mixed = re.search(r"(?<!\d)(\d+)\s+(\d+)\s*/\s*(\d+)(?!\d)", text)
    if mixed:
        return int(mixed.group(1)) + int(mixed.group(2)) / int(mixed.group(3))
    fraction = re.search(r"(?<!\d)(\d+)\s*/\s*(\d+)(?!\d)", text)
    if fraction:
        return int(fraction.group(1)) / int(fraction.group(2))
    number = re.search(r"(?<!\d)(\d+(?:\.\d+)?)(?!\d)", text)
    return float(number.group(1)) if number else None


def _item_size(item: dict[str, Any], item_text: str) -> float | None:
    for spec in item.get("specifications", []):
        if spec.get("field") == "size":
            size = _size_number(str(spec.get("normalized_value") or spec.get("original_text") or ""))
            if size is not None:
                return size
    fields = item.get("customer_fields", {})
    for name, value in fields.items():
        if _normalized_label(str(name)) in {"SIZE", "NPS", "NOMINALSIZE"}:
            size = _size_number(str(value))
            if size is not None:
                return size
    explicit = re.search(
        r"(?<!\d)(\d+(?:\s+\d+/\d+|\s*/\s*\d+)?(?:\.\d+)?)\s*(?:INCH(?:ES)?|IN\.?|[\"″])",
        item_text,
        re.I,
    )
    return _size_number(explicit.group(1)) if explicit else None


def _item_pressure_class(item: dict[str, Any], item_text: str) -> str:
    for spec in item.get("specifications", []):
        if spec.get("field") == "pressure_class":
            match = re.search(r"\d{2,4}", str(spec.get("normalized_value") or spec.get("original_text") or ""))
            if match:
                return match.group(0)
    match = re.search(
        r"\b(?:CLASS|CL\.?)\s*(\d{2,4})\b|(?<!\d)(\d{2,4})\s*#",
        item_text,
        re.I,
    )
    return next((value for value in match.groups() if value), "") if match else ""


def _record_scope(record: dict[str, Any]) -> tuple[str, str]:
    size_scope = ""
    pressure_scope = ""
    for field in record.get("fields", []):
        label = _normalized_label(str(field.get("label", "")))
        if label in {"SIZERANGE", "SIZEINLETXOUTLETXBLEED", "NOMINALSIZE"}:
            size_scope = str(field.get("value", ""))
        elif label in {"VALVERATING", "PRESSURECLASS"}:
            pressure_scope = str(field.get("value", ""))
    return size_scope, pressure_scope


def _size_scope_matches(size: float, scope: str) -> bool | None:
    if not scope:
        return None
    numbers = [_size_number(match.group(0)) for match in re.finditer(r"\d+(?:\.\d+)?(?:\s+\d+/\d+|\s*/\s*\d+)?", scope)]
    numbers = [number for number in numbers if number is not None]
    if not numbers:
        return None
    if re.search(r"\bTO\b|[-–—]", scope, re.I) and len(numbers) >= 2:
        lower, upper = sorted((numbers[0], numbers[1]))
        return lower <= size <= upper
    return any(abs(size - number) < 0.001 for number in numbers)


def search_company_datasheet_candidates(
    item: dict[str, Any],
    dataset: dict[str, Any],
    spec_field: str,
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Find field candidates by valve family while preserving exact source citations."""
    quote_field = SPEC_FIELD_TO_QUOTE_COLUMN.get(spec_field)
    if not quote_field:
        return []
    source_fields = item.get("customer_fields", {})
    spec_text = " ".join(
        str(value or "")
        for spec in item.get("specifications", [])
        for value in (spec.get("original_text", ""), spec.get("normalized_value", ""))
    )
    item_text = " ".join([
        str(item.get("description", "")),
        spec_text,
        " ".join(f"{key} {value}" for key, value in source_fields.items()),
    ])
    item_size = _item_size(item, item_text)
    item_class = _item_pressure_class(item, item_text)
    generic_terms = {
        "THE", "VALVE", "VALVES", "TYPE", "SIZE", "CLASS", "DESIGN", "END",
        "CONNECTION", "CONNECTIONS", "FULL", "BORE", "STANDARD", "NPS", "INCH",
        "INCHES", "ANSI", "ASME", "ASTM", "API", "WITH", "AND", "FROM", "FOR",
        "CL", "NO", "YES",
    }
    query_terms = set(re.findall(r"[A-Z0-9]+", item_text.upper())) - generic_terms
    results = []
    for document in dataset.get("documents", []):
        for record in document.get("records", []):
            if not _family_matches(item_text, str(record.get("valve_family", ""))):
                continue
            size_scope, pressure_scope = _record_scope(record)
            size_match = _size_scope_matches(item_size, size_scope) if item_size is not None else None
            class_match = (
                bool(re.search(rf"(?<!\d){re.escape(item_class)}(?!\d)", pressure_scope))
                if item_class and pressure_scope
                else None
            )
            match_score = 10
            if size_match is True:
                match_score += 4
            elif size_match is False:
                match_score -= 2
            if class_match is True:
                match_score += 3
            elif class_match is False:
                match_score -= 2
            record_terms = set(re.findall(
                r"[A-Z0-9]+",
                " ".join(
                    f'{field.get("label", "")} {field.get("value", "")}'
                    for field in record.get("fields", [])
                ).upper(),
            )) - generic_terms
            match_score += min(8, len(query_terms & record_terms))
            for field in record.get("fields", []):
                if field.get("spec_field") != spec_field:
                    continue
                value = str(field.get("value", "")).strip()
                if not value or value in {"-", "—", "–", "Deleted"}:
                    continue
                results.append({
                    **field,
                    "source_filename": document.get("source_filename", ""),
                    "document_number": document.get("document_number", ""),
                    "pdf_page": record.get("pdf_page"),
                    "sheet_page": record.get("sheet_page"),
                    "revision": record.get("revision", ""),
                    "commodity_code": record.get("commodity_code", ""),
                    "valve_family": record.get("valve_family", ""),
                    "quote_field": quote_field,
                    "size_scope": size_scope,
                    "pressure_scope": pressure_scope,
                    "match_score": match_score,
                })
    deduplicated = []
    seen = set()
    for result in results:
        key = (
            result["value"].casefold(),
            result["source_filename"],
            result["pdf_page"],
            result["commodity_code"],
        )
        if key not in seen:
            seen.add(key)
            deduplicated.append(result)
    return sorted(
        deduplicated,
        key=lambda result: (
            -int(result["match_score"]),
            result["source_filename"].casefold(),
            result["pdf_page"] or 0,
        ),
    )[:limit]
