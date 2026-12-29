import io

import httpx
import pytest
from groq import RateLimitError
from PIL import Image
from streamlit.testing.v1 import AppTest

from app.agent import nodes


def button(app, label):
    return next(b for b in app.button if b.label == label)


def open_app():
    return AppTest.from_file("../streamlit_app.py", default_timeout=30).run()


def photo(colour):
    out = io.BytesIO()
    Image.new("RGB", (20, 20), colour).save(out, "PNG")
    return ("label.png", out.getvalue(), "image/png")


@pytest.fixture
def vision(monkeypatch):
    """Replace Groq with a list of replies, and count the calls."""
    replies, calls = [], []

    def answer(image):
        calls.append(image)
        return replies.pop(0), False

    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setattr(nodes, "_call_vision", answer)
    return replies, calls


def test_one_click_on_a_sample_gives_a_result():
    for title in ("Coal tar shampoo", "Diet cola", "Oat and nut bar"):
        app = open_app()
        button(app, title).click().run()
        assert not app.exception
        assert app.session_state["report"]["status"] == ("no_match" if "bar" in title else "flagged")


def test_uploading_a_photo_is_enough(vision):
    replies, calls = vision
    replies.append("COSMETIC\nCoal Tar\nWater")
    app = open_app()
    app.file_uploader[0].upload(*photo("red")).run()
    assert not app.exception
    assert app.session_state["report"]["flagged"][0]["ingredient"] == "Coal Tar"
    app.run()
    assert len(calls) == 1


def test_a_failed_photo_can_be_tried_again(vision):
    replies, calls = vision
    replies += ["BLURRY", "FOOD\nAspartame"]
    app = open_app()
    app.file_uploader[0].upload(*photo("blue")).run()
    assert "too blurry" in app.warning[0].value
    app.run()
    assert len(calls) == 1
    button(app, "Try this photo again").click().run()
    assert app.session_state["report"]["status"] == "flagged"


def test_a_new_photo_is_read_after_a_failed_one(vision):
    replies, calls = vision
    replies += ["BLURRY", "COSMETIC\nTalc"]
    app = open_app()
    app.file_uploader[0].upload(*photo("green")).run()
    app.file_uploader[0].set_value(photo("yellow")).run()
    assert not app.warning or "too blurry" not in app.warning[0].value
    assert app.session_state["report"]["flagged"][0]["ingredient"] == "Talc"


def test_the_app_waits_and_retries_at_the_minute_limit(monkeypatch):
    calls = []

    def busy_once(image):
        calls.append(image)
        if len(calls) == 1:
            response = httpx.Response(429, headers={"retry-after": "1"},
                                      request=httpx.Request("POST", "https://example.com"))
            raise RateLimitError("tokens per minute", response=response, body=None)
        return "FOOD\nAspartame", False

    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setattr(nodes, "_call_vision", busy_once)
    app = open_app()
    app.file_uploader[0].upload(*photo("black")).run()
    assert len(calls) == 2
    assert app.session_state["report"]["status"] == "flagged"


def test_a_misread_name_can_be_fixed():
    app = open_app()
    button(app, "Oat and nut bar").click().run()
    next(t for t in app.text_area if t.label == "Ingredients").set_value("Oats, Sweeteners (951, 950)").run()
    button(app, "Check again").click().run()
    assert not app.exception
    assert app.session_state["report"]["flagged"][0]["ingredient"] == "Sweeteners (951, 950)"
