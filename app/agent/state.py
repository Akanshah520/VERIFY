from typing import Dict, List, Optional, TypedDict


class AgentState(TypedDict, total=False):
    # Input: a photo, or names the user typed or corrected.
    image_b64: str
    product_type: str
    raw_ingredients: List[str]

    extraction_error: Optional[str]
    error_kind: Optional[str]  # "rate_limit" or "unreadable"

    matches: List[Dict]
    not_found: List[str]
    possible: List[Dict]
    report: Dict
