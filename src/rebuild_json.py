# src/build_dataset.py
# Run: python3 src/build_dataset.py
# Reads JSON files, uses content-based matching for gate/globe pages
import json, re, time
from pathlib import Path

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
    return label.lower().strip().replace(" ","_").replace("/","_").replace("&","and_").replace("(","").replace(")","").replace(".","").replace(",","")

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
    "FLUID COMPOSITION (MOL%)","PROJECT SPECIFIC DATA TO BE",
]

def is_header_line(s):
    """Lines that are page headers/footers, not spec values."""
    if not s or len(s) < 2: return True
    if re.match(r'^\d+$', s): return True
    if re.match(r'^\d+ of \d+$', s): return True
    if "Docusign" in s: return True
    if "THIS DOCUMENT IS PROPERTY" in s: return True
    if re.match(r'^(LOWER ZAKUM|AL OMAIRAH|COMPANY PROJECT|CONTRACTOR PROJECT|COMPANY DOC|CONTRACTOR DOC|Rev\.\s*\d+|Page \d+)', s): return True
    if s in ("DOCUMENT","PROJECT","AREA","GENERAL","PAGE NO.","REV","DOCUMENT NO."): return True
    if "14001-10222" in s or "10780" in s or "1000780" in s: return True
    if re.match(r'^\d+\s*$', s): return True
    if s in ("1","2","3","4","5","6","7","8","9","10","11","12","13","14","15","16","17","18","19","20","21","22","23","24","25","26","27","28","29","30","31","32"): return True
    if re.match(r'^[A-G]$', s): return True
    if "DEVELOPMENT PLAN" in s: return True
    if "TOPSIDE FACILITIES" in s: return True
    return False

def is_label_line(s):
    u = s.upper().strip()
    for k in KNOWN:
        if u == k.upper():
            return True
    return False

def classify_value(val):
    """
    Classify a value line by its content → return the field key it belongs to.
    Returns None if unclassifiable.
    """
    v = val.strip()
    vu = v.upper()

    # ── Materials (ASTM/UNS patterns) ──
    if re.search(r'ASTM\s*A352\s*GR?\s*\.\?\s*LCC', vu):
        return "body_bonnet"
    if re.search(r'ASTM\s*A216\s*GR?\s*\.\?\s*WCB', vu):
        return "body_bonnet"
    if re.search(r'ASTM\s*A351\s*CF8M', vu) and "STELLITE" in vu and "BUSHING" not in vu:
        return "wedge_material"
    if re.search(r'ASTM\s*A494\s*CU5MCUC', vu) and "STELLITE" in vu and "BUSHING" not in vu:
        return "wedge_material"
    if re.search(r'INCONEL\s*825\s*\+\s*STELLITE', vu) and "BUSHING" not in vu:
        return "wedge_material"
    if re.search(r'ASTM\s*A351\s*CF8M', vu) and "STELLITE" in vu and "BUSHING" not in vu:
        return "wedge_material"
    if "BUSHING" in vu:
        return "back_seat"
    if re.search(r'ASTM\s*A182\s*GR?\s*\.\?\s*F316\s*\+\s*STELLITE', vu) or re.search(r'ASTM\s*A182\s*GR?\s*\.\?\s*F53\s*\+\s*STELLITE', vu):
        return "body_seat"
    if re.search(r'FORGED.*ANTI\s*BLOW', vu) or re.search(r'ANTI\s*BLOW.*FORGED', vu):
        return "stem"
    if re.search(r'ASTM\s*A320', vu) or re.search(r'ASTM\s*A193', vu):
        return "body___closure_bolts"
    if re.search(r'^A194\s*GR', vu) or re.search(r'ASTM\s*A194', vu):
        return "body___closure_nuts"
    if re.search(r'ASTM\s*A351\s*CF8M', vu) and "STELLITE" not in vu:
        return "body_bonnet"
    if re.search(r'ASTM\s*A216\s*GR?\s*\.\?\s*WCB', vu) and "CLAD" not in vu:
        return "body_bonnet"
    if re.search(r'ASTM\s*A494\s*CU5MCUC', vu) and "STELLITE" not in vu:
        return "body_bonnet"

    # ── Packing / Seals ──
    if "FLEXIBLE GRAPHITE" in vu:
        return "gland_packing"
    if "FIRE SAFE" in vu and "SPW" in vu:
        return "bonnet_gasket"
    if "FIRE SAFE AND FIRE TYPE" in vu:
        return "fire_safe_requirements_typ"
    if "VENDOR TO SPECIFY" in vu:
        return "gland"

    # ── Connections / Dimensions ──
    if re.search(r'FLANGED.*RF', vu) or re.search(r'FLANGED.*RTJ', vu) or re.search(r'FLANGED.*FF', vu):
        return "end_connections"
    if "ASME B16.10" in vu:
        return "face_to_face_dimension"
    if "ASME B16.34" in vu and "API" not in vu:
        return "design_pressure"
    if re.search(r'CONCENTRIC\s*(SMOOTH|SERRATED)\s*FINISH', vu):
        return "flange_face_finish"
    if re.search(r'^(STANDARD|FULL|REDUCED)\s*BORE', vu):
        return "bore_type"

    # ── Standards ──
    if re.search(r'API\s*600', vu) or re.search(r'API\s*6D', vu) or re.search(r'API\s*609', vu) or re.search(r'API\s*603', vu):
        if "ASME B16.34" in vu:
            return "design_code"
        return "design_code"
    if re.search(r'AS\s*PER\s*API\s*598', vu):
        return "testing_code"
    if re.search(r'AS\s*PER\s*AD-3000', vu) and "AGES" not in vu and "MSS" not in vu:
        return "other_supplementary_tests"

    # ── Size / Rating ──
    if re.search(r'^NPS\s*\d+', vu):
        return "size_range"
    if re.search(r'ANSI\s*CLASS\s*\d+', vu):
        return "valve_rating"

    # ── Temperature ──
    if re.match(r'^-?\d+/\d+\s*deg\s*C', vu, re.IGNORECASE):
        return "design_temp"

    # ── Operator ──
    if "HAND WHEEL" in vu or "HANDWHEEL" in vu:
        return "operator"
    if vu.strip() == "GEAR" or "GEAR OPERATED" in vu:
        return "operator"
    if vu.strip() == "LEVER":
        return "operator"

    # ── Construction ──
    if "OS &Y" in vu or "OS&Y" in vu or "SPLIT BODY" in vu or "BOLTED BONNET" in vu:
        return "valve_construction"
    if re.search(r'^(FLEXIBLE|SOLID|PARALLEL)\s*WEDGE', vu):
        return "wedge_design"

    # ── Service / Fluid ──
    if re.search(r'(FUEL GAS|DIESEL|NITROGEN|GLYCOL|INSTRUMENT AIR|FLARE GAS|PROCESS GAS|OPEN DRAIN|VENT)', vu):
        return "fluid_handled___service"
    if vu.strip() == "ABOVEGROUND":
        return "location"

    # ── Marking / Painting ──
    if "MSS-SP-25" in vu:
        return "marking"
    if re.match(r'^AD-3000-D-10004', vu):
        return "painting___coating"

    # ── Criticality ──
    if re.search(r'^CR[12]\s*/', vu):
        return "criticality_rating___inspection_certification"

    # ── Fugitive Emission ──
    if "ISO 15848" in vu:
        return "fugitive_emission_requirement"
    if vu.strip() == "N/A":
        return "fugitive_emission_requirement"

    # ── NDE / Inspection ──
    if re.search(r'^\d\.\d\s*-', vu):
        return "inspection_certification"
    if "AGES-SP-13-002" in vu and "CR" not in vu:
        return "ndt_and__hardness_requirement"

    # ── Insulation / CA ──
    if re.search(r'^(NO|YES)\s*/\s*\d+\s*MM', vu, re.IGNORECASE):
        return "insulation___thickness"
    if re.match(r'^\d{1,2}$', vu):
        return "corrosion_allowancemm"

    # ── Locking / Lifting / Support ──
    if "LOCKING" in vu:
        return "locking_device"
    if re.search(r'REQUIRED FOR VALVE WEIGH?ING', vu):
        return "lifting_lugs"

    # ── Drain / Bypass ──
    if vu.strip() in ("YES","NO","N/A"):
        return None  # ambiguous — skip

    return None

def extract_detail_gate_globe(text):
    """
    Content-based extraction for gate/globe pages.
    1. Collect all non-label, non-header lines as "values"
    2. Classify each value by content → assign to field
    """
    text = re.sub(r'Docusign Envelope ID:.*', '', text)
    lines = [l.strip() for l in text.split('\n')]

    # Collect value lines (not labels, not headers)
    values = []
    for line in lines:
        if not line: continue
        if is_label_line(line): continue
        if is_header_line(line): continue
        if len(line) < 2: continue
        values.append(line)

    # Classify each value
    spec = {}
    for val in values:
        field = classify_value(val)
        if field and field not in spec:
            spec[field] = val

    return spec

def extract_detail_ball(text):
    """
    Label:Value extraction for ball valve pages (works perfectly).
    """
    text = re.sub(r'Docusign Envelope ID:.*', '', text)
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
                # INDEX PAGE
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
                # DETAIL PAGE
                cc = ccs[0]
                spec = {"detail_page": p["page_number"]}

                # Ball valve pages use "LABEL : VALUE" format
                if "BALL" in family or "SPRING (SEAT & ANTISTATIC)" in t:
                    spec.update(extract_detail_ball(t))
                else:
                    # Gate/globe: content-based matching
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