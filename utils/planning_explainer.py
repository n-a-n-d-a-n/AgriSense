"""
LangChain Structured Explanation Step for Crop Planning
-------------------------------------------------------
Uses `langchain_core` (`ChatPromptTemplate` + `RunnableLambda`) to turn evaluated
Maharashtra Rabi sowing-window results and source rule IDs into a structured
farmer-facing explanation, strictly validated against the evaluated plan.

Retains deterministic template fallback (`langchain-template-fallback`) when
API keys are absent, `AGRISENSE_TEMPLATE_REPORT_ONLY=1`, live calls fail, or
live model output fails factual validation.
"""
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableLambda

import utils.config as config


def collect_plan_source_ids(plan: Dict[str, Any]) -> List[str]:
    """Collect deduplicated rule_ids cited across all evaluated crop candidates."""
    ids: List[str] = []
    for cand in plan.get("candidates") or []:
        for src in cand.get("sources") or []:
            rid = src.get("rule_id")
            if rid and rid not in ids:
                ids.append(rid)
    return ids


def validate_plan_explanation(
    expl: Dict[str, Any],
    plan: Dict[str, Any],
    allowed_rule_ids: List[str],
) -> Tuple[bool, List[str]]:
    """Verify crops, dates, decisions, and citations against the evaluated plan."""
    errors: List[str] = []
    if not isinstance(expl, dict):
        return False, ["Explanation payload is not a JSON object."]

    for req_key in ("headline", "applicable_windows_summary", "deciding_factors", "what_would_change_answer", "citations_used"):
        if req_key not in expl:
            errors.append(f"Missing required field '{req_key}'.")

    citations = expl.get("citations_used") or []
    if not isinstance(citations, list):
        errors.append("citations_used must be a list.")
    else:
        allowed_set = set(allowed_rule_ids)
        unknown_cites = [c for c in citations if c not in allowed_set]
        if unknown_cites:
            errors.append(f"Uncited or fabricated rule IDs: {unknown_cites}")
        if allowed_rule_ids and not citations:
            errors.append("Evaluated rules exist, but citations_used is empty.")

    # Check crop names & statuses mentioned in combined text if covered plan
    combined_text = " ".join([
        str(expl.get("headline") or ""),
        " ".join(str(x) for x in (expl.get("applicable_windows_summary") or [])),
        " ".join(str(x) for x in (expl.get("deciding_factors") or [])),
        str(expl.get("what_would_change_answer") or ""),
    ])
    combined_lower = combined_text.lower()

    if plan.get("in_pilot") and (plan.get("candidates") or []):
        # At least one evaluated crop name or status must be reflected
        crop_names = [str(c.get("crop") or "") for c in plan["candidates"]]
        if not any(cn.split(" ")[0].lower() in combined_lower for cn in crop_names if cn):
            errors.append("Explanation does not reference any evaluated crop from the plan.")

        # Check ISO dates appearing in explanation are limited to sowing_date or decision_date
        allowed_iso = {str(plan.get("sowing_date") or ""), str(plan.get("decision_date") or "")}
        found_iso = set(re.findall(r"\b\d{4}-\d{2}-\d{2}\b", combined_text))
        unexpected_iso = [d for d in found_iso if d not in allowed_iso]
        if unexpected_iso:
            errors.append(f"Unexpected dates not present in plan: {unexpected_iso}")

        # Must preserve exact crop decision status phrases or key status tokens
        valid_statuses = {str(c.get("status") or "").lower() for c in plan["candidates"]}
        if not any(st.split(" ")[0] in combined_lower for st in valid_statuses if st):
            errors.append("Explanation omits evaluated crop decision status.")

    return (len(errors) == 0), errors


def _build_template_explanation(inputs: Dict[str, Any]) -> Dict[str, Any]:
    plan = inputs["plan"]
    source_ids = inputs["source_ids"]

    if not plan.get("in_pilot"):
        dist = plan.get("district") or "Unknown"
        msg = plan.get("pilot_message") or "No documented Rabi planning guidance applies."
        return {
            "headline": f"{dist}: {msg}",
            "applicable_windows_summary": [],
            "deciding_factors": [
                f"Field `{plan.get('field_id', 'FLD-NONE')}` resolved to `{dist}` ({plan.get('region', 'Unknown')}).",
                msg,
            ],
            "what_would_change_answer": (
                "Check the district coverage table for the selected season."
            ),
            "citations_used": [],
        }

    dist = plan.get("district", "Maharashtra")
    region = plan.get("region", "Maharashtra")
    sow_date = plan.get("sowing_date", "-")
    irrig_lbl = str(plan.get("irrigation", "unknown")).replace("_", " ")
    cands = plan.get("candidates") or []

    fits = [c["crop"] for c in cands if c["status"] == "Fits the documented sowing window"]
    depends = [c["crop"] for c in cands if "Depends" in c["status"]]
    insuff = [c["crop"] for c in cands if c["status"] == "Insufficient guidance"]

    if fits:
        headline = f"{dist} ({region}) on {sow_date} ({irrig_lbl}): {', '.join(fits)} fit documented {plan['target_season'].title()} sowing windows."
    elif depends:
        headline = f"{dist} ({region}) on {sow_date}: sowing-window outcome depends on farmer input ({', '.join(depends)})."
    elif insuff and len(insuff) == len(cands):
        headline = f"{dist} ({region}) on {sow_date} ({irrig_lbl}): insufficient documented sowing-window rules for the selected condition."
    else:
        headline = f"{dist} ({region}) on {sow_date} ({irrig_lbl}): evaluated {len(cands)} {plan['target_season'].title()} crop option(s)."

    win_summary = [
        f"{c['crop']}: {c['status']} — {c['deciding_condition']}"
        for c in cands
    ]
    factors = [
        f"District scope: {dist} ({region}, {plan.get('sau', 'ICAR-CRIDA')}).",
        f"Evaluated date {sow_date} under `{irrig_lbl}` irrigation and `{plan.get('source_mode', 'baseline_crida_only')}` rules.",
    ]
    change_txt = (
        plan.get("next_question")
        or "Changing intended sowing date, irrigation regime (Rainfed vs. Assured irrigation), or MPKV-scoped variety can change the window decision."
    )

    return {
        "headline": headline,
        "applicable_windows_summary": win_summary,
        "deciding_factors": factors,
        "what_would_change_answer": change_txt,
        "citations_used": list(source_ids),
    }


def _extract_json(raw_text: str) -> Dict[str, Any]:
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end >= start:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def _format_explanation_markdown(expl: Dict[str, Any]) -> str:
    lines = [f"**{expl['headline']}**"]
    if expl.get("applicable_windows_summary"):
        lines.append("")
        for item in expl["applicable_windows_summary"]:
            lines.append(f"- {item}")
    if expl.get("deciding_factors"):
        lines.append("")
        lines.append("**Why:** " + " ".join(expl["deciding_factors"]))
    if expl.get("what_would_change_answer"):
        lines.append("")
        lines.append(f"**What would change the answer:** {expl['what_would_change_answer']}")
    cites = expl.get("citations_used") or []
    lines.append("")
    lines.append(f"**Citations:** `{', '.join(cites) if cites else 'None'}`")
    return "\n".join(lines)


def explain_plan_with_langchain(
    plan: Dict[str, Any],
    *,
    model_fixture: Optional[Dict[str, Any]] = None,
    use_llm: bool = True,
) -> Dict[str, Any]:
    """Run a LangChain `ChatPromptTemplate | RunnableLambda` explanation step with validation & fallback."""
    source_ids = collect_plan_source_ids(plan)

    prompt = ChatPromptTemplate.from_messages([
        (
            "system",
            "You are a concise agricultural planning assistant in Maharashtra, India. "
            "Return ONLY a JSON object with keys: headline (str), applicable_windows_summary (list[str]), "
            "deciding_factors (list[str]), what_would_change_answer (str), citations_used (list[str]). "
            "Use ONLY facts, crop names, dates, statuses, and rule IDs from the evaluated plan.",
        ),
        (
            "human",
            "District: {district} ({region})\n"
            "Sowing date: {sowing_date} | Irrigation: {irrigation}\n"
            "Allowed rule IDs: {source_ids}\n"
            "Evaluated candidates JSON: {candidates_json}",
        ),
    ])

    prompt_inputs = {
        "district": plan.get("district", "Unknown"),
        "region": plan.get("region", "Unknown"),
        "sowing_date": plan.get("sowing_date", "-"),
        "irrigation": str(plan.get("irrigation", "unknown")),
        "source_ids": json.dumps(source_ids),
        "candidates_json": json.dumps(
            [
                {
                    "crop": c.get("crop"),
                    "status": c.get("status"),
                    "deciding_condition": c.get("deciding_condition"),
                    "rule_ids": [s.get("rule_id") for s in (c.get("sources") or []) if s.get("rule_id")],
                }
                for c in (plan.get("candidates") or [])
            ]
        ),
    }

    # Build LangChain template runnable cleanly
    template_chain = prompt | RunnableLambda(lambda _pv: _build_template_explanation({"plan": plan, "source_ids": source_ids}))

    has_live_llm = use_llm and (model_fixture is None) and (not config.is_gemini_mock())
    using_fixture = use_llm and (model_fixture is not None)

    if has_live_llm or using_fixture:
        def _invoke_model(prompt_value) -> Dict[str, Any]:
            if using_fixture:
                if model_fixture.get("raise_error"):
                    raise RuntimeError(str(model_fixture["raise_error"]))
                if model_fixture.get("raw_text") is not None:
                    return _extract_json(str(model_fixture["raw_text"]))
                return dict(model_fixture.get("response") or {})

            import google.generativeai as genai

            api_key = config.get_gemini_api_key()
            genai.configure(api_key=api_key, transport="rest")
            model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
            model = genai.GenerativeModel(model_name)
            resp = model.generate_content(prompt_value.to_string(), request_options={"timeout": 10})
            return _extract_json(getattr(resp, "text", "") or "")

        live_chain = prompt | RunnableLambda(_invoke_model)
        try:
            raw_expl = live_chain.invoke(prompt_inputs)
            ok, val_errors = validate_plan_explanation(raw_expl, plan, source_ids)
            if ok:
                mode = "langchain-model-fixture" if using_fixture else "langchain-gemini-live"
                return {
                    **raw_expl,
                    "explanation_mode": mode,
                    "langchain_pipeline": "ChatPromptTemplate | RunnableLambda",
                    "validation_passed": True,
                    "validation_errors": [],
                    "fallback_reason": None,
                    "explanation_markdown": _format_explanation_markdown(raw_expl),
                }
            fallback_reason = f"Live explanation failed validation: {'; '.join(val_errors)}"
        except Exception as exc:
            fallback_reason = f"Model call failed ({exc}); used LangChain template fallback."
    else:
        fallback_reason = (
            "Template mode enabled (AGRISENSE_TEMPLATE_REPORT_ONLY=1 or no GEMINI_API_KEY)."
        )

    tmpl_expl = template_chain.invoke(prompt_inputs)
    ok_t, errs_t = validate_plan_explanation(tmpl_expl, plan, source_ids)
    return {
        **tmpl_expl,
        "explanation_mode": "langchain-template-fallback",
        "langchain_pipeline": "ChatPromptTemplate | RunnableLambda",
        "validation_passed": ok_t,
        "validation_errors": errs_t,
        "fallback_reason": fallback_reason,
        "explanation_markdown": _format_explanation_markdown(tmpl_expl),
    }
