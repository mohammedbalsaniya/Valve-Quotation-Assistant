"""Deterministic field extraction; critical suggestions remain subject to review."""
import re
from typing import Any
from src.dictionary_matcher import DictionaryMatcher
PATTERNS = {
 "size":(r"(?P<v>\d+(?:\s+\d+/\d+|\s*[-/]\s*\d+)?(?:\.\d+)?)\s*[A-Z]{0,2}\s*(?P<u>INCH(?:ES)?|IN\.?|MM|MILLIMETERS?|[\"″])",None),
 "pressure_class":(r"\b(?:CL(?:ASS)?\s*[-:.]?\s*|CLASS\s*)(?P<v>\d{2,4})\b|(?<!\d)(?P<v_alt>\d{2,4})\s*(?:#|LB(?:S)?)(?!\d)","pressure_classes"),
 "body_material":(r"\b(?P<v>(?:ASTM\s*)?[A-Z]\s?\d{3,4}(?:\s*(?:GR\.?|GRADE)\s*)?\s+(?:UNS\s+)?[A-Z0-9]+(?:\s*/\s*[A-Z0-9]+)?)\b","body_materials"),
 "ball_material":(r"\bBALL\s*(?:MATERIAL)?\s*[:=]\s*(?P<v>[^,;|]+)","body_materials"),
 "ball_disc_material":(r"\bBALL\s*/\s*DISC\s*(?:MATERIAL)?\s*[:=]\s*(?P<v>[^,;|]+)","body_materials"),
 "seat_retainer":(r"\bSEAT\s+RETAINER\s*[:=]\s*(?P<v>[^,;|]+)",None),
 "stem_material":(r"\bSTEM\s*(?:MATERIAL)?\s*[:=]\s*(?P<v>[^,;|]+)","body_materials"),
 "soft_seat":(r"\bSOFT\s+SEAT\s*[:=]\s*(?P<v>[^,;|]+)","seat_materials"),
 "seals":(r"\bSEALS?\s*[:=]\s*(?P<v>[^,;|]+)",None),
 "spring":(r"\bSPRING\s*[:=]\s*(?P<v>[^,;|]+)",None),
 "bolting":(r"\bBOLTING\s*[:=]\s*(?P<v>[^,;|]+)","body_materials"),
 "others":(r"\bOTHERS?\s*[:=]\s*(?P<v>[^,;|]+)",None),
 "seat_material":(r"(?<!SOFT )SEAT(?!\s+RETAINER)\s*[:=]?\s*(?P<v>[A-Z][A-Z0-9-]+)","seat_materials"),
 "packing":(r"\bPACKING\s*[:=]?\s*(?P<v>[A-Z][A-Z0-9-]*)","packing_materials"),
 "trim_material":(r"\bTRIM(?:S)?\s*[:=]?\s*(?P<v>.*?)(?=SEAT\s*[:=]|PACKING\s*[:=]|,|;|\||$)","trim_materials"),
 "operation":(r"\b(?P<v>WORM\s+GEAR(?:\s+OPERATOR)?|GEAR(?:\s+OPERATOR)?|PNEUMATIC(?:\s+ACTUATOR)?|ELECTRIC(?:\s+ACTUATOR)?|HANDWHEEL|LEVER|PISTON|MANUAL)\b","operations"),
 "bore_type":(r"\b(?P<v>FP|FULL\s+(?:PORT|BORE)|RB|REP|REDUCED\s+(?:PORT|BORE))\b","bore_types"),
 "construction":(r"\b(?P<v>TRUN(?:NION)?(?:\s+MOUNTED)?|TRUB|TRU|FLB|FLOAT(?:ING)?|TRI[- ]?OFFSET|TRIPLE\s+OFFSET)\b","constructions"),
 "end_connection":(r"\b(?P<v>FLX\s*FL|FLXFL|FL\s*X\s*FL|FLGD|FLG|FF|FL|RF|RTJ|BW|SW|NPT|WAFER|LUG|FLANGED|BUTT\s+WELD(?:ED)?)\b","end_connections"),
 "design_standard":(r"\b(?P<v>API\s*(?:6D|608|609|600|594|602|623|6A)|ASME\s+B16\.34|ISO\s*17292)\b","design_standards"),
 "nace":(r"\b(?P<v>NACE\s+MR0175(?:/ISO\s*15156)?|NACE\s+MR0103|NACE)\b","nace_requirements"),
 "nde":(r"\b(?:(?:NDE|NDT)\s*[:=-]?\s*|100%\s*)(?P<v>RT|UT|PT|MT)\b","nde_requirements")}

def _field(name, original, normalized, method, confidence, source):
    return {"field":name,"original_text":original,"normalized_value":normalized,"method":method,"confidence":confidence,
        "status":"Needs Review","source":source,"reference_suggestion":"","reference_source":"","reference_page":None,
        "reviewed":False,"accepted":False}

def extract_specifications(text: str, source: str = "line 1", matcher: DictionaryMatcher | None = None) -> list[dict[str, Any]]:
    matcher = matcher or DictionaryMatcher(); out=[]
    found = matcher.match(text,"valve_types")
    if found: out.append(_field("valve_type",found["matched_alias"],found["canonical"],found["method"],found["confidence"],source))
    for field,(pattern,dictionary) in PATTERNS.items():
        matches=list(re.finditer(pattern,text,re.I))
        if not matches: continue
        values=[]; originals=[]
        for match in matches:
            raw=(match.groupdict().get("v") or match.groupdict().get("v_alt") or "").strip().rstrip(".")
            originals.append(raw)
            if field == "size":
                unit=match.group("u").strip().lower().replace('"','inch').replace("″","inch")
                unit="mm" if unit.startswith("mm") or unit.startswith("millimeter") else "inch"
                clean_raw=re.sub(r"\s+"," ",raw)
                normalized=f"{clean_raw} {unit}"
            else:
                lookup = re.sub(r"\s+", " ", raw).strip()
                if field == "body_material":
                    lookup = re.sub(r"\bGR(?:ADE)?\.?\s+", "", lookup, flags=re.I)
                    lookup = re.sub(r"\s+", " ", lookup).strip()
                    if re.match(r"^(?!ASTM\b)[AB]\s*\d{3,4}\b", lookup, re.I):
                        lookup = "ASTM " + lookup
                item=matcher.match(lookup,dictionary) if dictionary else None
                normalized=item["canonical"] if item else raw
            if normalized not in values: values.append(normalized)
        conflict=len(values)>1 and field!="end_connection"
        out.append({**_field(field," / ".join(originals)," / ".join(values),"regex+dictionary" if dictionary else "regex",
            "conflict" if conflict else "high",source),"status":"Conflicting" if conflict else "Needs Review"})
    return out

def extract_item_specifications(item: dict[str, Any], matcher: DictionaryMatcher | None = None) -> list[dict[str, Any]]:
    description=item.get("description","")
    customer_fields=item.get("customer_fields",{})
    source_field_aliases={
        "size":"Size",
        "nps":"Size",
        "nominalsize":"Size",
        "moc":"Body Material",
        "body":"Body Material",
        "bodymaterial":"Body Material",
        "materialofconstruction":"Body Material",
        "class":"Class",
        "pressureclass":"Class",
        "rating":"Class",
        "end":"End Connection",
        "ends":"End Connection",
        "endconnection":"End Connection",
        "endconnections":"End Connection",
        "bore":"Bore Type",
        "boretype":"Bore Type",
        "designstd":"Design Standard",
        "designstandard":"Design Standard",
        "operation":"Operation",
        "operator":"Operation",
    }
    technical_source_fields={}
    for source_name,value in customer_fields.items():
        if not value:
            continue
        compact_name=re.sub(r"[^a-z0-9]","",str(source_name).casefold())
        normalized_value=str(value).strip()
        target=source_field_aliases.get(compact_name)
        if not target:
            continue
        if target=="Size" and re.fullmatch(r"\d+(?:\.\d+)?",normalized_value):
            normalized_value += " inch"
        elif target=="Bore Type" and normalized_value.casefold() in {"full","reduced","standard"}:
            normalized_value += " Bore"
        technical_source_fields[str(source_name)]=f"{target}: {normalized_value}"
    if technical_source_fields:
        description += " " + " ".join(technical_source_fields.values())
    source=f'page {item.get("source_page","?")} / item {item.get("item_number","?")}'
    parts=[part.strip() for part in description.split("|") if part.strip()]
    if len(parts)<3:
        return extract_specifications(description,source,matcher)
    primary=extract_specifications(" ".join(parts[:2]),source,matcher)
    primary_fields={spec["field"] for spec in primary}
    detail=extract_specifications(" ".join(parts[2:]),source,matcher)
    supplementary_fields={
        "size","pressure_class","end_connection","body_material","bore_type","construction",
        "seat_material","packing","trim_material","operation","design_standard","nace","nde",
    }
    for spec in detail:
        if spec["field"] in supplementary_fields and spec["field"] not in primary_fields:
            primary.append(spec)
            primary_fields.add(spec["field"])
    return primary

def refresh_item_specifications(item: dict[str, Any], matcher: DictionaryMatcher | None = None) -> list[dict[str, Any]]:
    """Re-extract customer text while preserving explicit human review decisions."""
    existing = item.get("specifications", [])
    existing_by_field = {spec.get("field"): spec for spec in existing}
    refreshed = extract_item_specifications(item, matcher)
    refreshed_fields = {spec.get("field") for spec in refreshed}

    for spec in refreshed:
        previous = existing_by_field.get(spec.get("field"))
        if not previous:
            continue
        if previous.get("reviewed") or previous.get("normalized_value") == spec.get("normalized_value"):
            for key in ("normalized_value", "reviewed", "accepted", "rejected", "reference_suggestion", "reference_source", "reference_page"):
                if key in previous:
                    spec[key] = previous[key]
        elif previous.get("reference_suggestion"):
            for key in ("reference_suggestion", "reference_source", "reference_page", "rejected"):
                if key in previous:
                    spec[key] = previous[key]

    for previous in existing:
        if previous.get("field") in refreshed_fields:
            continue
        if previous.get("method") == "manual" or previous.get("reference_suggestion") or (previous.get("reviewed") and previous.get("accepted")):
            refreshed.append(previous)
    return refreshed
