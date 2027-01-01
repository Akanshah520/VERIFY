"""VERIFY as an MCP server, so AI apps such as Cursor can check ingredients.

It uses the same matching code as the live app, so both give the same answer.
Your AI app starts this file by itself. To try it by hand: python mcp_server.py
"""
import re
from typing import Annotated, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from app.agent.lookup import GROUP_MEANING, find, find_cas, suggest
from app.pubchem import PubChemError, fetch_cas_numbers

NOT_LISTED = "Not found on our IARC list. That doesn't mean it is safe."
CHECK_SPELLING = "Not an exact match, but it looks close to a listed substance. Check the spelling on the label."
FROM_PUBCHEM = "Matched by a CAS number from PubChem. Check that it is the same substance as on the label."

mcp = MCPServer(
    "VERIFY",
    instructions=(
        "Checks ingredient names against IARC's cancer-hazard lists. Never tell the user that a product "
        "or ingredient is safe because it was not found. IARC groups describe how strong the evidence is, "
        "not how risky the amount in a product is. Pass on the context of each match."
    ),
)
LOCAL = ToolAnnotations(read_only_hint=True, open_world_hint=False)
ONLINE = ToolAnnotations(read_only_hint=True, open_world_hint=True)

ProductType = Annotated[
    Literal["food", "cosmetic"],
    Field(description="Use 'cosmetic' for skin, hair and medicine labels. Bare numbers such as 951 are additive codes only on food."),
]


class Match(BaseModel):
    name: str
    cas_number: str | None
    iarc_group: str
    meaning: str
    volume: str | None
    context: str | None


class Result(BaseModel):
    """What was found for one ingredient."""

    ingredient: str
    listed: bool
    matches: list[Match] = []
    possible_misreading_of: Match | None = None
    note: str | None = None


def _check(name, product_type):
    matches = find(name, "edible" if product_type == "food" else "topical")
    if matches:
        return Result(ingredient=name, listed=True, matches=matches)
    close = suggest(name)
    return Result(
        ingredient=name,
        listed=False,
        possible_misreading_of=close,
        note=CHECK_SPELLING if close else NOT_LISTED,
    )


@mcp.tool(annotations=LOCAL)
def check_ingredients(
    ingredients: Annotated[list[str], Field(min_length=1, max_length=100, description="Names as printed on the label, such as ['Sugar', 'E951']")],
    product_type: ProductType = "food",
) -> list[Result]:
    """Check one or more label ingredients against the IARC Group 1, 2A and 2B lists.

    Returns one result for each ingredient, in the same order.
    """
    if not all(name.strip() for name in ingredients):
        raise ToolError("One of the ingredient names is empty. Remove it and try again.")
    return [_check(name, product_type) for name in ingredients]


@mcp.tool(annotations=LOCAL)
def check_cas_number(
    cas_number: Annotated[str, Field(description="A CAS registry number, such as '50-00-0'")],
) -> Result:
    """Look up a substance on the IARC lists by its CAS number."""
    if not re.fullmatch(r"\d{2,7}-\d{2}-\d", cas_number.strip()):
        raise ToolError(f"{cas_number!r} is not a CAS number. They look like 50-00-0.")
    matches = find_cas(cas_number)
    return Result(ingredient=cas_number, listed=bool(matches), matches=matches, note=None if matches else NOT_LISTED)


@mcp.tool(annotations=ONLINE)
def check_with_pubchem(
    name: Annotated[str, Field(description="One chemical name that check_ingredients did not find")],
) -> Result:
    """Try a chemical's other names. Sends the name to PubChem, then checks the CAS numbers it returns.

    Use this only after check_ingredients finds nothing.
    """
    if not name.strip():
        raise ToolError("The chemical name is empty.")
    try:
        cas_numbers = fetch_cas_numbers(name)
    except PubChemError as error:
        raise ToolError(f"{error}. This ingredient was not checked. Try again later.") from error
    if not cas_numbers:
        return Result(ingredient=name, listed=False, note=f"PubChem has no CAS number for this name. {NOT_LISTED}")
    found = {entry["name"]: entry for cas in cas_numbers for entry in find_cas(cas)}
    return Result(
        ingredient=name,
        listed=bool(found),
        matches=list(found.values()),
        note=FROM_PUBCHEM if found else NOT_LISTED,
    )


@mcp.resource("iarc://groups")
def iarc_groups() -> str:
    """What the IARC groups mean."""
    lines = [f"Group {group}: {meaning}." for group, meaning in GROUP_MEANING.items()]
    return "\n".join([*lines, "Groups describe how strong the evidence is, not how risky the amount in a product is."])


if __name__ == "__main__":
    mcp.run()
