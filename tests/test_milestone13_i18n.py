import re
from utils.i18n import LANGUAGES, TRANSLATIONS, alert_text, assistant_answer, plan_summary
from ui.language import tr


def test_every_translation_has_identical_placeholders():
    for english in TRANSLATIONS["en"]:
        for lang in LANGUAGES:
            text = TRANSLATIONS[lang][english]
            assert text and sorted(re.findall(r"{\w+}", text)) == sorted(re.findall(r"{\w+}", english))
    assert callable(tr)


def test_same_numbers_and_dates_across_languages():
    plan = {"in_pilot": True, "sowing_date": "2026-10-20", "decision_date": "2026-10-01",
            "candidates": [{"crop": "Wheat", "status": "Sources differ", "sources": [{"rule_id": "PUNE-12"}]}]}
    message = ("Field observation on 2026-10-26. NDVI was at least 0.15 below the seasonal baseline. "
               "Check the parcel by field inspection; these observations do not establish a cause.")
    for lang in LANGUAGES:
        assert re.findall(r"\d+", plan_summary(plan, lang)) == re.findall(r"\d+", plan_summary(plan, "en"))
        assert re.findall(r"\d+", alert_text(message, lang)) == re.findall(r"\d+", message)


def test_localized_assessment_preserves_demo_label_and_zero_ndvi():
    result = {"tool_output": {"tool": "inspect_assessment", "status": "ok", "execution_mode": "mock",
                              "primary_mean_ndvi": 0.0, "primary_acquisition_date": "2026-10-20"}}
    for lang in ("mr", "hi"):
        answer = assistant_answer(result, lang)
        assert "2026-10-20" in answer and "NDVI: 0.0" in answer
        assert TRANSLATIONS[lang]["Illustration only; not a satellite measurement."] in answer
