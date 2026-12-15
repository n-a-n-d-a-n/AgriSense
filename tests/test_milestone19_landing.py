from html.parser import HTMLParser
from streamlit.testing.v1 import AppTest
from website.tour import landing_html


def test_district_atlas_benchmark_and_workspace_actions():
    html = landing_html()
    HTMLParser().feed(html)
    assert html.count("<circle ") == 36 and html.count("scope='row'") == 36
    assert "{{" not in html and "synthetic holdout" in html
    assert 'data-view="Evaluation" href="#workspace"' in html
    assert "<noscript>" in html and 'id="features-title"' in html


def test_workflow_urls_follow_navigation_in_an_existing_session():
    app = AppTest.from_file("../app.py", default_timeout=15)
    app.query_params.update(view="evaluation", ws="navigation-test")
    app.run()
    def workflow():
        return next(radio for radio in app.radio if radio.label == "Workflow")

    assert workflow().value == "Evaluation"
    workflow().set_value("My fields").run()
    assert app.query_params == {"view": "fields"}
    assert not app.session_state["active_workspace_key"]
    app.run()
    assert workflow().value == "My fields"

    app.query_params["view"] = "monitor"
    app.run()
    assert workflow().value == "Monitor a field"
    assert not app.exception
