import pytest

from app.agent import lookup
from app.agent.lookup import find, suggest


def names(text, product_type="edible"):
    return [e["name"] for e in find(text, product_type)]


@pytest.mark.parametrize("text, expected", [
    ("Talc", "Talc"),
    ("Alcohol", "Ethanol"),
    ("Cocamide DEA", "Coconut oil diethanolamine condensate"),
    ("2.9% Solubilized Coal Tar Extract", "Coal tar"),
    ("TITANIUM DIOXIDE (CI 77891)", "Titanium dioxide"),
    ("TITANIUM DIOXIDE / DIOXYDE DE TITANE 13.7%", "Titanium dioxide"),
    ("Sweeteners (951, 950)", "Aspartame"),
    ("INS 951", "Aspartame"),
    ("aspartaam", "Aspartame"),
])
def test_listed_names_match(text, expected):
    assert names(text) == [expected]


@pytest.mark.parametrize("text", [
    "hydrochloric acid",      # v1 matched this to dichloroacetic acid
    "Cocamide MEA",           # not cocamide DEA
    "Benzyl Alcohol",         # not ethanol
    "Cetearyl Alcohol",
    "Carrageenan",            # only degraded carrageenan is listed
    "Silica",                 # only crystalline silica dust is listed
    "Benzophenone-3",
    "TEA-Lauryl Sulfate",
    "BHT",
    "",
])
def test_similar_names_do_not_match(text):
    assert names(text) == []


def test_bare_numbers_are_codes_only_on_food():
    assert names("171", "edible") == ["Titanium dioxide"]
    assert names("171", "topical") == []


def test_misread_name_is_only_a_suggestion():
    assert names("aspartarne") == []
    assert suggest("aspartarne")["name"] == "Aspartame"


@pytest.mark.parametrize("text", ["hydrochloric acid", "Cocamide MEA", "water", "Benzyl Alcohol", "Sodium Citrate"])
def test_different_ingredients_are_not_suggested(text):
    assert suggest(text) is None


def test_any_coal_tar_wording_matches():
    assert names("Sulfated Coal Tar Extract 2.5%", "topical") == ["Coal tar"]
    assert names("charcoal target", "topical") == []


@pytest.mark.parametrize("text", ["Metronidazole IP", "Metronidazole I.P. 400 mg", "Metronidazole B.P.", "Metronidazole USP 5 mg"])
def test_drug_standards_and_doses_are_ignored(text):
    assert names(text, "topical") == ["Metronidazole"]


def test_missing_data_is_an_error_and_not_an_all_clear(monkeypatch, tmp_path):
    monkeypatch.setattr(lookup, "FULL_CSV", tmp_path / "missing.csv")
    with pytest.raises(FileNotFoundError):
        lookup.load_index.__wrapped__()
