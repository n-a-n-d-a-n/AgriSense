"""Reviewed UI vocabulary and fact-preserving templates. IDs, dates and numbers are data."""
from pathlib import Path
import re

from agents.report_validator import validate_report

LANGUAGES = {"en": "English", "mr": "मराठी", "hi": "हिन्दी"}
TRANSLATIONS = {lang: {} for lang in LANGUAGES}
for line in Path(__file__).with_name("translations.tsv").read_text(encoding="utf-8").splitlines():
    english, marathi, hindi = line.split("\t")
    for language, value in zip(LANGUAGES, (english, marathi, hindi)):
        TRANSLATIONS[language][english] = value


def translate(label, language="en"):
    return TRANSLATIONS.get(language, TRANSLATIONS["en"]).get(label, label)


def plan_summary(plan, language):
    """Only allow evaluated enums, numeric/date facts and rule IDs into translated prose."""
    t = lambda key: translate(key, language)
    rows = [f"{t('Intended sowing date')}: {plan['sowing_date']} · {t('Decision date')}: {plan['decision_date']}"]
    if not plan.get("in_pilot"):
        rows.append(t("Insufficient guidance"))
    for crop in plan.get("candidates", []):
        rule_ids = [r["rule_id"] for r in crop.get("sources", []) if r.get("rule_id")]
        rows.append(f"{t(crop['crop'])}: {t(crop['status'])}. {', '.join(rule_ids)}")
    rows.append(t("Verify conditions in the field."))
    text = "\n\n".join(rows)
    if not validate_report(text, {})["is_valid"]:
        return t("Insufficient guidance")
    return text


def alert_text(message, language):
    """Translate only the closed grammar emitted by the alert agent."""
    if language == "en":
        return message
    match = re.fullmatch(
        r"Field observation on (\d{4}-\d{2}-\d{2})\. "
        r"(?:The observed risk indicator crossed the (low|medium|high) threshold\. )?"
        r"(?:NDVI was at least ([0-9.e+-]+) below the seasonal baseline\. )?"
        r"Check the parcel by field inspection; these observations do not establish a cause\.", message)
    if not match:
        return translate("Verify conditions in the field.", language)
    day, risk, margin = match.groups()
    t = lambda key: translate(key, language)
    parts = [f"{t('Observation date')}: {day}."]
    if risk:
        parts.append(t("Risk threshold crossed: {risk}.").format(risk=t(risk)))
    if margin:
        parts.append(t("NDVI was at least {margin} below baseline.").format(margin=margin))
    parts.append(t("Verify conditions in the field."))
    return " ".join(parts)


def assistant_answer(response, language):
    """Render verified tool facts; do not translate free-form model conclusions."""
    if language == "en":
        return response.get("answer_markdown") or ""
    output = response.get("tool_output") or {}
    t = lambda key: translate(key, language)
    unavailable = t("Insufficient guidance")
    if output.get("status") != "ok":
        return unavailable
    rows = []
    if output.get("tool") == "inspect_assessment":
        if output.get("is_synthetic_imagery") or output.get("execution_mode") != "live":
            rows.append(t("Illustration only; not a satellite measurement."))
        rows.append(f"{t('Observation date')}: {output.get('primary_acquisition_date') or '—'}"
                    f" · NDVI: {output.get('primary_mean_ndvi') if output.get('primary_mean_ndvi') is not None else '—'}")
        if output.get("primary_scene_id"):
            rows.append(str(output["primary_scene_id"]))
        if output.get("include_newer_ndvi"):
            value = output.get("newer_scene_mean_ndvi")
            if output.get("newer_scene_found") and value is not None and output.get("latest_real_passed_quality_checks"):
                rows.append(f"{output['latest_real_observed_acquisition_date']} · NDVI: {value}")
            else:
                rows.append(unavailable)
    elif output.get("tool") == "compare_planning_scenarios":
        labels = {"rainfed": "Rainfed", "assured_irrigation": "Assured irrigation", "unknown": "Unknown"}
        rows.append(f"{t('Irrigation availability')}: {t(labels.get(output.get('current_irrigation'), 'Unknown'))}"
                    f" → {t(labels.get(output.get('target_irrigation'), 'Unknown'))}")
        for crop in output.get("comparisons", []):
            rows.append(f"{t(crop['crop'])}: {t(crop['current_status'])} → {t(crop['proposed_status'])}")
    elif output.get("tool") == "explain_crop_decision":
        rows.append(f"{t(output['crop'])}: {t(output['decision_status'])}")
    if not rows:
        return unavailable
    rows.extend(output.get("rule_ids") or [])
    rows.append(t("Verify conditions in the field."))
    text = "\n\n".join(rows)
    return text if validate_report(text, {})["is_valid"] else unavailable
