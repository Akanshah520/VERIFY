from typing import Dict, List, Optional, TypedDict


class AgentState(TypedDict, total=False):
    # Input: a photo, or names the user typed or corrected.
    image_b64: str
    product_type: Optional[str]  # "edible" or "topical". Read from the photo if missing.
    raw_ingredients: List[str]

    extraction_error: Optional[str]
    error_kind: Optional[str]  # "rate_limit", "daily_limit" or "unreadable"
    retry_after: Optional[float]
    incomplete: bool  # the label was longer than one reply

    matches: List[Dict]
    not_found: List[str]
    possible: List[Dict]
    report: Dict
