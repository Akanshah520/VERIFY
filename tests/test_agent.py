import io

import httpx
import pytest
from fastapi.testclient import TestClient
from groq import RateLimitError
from PIL import Image

from app.agent import nodes
from app.agent.graph import agent
from app.main import app


def reads(monkeypatch, text, cut_off=False):
    monkeypatch.setattr(nodes, "_call_vision", lambda image: (text, cut_off))


def refuses(monkeypatch, message, headers=None):
    def vision(image):
        response = httpx.Response(429, headers=headers, request=httpx.Request("POST", "https://example.com"))
        raise RateLimitError(message, response=response, body=None)

    monkeypatch.setattr(nodes, "_call_vision", vision)


def from_photo(**state):
    return agent.invoke({"image_b64": "x", **state})["report"]


def photo_file():
    out = io.BytesIO()
    Image.new("RGB", (20, 20), "white").save(out, "JPEG")
    return {"image": ("a.jpg", out.getvalue(), "image/jpeg")}


def check(names, product_type="topical"):
    return agent.invoke({"raw_ingredients": names, "product_type": product_type})["report"]


def test_no_match_is_never_called_safe():
    report = check(["Sulfur", "Water", "Fragrance"])
    assert report["status"] == "no_match"
    assert "doesn't mean the product is safe" in report["summary"]
    assert report["not_on_list"] == ["Sulfur", "Water", "Fragrance"]


def test_same_substance_twice_counts_once():
    report = check(["Solubilized Coal Tar Extract", "Coal Tar"])
    assert report["summary"].startswith("1 substance on")
    assert len(report["flagged"]) == 2


def test_active_ingredients_are_checked(monkeypatch):
    reads(monkeypatch, "COSMETIC\nCoal Tar 0.5%\nWater")
    assert [h["match"]["name"] for h in from_photo()["flagged"]] == ["Coal tar"]


def test_product_type_is_read_from_the_photo(monkeypatch):
    reads(monkeypatch, "FOOD\n- 951\n- Salt")
    assert from_photo()["status"] == "flagged"
    reads(monkeypatch, "COSMETIC\n951\nWater")
    assert from_photo()["status"] == "no_match"


def test_names_starting_with_a_number_are_kept(monkeypatch):
    reads(monkeypatch, "COSMETIC\n1,4-Dioxane\n2) Water\n3. Talc")
    assert [h["ingredient"] for h in from_photo()["flagged"]] == ["1,4-Dioxane", "Talc"]


@pytest.mark.parametrize("text", ["BLURRY", "", "FOOD"])
def test_unreadable_label_is_reported(monkeypatch, text):
    reads(monkeypatch, text)
    assert from_photo()["error_kind"] == "unreadable"


def test_warnings_and_addresses_are_not_ingredients(monkeypatch):
    reads(monkeypatch, "COSMETIC\nWater\nWARNING: CAN EXPOSE YOU TO CHEMICALS INCLUDING [lead, tar]\nMade in Canada\nwww.example.com")
    report = from_photo()
    assert report["flagged"] == []
    assert report["not_on_list"] == ["Water"]


def test_sweetener_in_a_contains_note_is_kept(monkeypatch):
    reads(monkeypatch, "FOOD\nCarbonated Water\nContains: Aspartame")
    assert from_photo()["status"] == "flagged"


def test_made_up_run_of_codes_is_unreadable(monkeypatch):
    reads(monkeypatch, "FOOD\nLactose\n" + "\n".join(f"E{n}" for n in range(500, 600)))
    assert from_photo()["error_kind"] == "unreadable"


def test_real_codes_are_kept(monkeypatch):
    reads(monkeypatch, "FOOD\nWater\nE330\nE331\nE332\nE951")
    assert [h["ingredient"] for h in from_photo()["flagged"]] == ["E951"]


def test_cut_off_list_is_called_incomplete(monkeypatch):
    reads(monkeypatch, "COSMETIC\nTalc\nWater\nSod", cut_off=True)
    report = from_photo()
    assert "some ingredients are missing" in report["summary"]
    assert report["not_on_list"] == ["Water"]


def test_minute_limit_says_how_long_to_wait(monkeypatch):
    refuses(monkeypatch, "Rate limit reached on tokens per minute (TPM)", {"retry-after": "12"})
    report = from_photo()
    assert (report["error_kind"], report["retry_after"]) == ("rate_limit", 12)


def test_daily_limit_does_not_ask_to_wait(monkeypatch):
    refuses(monkeypatch, "Rate limit reached on requests per day (RPD)", {"retry-after": "900"})
    report = from_photo()
    assert (report["error_kind"], report["retry_after"]) == ("daily_limit", None)


def test_api_status_codes(monkeypatch):
    client = TestClient(app)
    reads(monkeypatch, "FOOD\nAspartame")
    assert client.post("/analyze", files=photo_file()).json()["status"] == "flagged"
    assert client.post("/analyze", files={"image": ("a.jpg", b"x", "image/jpeg")}).status_code == 415
    reads(monkeypatch, "BLURRY")
    assert client.post("/analyze", files=photo_file()).status_code == 422
    refuses(monkeypatch, "Rate limit reached")
    assert client.post("/analyze", files=photo_file()).status_code == 429
