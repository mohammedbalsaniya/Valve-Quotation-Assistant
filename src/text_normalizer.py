"""Conservative text normalization for industrial valve requirements."""
import re, unicodedata

def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text or "")).strip()

def search_key(text: str) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", normalize_text(text).upper()).strip()
