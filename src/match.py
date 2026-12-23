"""Commodity-code lookup and conservative matching against company datasheets."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

MAPPING_FILE = Path(__file__).resolve().parents[1] / "data" / "database" / "valve_mapping.json"

_DIMENSION_RE = re.compile(
    r"(?<![\w.])(?:(?P<mixed>\d+\s+\d+/\d+)|(?P<simple>\d+/\d+|\d+(?:\.\d+)?))"
)


def load_mapping() -> dict[str, dict[str, Any]]:
    """Load the generated commodity-code map relative to the project root."""
    with MAPPING_FILE.open(encoding="utf-8") as mapping_file:
        mapping = json.load(mapping_file)
    if not isinstance(mapping, dict):
        raise ValueError(f"Expected a commodity-code mapping object in {MAPPING_FILE}")
    return mapping


def _parse_dimension(value: str) -> float | None:
    match = _DIMENSION_RE.search(str(value or ""))
    if not match:
        return None
    raw = match.group("mixed") or match.group("simple")
    try:
        if " " in raw:
            whole, fraction = raw.split(maxsplit=1)
            numerator, denominator = fraction.split("/", maxsplit=1)
            return float(whole) + int(numerator) / int(denominator)
        if "/" in raw:
            numerator, denominator = raw.split("/", maxsplit=1)
            return int(numerator) / int(denominator)
        return float(raw)
    except (ValueError, ZeroDivisionError):
        return None


def parse_size_inches(size_str: str) -> float:
    """Parse dimensions such as ``6 inch``, ``1/2"`` and ``1 1/2 NPS``."""
    return _parse_dimension(size_str) or 0.0


def parse_size_range(range_str: str) -> tuple[float, float]:
    """Parse datasheet ranges including mixed fractions, e.g. ``1/2" TO 1 1/2"``."""
    value = str(range_str or "")
    parts = re.split(r"\bTO\b", value, maxsplit=1, flags=re.IGNORECASE)
    if len(parts) == 2:
        low, high = _parse_dimension(parts[0]), _parse_dimension(parts[1])
        if low is not None and high is not None:
            return low, high

    dimensions = [_parse_dimension(match.group()) for match in _DIMENSION_RE.finditer(value)]
    dimensions = [dimension for dimension in dimensions if dimension is not None]
    if dimensions:
        return dimensions[0], dimensions[-1]
    return 0.0, float("inf")


def _family_terms(value: str) -> set[str]:
    normalized = str(value or "").casefold()
    terms = set()
    if "ball" in normalized or re.search(r"\bbv\b", normalized):
        terms.add("ball")
    if "butterfly" in normalized or re.search(r"\bbfv\b", normalized):
        terms.add("butterfly")
    if "gate" in normalized or re.search(r"\bgv\b", normalized):
        terms.add("gate")
    if "globe" in normalized or re.search(r"\bglv\b|\bgov\b", normalized):
        terms.add("globe")
    if "check" in normalized or re.search(r"\bcv\b", normalized):
        terms.add("check")
    if "idbb" in normalized or "double block" in normalized:
        terms.add("idbb")
    if "monoflange" in normalized or re.search(r"\bmfv\b", normalized):
        terms.add("monoflange")
    return terms


def _class_number(value: str) -> str:
    match = re.search(
        r"(?:ANSI\s*)?(?:CLASS|CL\.?)\s*#?\s*(\d{2,4})|(?<!\d)(\d{2,4})\s*#",
        str(value or ""),
        re.IGNORECASE,
    )
    if match:
        return match.group(1) or match.group(2)
    digits = re.fullmatch(r"\s*(\d{2,4})\s*", str(value or ""))
    return digits.group(1) if digits else ""


def _end_type(value: str) -> str:
    normalized = str(value or "").upper()
    return next((end for end in ("RTJ", "RF", "FF") if re.search(rf"\b{end}\b", normalized)), "")


def _material_signatures(value: str) -> set[str]:
    text = str(value or "").upper()
    signatures = set()
    for match in re.finditer(
        r"\b(?:ASTM\s*)?([A-Z]\s?\d{3,4})\s*(?:GR(?:ADE)?\.?\s*)?([A-Z0-9]+)",
        text,
    ):
        signatures.add(re.sub(r"[^A-Z0-9]", "", match.group(1) + match.group(2)))
    for match in re.finditer(r"\bUNS\s*([A-Z]\d{4,6})\b", text):
        signatures.add(re.sub(r"[^A-Z0-9]", "", match.group(1)))
    return signatures


def _operation_text(value: str) -> str:
    normalized = re.sub(r"[^A-Z]", "", str(value or "").upper())
    normalized = normalized.replace("OPERATOR", "").replace("OPERATED", "")
    if "WORMGEAR" in normalized or normalized == "GEAR":
        return "gear"
    if "HANDWHEEL" in normalized:
        return "handwheel"
    if "LEVER" in normalized:
        return "lever"
    if "SELF" in normalized:
        return "selfoperated"
    return normalized.casefold()


def score_match(row: dict[str, Any], entry: dict[str, Any]) -> int:
    """Score one candidate, rejecting known family or size mismatches."""
    score = 0

    row_families = _family_terms(str(row.get("valve_type", "")))
    entry_families = _family_terms(str(entry.get("valve_family", "")))
    if not row_families or not row_families.intersection(entry_families):
        return 0
    score += 20

    row_size = parse_size_inches(str(row.get("size", "")))
    size_range = str(entry.get("size_range", "") or "")
    if row_size and size_range:
        low, high = parse_size_range(size_range)
        if not low <= row_size <= high:
            return 0
        score += 15

    row_class = _class_number(str(row.get("class", "")))
    entry_class = _class_number(
        f'{entry.get("valve_rating", "")} {entry.get("rating", "")}'
    )
    if row_class and entry_class:
        if row_class == entry_class:
            score += 10

    row_ends = _end_type(str(row.get("ends", "")))
    entry_ends = _end_type(
        f'{entry.get("end_connections", "")} {entry.get("ends", "")}'
    )
    if row_ends and entry_ends:
        if row_ends == entry_ends:
            score += 10

    row_materials = _material_signatures(str(row.get("body", "")))
    entry_materials = _material_signatures(str(entry.get("body_bonnet", "")))
    if row_materials and entry_materials:
        if row_materials.intersection(entry_materials):
            score += 15

    row_bore = str(row.get("bore_type", "")).casefold()
    entry_bore = f'{entry.get("bore", "")} {entry.get("bore_type", "")}'.casefold()
    if row_bore and entry_bore:
        row_is_full = "full" in row_bore or row_bore.strip() == "fp"
        row_is_reduced = "reduced" in row_bore or row_bore.strip() == "rb"
        entry_is_full = "full" in entry_bore or "fp" in entry_bore
        entry_is_reduced = "reduced" in entry_bore or "rb" in entry_bore
        if row_is_full and entry_is_full or row_is_reduced and entry_is_reduced:
            score += 5

    row_operation = _operation_text(str(row.get("operation", "")))
    entry_operation = _operation_text(str(entry.get("operator", "")))
    if row_operation and entry_operation:
        score += 5 if row_operation == entry_operation else 0

    return score


def find_match(
    row: dict[str, Any],
    mapping: dict[str, dict[str, Any]],
    threshold: int = 30,
) -> tuple[dict[str, Any] | None, int]:
    """Return the highest-scoring candidate meeting the supplied threshold."""
    best: dict[str, Any] | None = None
    best_score = 0

    for entry in mapping.values():
        score = score_match(row, entry)
        if score > best_score:
            best_score = score
            best = entry

    if best is not None and best_score >= threshold:
        return best, best_score
    return None, 0


def build_match_query(
    specs: list[dict[str, Any]],
    customer_fields: dict[str, Any] | None = None,
    description: str = "",
) -> dict[str, str]:
    """Build matcher inputs from extracted fields and original customer columns."""
    field_map = {
        "valve_type": "valve_type",
        "size": "size",
        "pressure_class": "class",
        "end_connection": "ends",
        "body_material": "body",
        "bore_type": "bore_type",
        "operation": "operation",
    }
    query: dict[str, str] = {}
    for spec in specs:
        field = spec.get("field", "")
        value = str(spec.get("normalized_value", "") or "").strip()
        if field in field_map and value:
            query[field_map[field]] = value

    customer_field_map = {
        "valvetype": "valve_type",
        "typeofvalve": "valve_type",
        "itemname": "valve_type",
        "productname": "valve_type",
        "size": "size",
        "nps": "size",
        "class": "class",
        "pressureclass": "class",
        "rating": "class",
        "ends": "ends",
        "end": "ends",
        "endconnection": "ends",
        "endconnections": "ends",
        "body": "body",
        "moc": "body",
        "materialofconstruction": "body",
        "bore": "bore_type",
        "boretype": "bore_type",
        "operation": "operation",
        "operator": "operation",
    }
    for name, value in (customer_fields or {}).items():
        key = re.sub(r"[^a-z0-9]", "", str(name).casefold())
        target = customer_field_map.get(key)
        normalized_value = str(value or "").strip()
        if target and normalized_value:
            query.setdefault(target, normalized_value)

    size_source = query.get("size", "")
    size_class = _class_number(size_source)
    if size_class and not _class_number(query.get("class", "")):
        query["class"] = size_class
    size_ends = _end_type(size_source)
    if size_ends:
        query["ends"] = size_ends

    if description:
        text = str(description)
        if "valve_type" not in query:
            family = _family_terms(text)
            preferred = ("ball", "butterfly", "gate", "globe", "check", "idbb", "monoflange")
            valve_type = next((name for name in preferred if name in family), "")
            if valve_type:
                query["valve_type"] = valve_type
        if "size" not in query:
            size = re.search(
                r"(?<![\w.])(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?)\s*(?:\"|″|INCH(?:ES)?\b|NPS\b)",
                text,
                re.IGNORECASE,
            )
            if size:
                query["size"] = size.group()
        if "class" not in query:
            pressure_class = re.search(
                r"(?:ANSI\s*)?(?:CLASS|CL\.?)\s*#?\s*\d{2,4}|\d{2,4}\s*#",
                text,
                re.IGNORECASE,
            )
            if pressure_class:
                query["class"] = pressure_class.group()

    return query


def _mapping_value(entry: dict[str, Any], field: str, keys: list[str]) -> str:
    if field == "bolting":
        bolts = str(entry.get("body___closure_bolts") or entry.get("body_bolts") or "").strip()
        nuts = str(entry.get("body___closure_nuts") or entry.get("body_nuts") or "").strip()
        if bolts and nuts and bolts != "-" and nuts != "-":
            return f"{bolts} / {nuts}"
        if bolts and bolts != "-":
            return bolts

    for key in keys:
        value = str(entry.get(key, "") or "").strip()
        if value and value != "-":
            return value
    return ""


def fill_specs_from_mapping(specs, entry):
    """Fill empty spec fields from mapping. ADDS missing fields to the list."""
    field_map = {
        "ball_disc_material": ["ball"],
        "ball_material": ["ball"],
        "stem_material": ["stem"],
        "seat_retainer": ["seat_retainer", "body_seat"],
        "trim_material": ["trims", "wedge_material"],
        "seat_material": ["seat", "soft_seat"],
        "soft_seat": ["seat", "soft_seat"],
        "seals": ["seal_material", "seals"],
        "packing": ["gland_packing", "packing"],
        "spring": ["spring", "spring_seat_and__antistatic"],
        "bolting": ["body___closure_bolts", "body_bolts"],
        "nace": ["nace", "nace_requirements"],
        "nde": ["ndt_and__hardness_requirement", "ndt_hardness"],
        "design_standard": ["design_code"],
        "construction": ["valve_construction", "valve_construction_type"],
    }

    existing_fields = {s.get("field") for s in specs}

    for rfq_field, mapping_keys in field_map.items():
        # Check if this field already exists in specs
        existing_spec = next((s for s in specs if s.get("field") == rfq_field), None)

        if existing_spec and existing_spec.get("normalized_value"):
            continue  # already has a value, don't overwrite

        # Find value from mapping entry
        val = ""
        for mk in mapping_keys:
            v = entry.get(mk, "")
            if v and v != "-":
                val = v
                break

        if not val:
            continue

        if existing_spec:
            # Field exists but is empty → fill it
            existing_spec["normalized_value"] = val
            existing_spec["method"] = "valve_mapping"
            existing_spec["confidence"] = "direct"
            existing_spec["status"] = "Reference Found"
            existing_spec["source"] = f"valve_mapping.json ({entry.get('commodity_code','')})"
        else:
            # Field doesn't exist → ADD it
            specs.append({
                "field": rfq_field,
                "original_text": "",
                "normalized_value": val,
                "method": "valve_mapping",
                "confidence": "direct",
                "status": "Reference Found",
                "source": f"valve_mapping.json ({entry.get('commodity_code','')})",
                "reference_suggestion": "",
                "reference_source": "",
                "reference_page": None,
                "reviewed": False,
                "accepted": False,
            })

    # Special: bolting = bolts + nuts combined
    bolting_spec = next((s for s in specs if s.get("field") == "bolting"), None)
    if bolting_spec and not bolting_spec.get("normalized_value"):
        bolts = entry.get("body___closure_bolts", "") or entry.get("body_bolts", "")
        nuts = entry.get("body___closure_nuts", "") or entry.get("body_nuts", "")
        if bolts and nuts:
            bolting_spec["normalized_value"] = f"{bolts}/{nuts}"
            bolting_spec["method"] = "valve_mapping"
            bolting_spec["status"] = "Reference Found"
            bolting_spec["source"] = f"valve_mapping.json ({entry.get('commodity_code','')})"
        elif bolts:
            bolting_spec["normalized_value"] = bolts
            bolting_spec["method"] = "valve_mapping"
            bolting_spec["status"] = "Reference Found"   

def fill_from_match(row_dict: dict[str, Any], matched_entry: dict[str, Any]) -> dict[str, Any]:
    """Fill empty fields in a flat quotation row from one mapping entry."""
    field_map = {
        "ball_disc": ["ball"],
        "stem": ["stem"],
        "seat_retainer": ["seat_retainer", "body_seat"],
        "trims": ["trims", "wedge_material", "ball"],
        "soft_seat": ["seat", "soft_seat"],
        "seals": ["seal_material", "seals"],
        "packing": ["gland_packing", "packing"],
        "spring": ["spring", "spring_seat_and__antistatic"],
        "bolting": ["body___closure_bolts", "body_bolts"],
        "nace": ["nace", "nace_requirements"],
        "nde": ["ndt_and__hardness_requirement", "ndt_hardness"],
        "design_std": ["design_code"],
        "design_type": ["valve_construction", "valve_construction_type"],
    }

    for rfq_field, mapping_keys in field_map.items():
        if row_dict.get(rfq_field):
            continue
        value = _mapping_value(matched_entry, rfq_field, mapping_keys)
        if value:
            row_dict[rfq_field] = value
    return row_dict
