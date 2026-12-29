import json
import os

from dotenv import load_dotenv
from groq import BadRequestError, Groq, RateLimitError

from .lookup import find, suggest
from .state import AgentState

load_dotenv()

# Groq retires models often, so the model can be changed without a code edit.
VISION_MODEL = os.environ.get("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")

PROMPT = (
    "Read this product label. Respond with ONLY a JSON object of this exact shape: "
    '{"active_ingredients": ["..."], "ingredients": ["..."], "readable": true}. '
    "Put anything under 'Active ingredient' or 'Drug Facts' in active_ingredients. "
    "Put the ingredients or inactive ingredients list in ingredients. "
    "Split bracketed lists into separate items, and keep additive codes such as 951 or E171. "
    "Copy only words you can see. If the text is too blurry to read, set readable to false "
    "and do not guess."
)


def _image_type(image_b64):
    return "image/png" if image_b64.startswith("iVBOR") else "image/jpeg"


def _call_vision(image_b64, max_tokens):
    client = Groq(api_key=os.environ["GROQ_API_KEY"])
    response = client.chat.completions.create(
        model=VISION_MODEL,
        reasoning_effort="none",
        response_format={"type": "json_object"},
        max_completion_tokens=max_tokens,
        temperature=0,
        messages=[{
            "role": "user",
            "content": [
                {"type": "text", "text": PROMPT},
                {"type": "image_url", "image_url": {
                    "url": f"data:{_image_type(image_b64)};base64,{image_b64}"}},
            ],
        }],
    )
    return json.loads(response.choices[0].message.content)


def _failed(kind, message):
    return {"raw_ingredients": [], "error_kind": kind, "extraction_error": message}


def _cut_short(error):
    """True when the reply ran out of tokens before the JSON was finished."""
    return isinstance(error, json.JSONDecodeError) or "json_validate_failed" in str(error)


def extract_ingredients(state: AgentState) -> AgentState:
    parsed = None
    for max_tokens in (2048, 4096):
        try:
            parsed = _call_vision(state["image_b64"], max_tokens)
            break
        except RateLimitError:
            return _failed("rate_limit", "The free AI quota is used up for now. Try again in a minute, or paste the ingredients instead.")
        except (BadRequestError, json.JSONDecodeError) as error:
            if not _cut_short(error):
                raise
    if parsed is None:
        return _failed("unreadable", "This ingredient list is too long to read in one go. Try a closer photo, or paste the ingredients.")

    names = (parsed.get("active_ingredients") or []) + (parsed.get("ingredients") or [])
    names = [n.strip() for n in names if isinstance(n, str) and n.strip()]
    if parsed.get("readable") is False or not names:
        return _failed("unreadable", "The label is too blurry to read safely. Try a sharper photo, or paste the ingredients.")
    return {"raw_ingredients": list(dict.fromkeys(names))}


def match_ingredients(state: AgentState) -> AgentState:
    """Exact names, synonyms and codes only."""
    matches, not_found = [], []
    for name in state["raw_ingredients"]:
        entries = find(name, state.get("product_type", "edible"))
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
            "flagged": [], "possible": [], "not_on_list": [],
        }}

    matches = state.get("matches", [])
    not_found = state.get("not_found", [])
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
    return {"report": {
        "status": status,
        "summary": summary,
        "flagged": matches,
        "possible": possible,
        "not_on_list": not_found,
    }}
