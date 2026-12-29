from streamlit.testing.v1 import AppTest


def button(app, label):
    return next(b for b in app.button if b.label == label)


def open_app():
    return AppTest.from_file("../streamlit_app.py", default_timeout=30).run()


def test_every_sample_gives_a_result():
    for title in ("Coal tar shampoo", "Diet cola", "Oat and nut bar"):
        app = open_app()
        button(app, title).click().run()
        button(app, "Check ingredients").click().run()
        assert not app.exception
        assert app.session_state["report"]["status"] == ("no_match" if "bar" in title else "flagged")


def test_user_can_correct_the_names():
    app = open_app()
    app.text_area[0].set_value("Water, Sweeteners (951, 950), Salt").run()
    button(app, "Check ingredients").click().run()
    assert not app.exception
    assert app.session_state["report"]["flagged"][0]["ingredient"] == "Sweeteners (951, 950)"
    assert len(app.session_state["report"]["not_on_list"]) == 2
