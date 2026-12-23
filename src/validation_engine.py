"""Human-review status and conflict validation."""
from typing import Any

def validate_specifications(specifications:list[dict[str,Any]])->list[dict[str,Any]]:
    rows=[]
    for spec in specifications:
        row=dict(spec)
        if row.get("status")=="Conflicting": pass
        elif row.get("rejected"): row["status"]="Needs Review"
        elif row.get("reference_suggestion") and row.get("normalized_value") and row.get("normalized_value")!=row.get("reference_suggestion"): row["status"]="Conflicting"
        elif row.get("reference_suggestion"): row["status"]="Reference Found"
        elif not row.get("normalized_value"): row["status"]="Missing"
        elif row.get("reviewed") and row.get("accepted"): row["status"]="Customer Provided" if row.get("original_text") else "Reference Found"
        elif not row.get("original_text"): row["status"]="Missing"
        else: row["status"]="Needs Review"
        rows.append(row)
    return rows

def missing_quotation_fields(specifications:list[dict[str,Any]],fields:list[str])->list[str]:
    present={s.get("field") for s in specifications if s.get("normalized_value")}
    return [field for field in fields if field not in present]
