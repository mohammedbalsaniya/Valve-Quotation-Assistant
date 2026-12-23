# src/build_dataset.py
# Run: python src/build_dataset.py
import json, re, time
from pathlib import Path

try:
    from .rebuild_json import classify_value
except ImportError:
    from rebuild_json import classify_value

REF = Path("data/database/local_company_references")
OUT = Path("data/database/valve_mapping.json")

def clean_family(title):
    t = title.upper()
    if "BALL" in t: return "Ball Valve"
    if "GATE" in t and "GLOBE" in t: return "Gate/Globe/Check Valve"
    if "GATE" in t: return "Gate Valve"
    if "GLOBE" in t: return "Globe Valve"
    if "CHECK" in t: return "Check Valve"
    if "BUTTERFLY" in t: return "Butterfly Valve"
    if "IDBB" in t: return "Double Block & Bleed"
    if "DUAL PLATE" in t: return "Dual Plate Check Valve"
    return "Unknown"

def key(label):
    return label.lower().replace(" ","_").replace("/","_").replace("&","and_").replace("(","").replace(")","").replace(".","")

KNOWN = [
    "BODY/BONNET","WEDGE MATERIAL","BODY SEAT","BACK SEAT","STEM","GLAND",
    "GLAND PACKING","LANTERN RING","BONNET GASKET",
    "BODY / CLOSURE BOLTS","BODY / CLOSURE NUTS",
    "DESIGN PRESSURE","DESIGN TEMPERATURE RANGE","SIZE RANGE","VALVE RATING",
    "OPERATOR","INSULATION / THICKNESS","CORROSION ALLOWANCE(mm)",
    "FLUID HANDLED / SERVICE","MARKING","ADDITIONAL REQUIREMENT",
    "LOCATION","BY PASS REQUIREMENT","DRAIN / VENT CONNECTION",
    "LOCKING DEVICE","LIFTING LUGS","SUPPORT (LEGS / SADDLE)","PAINTING / COATING",
    "CRITICALITY RATING / INSPECTION CERTIFICATION","FIRE SAFE REQUIREMENTS (TYP.)",
    "END CONNECTIONS","FACE TO FACE DIMENSION","FLANGE FACE FINISH",
    "BORE TYPE","VALVE CONSTRUCTION","WEDGE DESIGN",
    "NACE REQUIREMENTS","LETHAL","TESTING CODE",
    "SEAT LEAKAGE RATE","OTHER SUPPLEMENTARY TESTS",
    "FUGITIVE EMISSION REQUIREMENT","DESIGN CODE",
    "COMMODITY CODE","PIPE CLASS",
    "BALL","SEAT","TRUNNION","BEARING","SPRING (SEAT & ANTISTATIC)",
    "SEAL MATERIAL","BALL MOUNTING","SEAT RING","WELD OVERLAY",
    "BODY / STEM GASKETS","ANTI-STATIC DEVICE","MANDATORY PRESSURE TEST",
    "CRYOGENIC SERVICE","EXTENDED BONNET","SEAT SEALANT INJECTION",
    "STEM SEALENT INJECTION",
    "NDT & HARDNESS REQUIREMENT","INSPECTION CERTIFICATION",
    "GENERAL SPECIFICATION","MATERIAL SPECIFICATION",
    "TESTING, INSPECTION AND MISCELLANEOUS REQUIREMENTS",
]

SECTION_HEADERS = {
    "GENERAL SPECIFICATION",
    "MATERIAL SPECIFICATION",
    "TESTING",
    "TESTING, INSPECTION AND MISCELLANEOUS REQUIREMENTS",
}
LABELS_BY_TEXT = {label.upper(): label for label in KNOWN}


def is_header_line(line):
    if not line or re.fullmatch(r"\d+(?:\s+of\s+\d+)?", line, re.IGNORECASE):
        return True
    if re.match(r"^(DOCUMENT|PROJECT|AREA|PAGE NO\.|REV|DOCUMENT NO\.)$", line, re.IGNORECASE):
        return True
    if re.match(r"^(LOWER ZAKUM|AL OMAIRAH|COMPANY PROJECT|CONTRACTOR PROJECT|COMPANY DOC|CONTRACTOR DOC|REV\.?\s*\d+|PAGE \d+)", line, re.IGNORECASE):
        return True
    return "DOCUSIGN ENVELOPE ID:" in line.upper()


def is_consistent_pair(label, value):
    classified_field = classify_gate_globe_value(value)
    if not classified_field:
        return True

    expected_field = key(label)
    normalized_expected = re.sub(r"_+", "_", expected_field)
    normalized_classified = re.sub(r"_+", "_", classified_field)
    if normalized_expected == normalized_classified:
        return True
    if expected_field == "design_temperature_range" and classified_field == "design_temp":
        return True
    if (
        expected_field == "seat_leakage_rate"
        and "AS PER API 598" in value.upper()
        and "10.14" in value.upper()
    ):
        return True
    if (
        expected_field == "other_supplementary_tests"
        and "API 598" in value.upper()
        and "AD-3000-M-20100" in value.upper()
    ):
        return True
    return False


def classify_gate_globe_value(value):
    classified_field = classify_value(value)
    if classified_field:
        return classified_field

    upper_value = value.upper()
    if re.search(r"\bASTM\s*A105N\b", upper_value):
        return "body_bonnet"
    if re.search(r"\bASTM\s*A352\s*GR\.?\s*LCC\b", upper_value):
        return "body_bonnet"
    if "RENEWABLE" in upper_value:
        return "seat"
    if "ANTI BLOW" in upper_value and ("ASTM A182" in upper_value or "FORGED" in upper_value):
        return "stem"
    return None


def extract_detail_gate_globe(text):
    """Use positional pairing for aligned blocks and content matching otherwise."""
    lines = [line.strip() for line in re.sub(r"Docusign Envelope ID:.*", "", text).splitlines()]
    spec = {}
    i = 0

    while i < len(lines):
        current = lines[i].upper()
        if current in SECTION_HEADERS or current not in LABELS_BY_TEXT:
            i += 1
            continue

        labels = []
        while i < len(lines):
            current = lines[i].upper()
            label = LABELS_BY_TEXT.get(current)
            if label:
                labels.append(label)
                i += 1
            elif current in SECTION_HEADERS:
                break
            elif not lines[i] or is_header_line(lines[i]):
                i += 1
            else:
                break

        values = []
        while i < len(lines):
            current = lines[i].upper()
            if current in SECTION_HEADERS or current in LABELS_BY_TEXT:
                break
            if lines[i] and not is_header_line(lines[i]):
                values.append(lines[i])
            i += 1

        if (
            labels
            and len(labels) == len(values)
            and all(is_consistent_pair(label, value) for label, value in zip(labels, values))
        ):
            for label, value in zip(labels, values):
                value = value.strip()
                if value and value != "-" and len(value) < 300:
                    spec[key(label)] = value

    has_back_seat = any(line.upper() == "BACK SEAT" for line in lines)
    for line in lines:
        normalized = line.upper()
        if not line or normalized in SECTION_HEADERS or normalized in LABELS_BY_TEXT:
            continue
        if is_header_line(line) or len(line) >= 300:
            continue

        if (
            re.search(r"\bASTM\s*A182\s*(?:GR\.?\s*)?F316\b", normalized)
            and "STELLITE" in normalized
            and "BUSHING" not in normalized
            and "RENEWABLE" not in normalized
        ):
            if "wedge_material" not in spec:
                spec["wedge_material"] = line
            elif "body_seat" not in spec:
                spec["body_seat"] = line
            elif has_back_seat and "back_seat" not in spec:
                spec["back_seat"] = line

        classified_field = classify_gate_globe_value(line)
        if classified_field:
            spec.setdefault(classified_field, line)

        upper_line = line.upper()
        if "AS PER API 598" in upper_line and "10.14" in upper_line:
            spec.setdefault("seat_leakage_rate", line)
        elif "API 598" in upper_line and "AD-3000-M-20100" in upper_line:
            spec.setdefault("other_supplementary_tests", line)

    return spec


def extract_detail_ball(text):
    """Extract ball-valve pages using their existing label:value format."""
    text = re.sub(r"Docusign Envelope ID:.*", "", text)
    spec = {}
    for m in re.finditer(r'^([A-Z][A-Z /&()]{3,}?)\s*:\s*\n?\s*([^\n]+)', text, re.MULTILINE):
        label = m.group(1).strip()
        val = m.group(2).strip()
        k = key(label)
        if k not in spec and val and val != "-" and len(val) < 300:
            spec[k] = val

    return spec

def build():
    mapping = {}
    for f in sorted(REF.glob("*.json")):
        data = json.load(open(f))
        doc = re.match(r'(AD-\d+-[A-Z]-\d+)', f.name).group(1)
        family = clean_family(data.get("title",""))
        print(f"\n{f.name} | {doc} | {len(data['pages'])} pages")

        index_rows, detail = {}, {}

        for p in data["pages"]:
            t = p["text"]
            ccs = re.findall(r'HV[A-Z0-9]{10,}', t)

            if len(ccs) >= 3:
                for cc in ccs:
                    idx = t.find(cc)
                    after = t[idx:idx+400]
                    size = re.search(r'(\d+/\d+"\s*TO\s*\d+\s*\d+/\d+"|\d+"\s*TO\s*\d+"|\d+")', after)
                    rating = re.search(r'(ANSI CLASS\s*\d+|\d+#)', after)
                    pc = re.findall(r'([A-Z]{2}\d[A-Z0-9]*-[A-Z]{2})', t[max(0,idx-200):idx])
                    index_rows[cc] = {
                        "pipe_class": pc[-1] if pc else "",
                        "size_range": re.sub(r'\s+',' ',size.group(1)) if size else "",
                        "rating": rating.group(1) if rating else "",
                        "index_page": p["page_number"],
                    }

            elif len(ccs) == 1 and ("BODY / BONNET" in t or "BODY/BONNET" in t or "MATERIAL SPECIFICATION" in t):
                cc = ccs[0]
                spec = {"detail_page": p["page_number"]}
                if "BALL" in family:
                    spec.update(extract_detail_ball(t))
                else:
                    spec.update(extract_detail_gate_globe(t))
                detail[cc] = spec

        for cc, idx in index_rows.items():
            entry = {"commodity_code": cc, "document": doc, "valve_family": family, **idx}
            if cc in detail:
                for k, v in detail[cc].items():
                    if k not in entry:
                        entry[k] = v
            mapping[cc] = entry

        for cc in detail:
            if cc not in mapping:
                mapping[cc] = {"commodity_code": cc, "document": doc, "valve_family": family, **detail[cc]}

        print(f"  → {len(index_rows)} index, {len(detail)} detail")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    json.dump(mapping, open(OUT,"w"), indent=2)
    print(f"\n✅ {len(mapping)} entries → {OUT}")

if __name__ == "__main__":
    t0 = time.time()
    build()
    print(f"Time: {time.time()-t0:.0f}s")   