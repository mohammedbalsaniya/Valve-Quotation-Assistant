"""Exact dictionary matching and unconfirmed fuzzy suggestions."""
import json, logging
from pathlib import Path
from typing import Any
from rapidfuzz import fuzz, process
from src.text_normalizer import normalize_text, search_key
logger = logging.getLogger(__name__)

class DictionaryMatcher:
    def __init__(self, dictionaries_dir: str | Path | None = None):
        self.dictionaries_dir = Path(dictionaries_dir or Path(__file__).resolve().parents[1] / "data/dictionaries")
        self._dictionaries: dict[str, dict[str, Any]] = {}
    def load(self, name: str) -> dict[str, Any]:
        if name not in self._dictionaries:
            path = self.dictionaries_dir / f"{name}.json"
            try:
                self._dictionaries[name] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            except (OSError, json.JSONDecodeError):
                logger.exception("Unable to load dictionary %s", path)
                raise
        return self._dictionaries[name]
    def match(self, text: str, dictionary_name: str) -> dict[str, Any] | None:
        haystack = f" {search_key(text)} "
        choices = []
        for key, entry in self.load(dictionary_name).items():
            canonical = str(entry.get("canonical", key))
            for alias in [canonical, *entry.get("aliases", [])]:
                normalized = search_key(str(alias))
                if normalized:
                    choices.append((normalized, canonical, str(alias)))
        matches = [(key, canonical, alias) for key, canonical, alias in choices if f" {key} " in haystack]
        if not matches:
            return None
        key, canonical, alias = sorted(matches, key=lambda match: (-len(match[0]), match[0]))[0]
        return {"canonical": canonical, "matched_alias": alias, "method": "dictionary_exact", "confidence": "high"}
    def suggestions(self, text: str, dictionary_name: str, limit: int = 3, threshold: int = 80) -> list[dict[str, Any]]:
        candidates = {}
        for key, entry in self.load(dictionary_name).items():
            canonical = str(entry.get("canonical", key))
            for alias in [canonical, *entry.get("aliases", [])]:
                candidates[search_key(str(alias))] = (canonical, normalize_text(str(alias)))
        found = process.extract(search_key(text), list(candidates), scorer=fuzz.token_set_ratio, limit=limit)
        return [{"canonical": candidates[alias][0], "matched_alias": candidates[alias][1], "score": score,
                 "status": "Needs Review", "confirmed": False} for alias, score, _ in found if score >= threshold]
