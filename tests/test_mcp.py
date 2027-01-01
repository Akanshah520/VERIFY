"""Call the MCP server the way an AI app does."""
import sys
from pathlib import Path

import anyio
import httpx
import pytest
from mcp import Client, StdioServerParameters, stdio_client

import mcp_server
from app.agent.lookup import find_cas
from app.pubchem import PubChemError, fetch_cas_numbers


def call(tool, server=mcp_server.mcp, **arguments):
    async def run():
        async with Client(server) as client:
            return await client.call_tool(tool, arguments)
    return anyio.run(run)


def check(name, product_type="food"):
    result = call("check_ingredients", ingredients=[name], product_type=product_type)
    return result.structured_content["result"][0]


@pytest.mark.parametrize("name, product_type, expected", [
    ("E951", "food", "Aspartame"),
    ("Sweetener (951)", "food", "Aspartame"),
    ("Coal Tar 2%", "cosmetic", "Coal tar"),
    ("Titanium Dioxide (CI 77891)", "cosmetic", "Titanium dioxide"),
    ("Metronidazole IP 400 mg", "cosmetic", "Metronidazole"),
])
def test_real_label_wording_is_found(name, product_type, expected):
    assert [m["name"] for m in check(name, product_type)["matches"]] == [expected]


def test_bare_numbers_are_codes_only_on_food():
    assert check("951", "food")["listed"]
    assert not check("951", "cosmetic")["listed"]


def test_unlisted_never_says_safe():
    result = check("water")
    assert not result["listed"]
    assert "doesn't mean it is safe" in result["note"]


def test_misreading_is_only_a_hint():
    result = check("aspartarne")
    assert not result["listed"]
    assert result["possible_misreading_of"]["name"] == "Aspartame"


def test_a_whole_label_keeps_its_order():
    result = call("check_ingredients", ingredients=["water", "E951", "sugar"])
    assert [r["listed"] for r in result.structured_content["result"]] == [False, True, False]


@pytest.mark.parametrize("tool, arguments", [
    ("check_ingredients", {"ingredients": ["water", "  "]}),
    ("check_ingredients", {"ingredients": []}),
    ("check_cas_number", {"cas_number": "hello"}),
])
def test_bad_input_is_an_error(tool, arguments):
    assert call(tool, **arguments).is_error


def test_cas_number():
    result = call("check_cas_number", cas_number="50-00-0").structured_content
    assert [m["name"] for m in result["matches"]] == ["Formaldehyde"]


def test_cas_number_keeps_every_entry_and_the_newest_group():
    assert {e["iarc_group"] for e in find_cas("75-07-0")} == {"1", "2B"}  # acetaldehyde
    assert [e["iarc_group"] for e in find_cas("14807-96-6")] == ["2A"]    # talc


def pubchem(*statuses, numbers=("50-00-0",)):
    """A pretend PubChem that gives these answers in order."""
    answers = iter(statuses)
    body = {"InformationList": {"Information": [{"CID": 712, "RN": list(numbers)}]}}
    return httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(next(answers), json=body)))


def test_pubchem_is_tried_again():
    assert fetch_cas_numbers("formaldehyde", pubchem(503, 429, 200), first_wait=0) == ["50-00-0"]


@pytest.mark.parametrize("statuses", [(503, 503, 503), (400,)])
def test_pubchem_gives_up(statuses):
    with pytest.raises(PubChemError):
        fetch_cas_numbers("formaldehyde", pubchem(*statuses), first_wait=0)


def test_pubchem_does_not_know_the_name():
    assert fetch_cas_numbers("notachemical", pubchem(404), first_wait=0) == []


def test_pubchem_match_reaches_the_answer(monkeypatch):
    monkeypatch.setattr(mcp_server, "fetch_cas_numbers", lambda name: ["50-00-0", "1-11-1"])
    result = call("check_with_pubchem", name="methyl aldehyde").structured_content
    assert [m["name"] for m in result["matches"]] == ["Formaldehyde"]
    assert "same substance" in result["note"]


def test_pubchem_failure_is_not_an_all_clear(monkeypatch):
    def fail(name):
        raise PubChemError("PubChem could not be reached")
    monkeypatch.setattr(mcp_server, "fetch_cas_numbers", fail)
    result = call("check_with_pubchem", name="methyl aldehyde")
    assert result.is_error
    assert "not checked" in result.content[0].text


def test_it_starts_from_another_folder(tmp_path):
    """AI apps start the file as a separate program, often from a different folder."""
    script = Path(mcp_server.__file__).resolve()
    server = stdio_client(StdioServerParameters(command=sys.executable, args=[str(script)], cwd=tmp_path))
    result = call("check_ingredients", server=server, ingredients=["E951"])
    assert result.structured_content["result"][0]["listed"]
