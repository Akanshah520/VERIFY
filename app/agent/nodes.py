import os
import re

from dotenv import load_dotenv
from groq import APIStatusError, Groq

from .lookup import find, suggest
from .state import AgentState

load_dotenv()

# Groq retires models often, so the model can be changed without a code edit.
VISION_MODEL = os.environ.get("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")

# Groq can refuse a request for asking for more output than the plan allows per
# minute, even if the answer would be short. A long label needs about 400 tokens.
MAX_OUTPUT_TOKENS = 900

PROMPT = """Read the ingredients on this product label.

First line: write FOOD if it is food or drink, or COSMETIC if it is a skin, hair, \
makeup or medicated product. If the ingredients are too blurry to read, write only \
BLURRY and stop. Never guess a word you can't see.

After that, write one ingredient per line, with nothing else:
- Start with anything under "Active ingredient" or "Drug Facts".
- Then the ingredients or inactive ingredients.
- Put each item from a bracketed list on its own line.
- Keep additive codes such as 951 or E171.
- Stop after the last ingredient. Leave out warnings, directions, nutrition facts, \
allergy notes, addresses and slogans.
- But do include a sweetener named elsewhere, such as "contains aspartame".
- Never fill in codes or names from memory. Leave out any word you can't read."""

PRODUCT_TYPES = {"FOOD": "edible", "COSMETIC": "topical"}


def _call_vision(image_b64):
    """Return the model's text, and whether it was cut off at the token limit."""
    # The app shows the wait itself, so the client must not retry silently.
    client = Groq(api_key=os.environ["GROQ_API_KEY"], max_retries=0)
    response = client.chat.completions.create(
        model=VISION_MODEL,
        reasoning_effort="none",
        max_completion_tokens=MAX_OUTPUT_TOKENS,
        temperature=0,
        messages=[{
            "role": "user",
            "content": [
                {"type": "text", "text": PROMPT},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
            ],
        }],
    )
    choice = response.choices[0]
    return choice.message.content or "", choice.finish_reason == "length"


def _failed(kind, message, retry_after=None):
    return {"raw_ingredients": [], "error_kind": kind, "extraction_error": message, "retry_after": retry_after}


def _limit_reached(error):
    """Turn Groq's refusal into something the user can act on."""
    print("Groq limit:", error)  # shows in the app's logs, with the exact limit
    text = str(error).lower()
    if "per day" in text:
        return _failed("daily_limit", "Today's free photo reads are used up. You can still paste the ingredients.")
    try:
        wait = float(error.response.headers.get("retry-after", 30))
    except ValueError:
        wait = 30.0
    return _failed("rate_limit", "The free photo reader is busy. Try again in a minute.", min(max(wait, 1), 65))


def _parse(text):
    """Split the reply into its first-line label and the ingredient names."""
    lines = [re.sub(r"^\s*(?:[-*\u2022]|\d+[.)]\s)\s*", "", line).strip(" .,") for line in text.splitlines()]
    lines = [re.sub(r"^contains:?\s+", "", line, flags=re.IGNORECASE) for line in lines if line]
    kind = lines[0].upper().strip(":* ") if lines else "BLURRY"
    if kind in (*PRODUCT_TYPES, "BLURRY"):
        lines = lines[1:]
    return kind, list(dict.fromkeys(lines))


# Models sometimes copy the rest of the label too. A Prop 65 warning that mentions
# lead must not make lead an ingredient.
_NOT_INGREDIENTS = re.compile(
    r"\b(warnings?|distributed|manufactured|mfd|mkt|marketed|made in|store in|keep out|"
    r"questions|directions|for external use|ask a doctor|net (?:wt|weight|quantity)|best before|"
    r"calories|per serving|daily value|lic|drug facts|gluten free)\b|www\.|@|\d{3}-\d{3,4}",
    re.IGNORECASE)
_LONGEST_NAME = 90


def _is_ingredient(line):
    return len(line) <= _LONGEST_NAME and not _NOT_INGREDIENTS.search(line)


def _is_counting(names):
    """True when the model lists E500, E501, E502... instead of reading the label."""
    codes = [re.fullmatch(r"(?:e|ins)?\s*(\d{3,4})[a-z]?", n.lower()) for n in names]
    run = 1
    for before, after in zip(codes, codes[1:]):
        run = run + 1 if before and after and int(after[1]) == int(before[1]) + 1 else 1
        if run >= 6:
            return True
    return False


def extract_ingredients(state: AgentState) -> AgentState:
    try:
        text, cut_off = _call_vision(state["image_b64"])
    except APIStatusError as error:
        if error.status_code not in (413, 429):  # Groq uses both for its limits
            raise
        return _limit_reached(error)

    kind, names = _parse(text)
    names = [name for name in names if _is_ingredient(name)]
    if kind == "BLURRY" or not names or _is_counting(names):
        return _failed("unreadable", "The ingredients are too blurry to read safely. Try a sharper, closer photo.")
    if cut_off and len(names) > 1:
        names.pop()  # the last name may be half a word
    return {
        "raw_ingredients": names,
        "extraction_error": None,
        "incomplete": cut_off,
        "product_type": state.get("product_type") or PRODUCT_TYPES.get(kind, "edible"),
    }


def match_ingredients(state: AgentState) -> AgentState:
    """Exact names, synonyms and codes only."""
    matches, not_found = [], []
    for name in state["raw_ingredients"]:
        entries = find(name, state.get("product_type") or "edible")
        matches += [{"ingredient": name, "match": entry} for entry in entries]
        if not entries:
            not_found.append(name)
    return {"matches": matches, "not_found": not_found}


def suggest_matches(state: AgentState) -> AgentState:
    """Look for misread names among the leftovers. The user confirms them."""
    possible = []
    for name in state["not_found"]:
        entry = suggest(name)
        if entry:
            possible.append({"ingredient": name, "match": entry})
    return {"possible": possible}


def write_report(state: AgentState) -> AgentState:
    if state.get("extraction_error"):
        return {"report": {
            "status": "unreadable",
            "summary": state["extraction_error"],
            "error_kind": state["error_kind"],
            "retry_after": state.get("retry_after"),
            "flagged": [], "possible": [], "not_on_list": [],
        }}

    matches = state.get("matches", [])
    not_found = state.get("not_found", [])
    incomplete = state.get("incomplete", False)
    possible = state.get("possible", [])
    listed = len({m["match"]["name"] for m in matches})

    # There is no "safe" status on purpose. A missing name is not a safe one.
    if listed:
        status = "flagged"
        summary = f"{listed} {'substance' if listed == 1 else 'substances'} on this label {'is' if listed == 1 else 'are'} on IARC's cancer-hazard list."
    elif possible:
        status = "check"
        summary = "No exact matches, but some names look close to a listed substance. Please check the spelling."
    else:
        status = "no_match"
        summary = f"None of the {len(not_found)} names matched our list. That doesn't mean the product is safe."
    if incomplete:
        summary += " The label was too long to read fully, so some ingredients are missing."
    return {"report": {
        "status": status,
        "summary": summary,
        "flagged": matches,
        "possible": possible,
        "not_on_list": not_found,
    }}
