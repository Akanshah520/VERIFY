import json

import httpx
import pytest
from fastapi.testclient import TestClient
from groq import RateLimitError

from app.agent import nodes
from app.agent.graph import agent
from app.main import app


def reads(monkeypatch, **reply):
    monkeypatch.setattr(nodes, "_call_vision", lambda image, tokens: reply)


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
    reads(monkeypatch, active_ingredients=["Coal Tar 0.5%"], ingredients=["Water"], readable=True)
    report = agent.invoke({"image_b64": "x", "product_type": "topical"})["report"]
    assert [h["match"]["name"] for h in report["flagged"]] == ["Coal tar"]


@pytest.mark.parametrize("reply", [
    {"ingredients": ["Water"], "readable": False},
    {"active_ingredients": [], "ingredients": [], "readable": True},
])
def test_unreadable_label_is_reported(monkeypatch, reply):
    reads(monkeypatch, **reply)
    report = agent.invoke({"image_b64": "x", "product_type": "edible"})["report"]
    assert report["status"] == "unreadable"


def test_cut_short_reply_is_retried_with_more_tokens(monkeypatch):
    tried = []

    def vision(image, tokens):
        tried.append(tokens)
        if len(tried) == 1:
            raise json.JSONDecodeError("cut", "", 0)
        return {"ingredients": ["Talc"], "readable": True}

    monkeypatch.setattr(nodes, "_call_vision", vision)
    report = agent.invoke({"image_b64": "x", "product_type": "topical"})["report"]
    assert tried == [2048, 4096]
    assert report["status"] == "flagged"


def test_api_status_codes(monkeypatch):
    client = TestClient(app)
    files = {"image": ("a.jpg", b"x", "image/jpeg")}

    reads(monkeypatch, ingredients=["Aspartame"], readable=True)
    assert client.post("/analyze", files=files).json()["status"] == "flagged"

    reads(monkeypatch, ingredients=[], readable=False)
    assert client.post("/analyze", files=files).status_code == 422

    def limited(image, tokens):
        response = httpx.Response(429, request=httpx.Request("POST", "https://example.com"))
        raise RateLimitError("limit", response=response, body=None)

    monkeypatch.setattr(nodes, "_call_vision", limited)
    assert client.post("/analyze", files=files).status_code == 429
    assert client.post("/analyze", files=files, data={"product_type": "pet"}).status_code == 422
