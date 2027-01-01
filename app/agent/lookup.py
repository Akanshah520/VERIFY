"""Match ingredient names to the IARC list by name, synonym or additive code.

A match here means the names are the same after tidying. Nothing is guessed, so
"hydrochloric acid" can never match "dichloroacetic acid".
"""
import csv
import difflib
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

# Any wording that includes one of these is the listed substance, such as
# "sulfonated coal tar solution". Keep this short: most names are not like that.
PHRASES = ("coal tar",)

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
CURATED_CSV = DATA_DIR / "iarc_label_agents.csv"  # common label ingredients, with synonyms
FULL_CSV = DATA_DIR / "iarc_full.csv"             # the whole list, written by build_kb.py

GROUP_MEANING = {
    "1": "carcinogenic to humans",
    "2A": "probably carcinogenic to humans",
    "2B": "possibly carcinogenic to humans",
}

_PERCENT = re.compile(r"\d+(?:\.\d+)?\s*%(?:\s*w/w)?")
# Dose and drug-standard marks, as in "Metronidazole IP 400 mg".
_DOSE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|iu)\b")
_STANDARD = re.compile(r"\b(?:i\.?p|b\.?p|u\.?s\.?p|ph\.?\s?eur)\b\.?")
_CODE = re.compile(r"^(?:e|ins)?\s*(\d{3,4}[a-z]?)$")
_COLOUR_INDEX = re.compile(r"^ci\s*(\d{5})$")


def clean(name):
    """'2% Coal-Tar USP' -> 'coal tar'"""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = _PERCENT.sub(" ", text)
    text = _DOSE.sub(" ", _STANDARD.sub(" ", text))
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def _key(cleaned, edible):
    """Give codes one spelling. A bare '951' is an additive only on food."""
    colour = _COLOUR_INDEX.match(cleaned)
    if colour:
        return f"ci{colour.group(1)}"
    code = _CODE.match(cleaned)
    if code:
        if cleaned[0].isdigit() and not edible:
            return None
        return f"e{code.group(1)}"
    return cleaned or None


def name_parts(name):
    """Every name packed into one label entry, longest first.

    'Sweeteners (951, 950)' -> the whole text, 'Sweeteners', '951', '950'
    """
    outside = re.sub(r"[(\[].*?[)\]]", " ", name)
    inside = re.findall(r"[(\[](.*?)[)\]]", name)
    parts = [name, outside, *inside]
    for chunk in (outside, *inside):
        parts += re.split(r"\s*(?:[,;/&\\]|\band\b)\s*", chunk)
    return list(dict.fromkeys(p.strip() for p in parts if p.strip()))


def _entry(row):
    return {
        "name": row["name"],
        "cas_number": row["cas_number"] or None,
        "iarc_group": row["iarc_group"],
        "meaning": GROUP_MEANING[row["iarc_group"]],
        "volume": row.get("volume") or None,
        "context": row.get("context") or None,
    }


@lru_cache(maxsize=1)
def load_index():
    """Map every name and synonym to its IARC entry."""
    index, known_cas = {}, set()
    for path in (CURATED_CSV, FULL_CSV):
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                # The hand-checked file is read first, so its newer groups win.
                if path == FULL_CSV and row["cas_number"] in known_cas:
                    continue
                if row["cas_number"]:
                    known_cas.add(row["cas_number"])
                entry = _entry(row)
                for name in (row["name"], *(row.get("aliases") or "").split("|")):
                    key = _key(clean(name), edible=True)
                    if key:
                        index.setdefault(key, entry)
    return index


def find(name, product_type="edible"):
    """Return the IARC entries named by one label entry. Usually none or one."""
    index = load_index()
    found = {}
    for part in name_parts(name):
        cleaned = clean(part)
        entry = index.get(_key(cleaned, product_type == "edible"))
        if not entry:
            entry = next((index[p] for p in PHRASES if f" {p} " in f" {cleaned} "), None)
        if entry:
            found[entry["name"]] = entry
    return list(found.values())


@lru_cache(maxsize=1)
def _cas_index():
    """Map every CAS number to its entries. A few numbers have more than one."""
    index = {}
    for path in (FULL_CSV, CURATED_CSV):
        newer = {}
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row["cas_number"]:
                    newer.setdefault(row["cas_number"], []).append(_entry(row))
        index.update(newer)  # the hand-checked file is read last, so its groups win
    return index


def find_cas(cas_number):
    """Return the IARC entries with this CAS number, such as '50-00-0'."""
    return list(_cas_index().get(cas_number.strip(), []))


def _looks_like(word, other):
    """True for a misreading. Short words must be equal: MEA and DEA differ."""
    if word == other:
        return True
    if min(len(word), len(other)) < 6:
        return False
    word, other = word.replace("rn", "m"), other.replace("rn", "m")
    return difflib.SequenceMatcher(None, word, other).ratio() >= 0.88


def suggest(name):
    """Return the entry for a likely misreading such as 'aspartarne', or None.

    This is only a hint for the user to check. It is never reported as a match.
    """
    words = clean(name).split()
    for key, entry in load_index().items():
        other = key.split()
        if words and len(words) == len(other) and all(map(_looks_like, words, other)):
            return entry
    return None
