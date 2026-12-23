"""Keyword retrieval reports possible matches, never presumed applicability."""
from typing import Any
import re

def search_references(query:str,references:list[dict[str,Any]],limit:int=10)->list[dict[str,Any]]:
    terms=set(re.findall(r"[A-Z0-9]+",query.upper())); results=[]
    for ref in references:
        pages=ref.get("pages",[]) or ([{"page_number":None,"text":ref.get("extracted_text","")}] if ref.get("extracted_text") else [])
        for page in pages:
            content=str(page.get("text","")); overlap=terms & set(re.findall(r"[A-Z0-9]+",content.upper()))
            if overlap:
                results.append({"title":ref.get("title","Untitled reference"),"manufacturer":ref.get("manufacturer",""),
                    "source_url":ref.get("source_url",""),"source_document":ref.get("source_filename",""),
                    "page_number":page.get("page_number"),"matched_terms":sorted(overlap),
                    "excerpt":content[:600],"label":"Possible reference match","applicability_warning":"A keyword match is not confirmation of applicability.","reference_id":ref.get("id","")})
    return sorted(results,key=lambda row:(-len(row["matched_terms"]),row["title"]))[:limit]
