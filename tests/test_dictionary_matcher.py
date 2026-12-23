from src.dictionary_matcher import DictionaryMatcher
def test_abbreviations_match_canonical():
    matcher=DictionaryMatcher()
    assert matcher.match("BV, 6 in","valve_types")["canonical"]=="Ball Valve"
    assert matcher.match("ball valve","valve_types")["canonical"]=="Ball Valve"
def test_fuzzy_is_suggestion_only():
    result=DictionaryMatcher().suggestions("ball valv","valve_types")
    assert result and result[0]["confirmed"] is False
def test_unknown_term_no_match():
    assert DictionaryMatcher().match("mystery valve","valve_types") is None
