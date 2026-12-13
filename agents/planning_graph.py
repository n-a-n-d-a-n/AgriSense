"""
LangGraph Planning Graph ("Plan a crop")
--------------------------------------
Real stateful LangGraph orchestration for Maharashtra Rabi pre-sowing planning:

    resolve_district -> retrieve_rules -> evaluate_rules
        --(ask_followup)--> ask_followup ----------> generate_explanation -> END
        --(direct_explain)--------------------------> generate_explanation -> END
        --(gap_or_invalid)--> record_gap_branch ----> generate_explanation -> END
"""
from datetime import date
from typing import Any, Dict, List, Optional, TypedDict

from langgraph.graph import END, StateGraph

from utils.crop_planner import (
    PUNE_RABI_RULES,
    compute_field_identifier,
    evaluate_maharashtra_rabi_plan,
    filter_applicable_bulletins,
    verify_maharashtra_district,
)
from utils.maharashtra_rabi_rules import DISTRICT_METADATA, get_rules_for_district
from utils.planning_explainer import explain_plan_with_langchain
from utils.maharashtra_kharif_rules import kharif_rules


class PlanningState(TypedDict, total=False):
    polygon_geojson: Optional[dict]
    sowing_date: date
    target_season: str
    irrigation: str
    decision_date: Optional[date]
    bulletins: Optional[List[Dict[str, Any]]]
    baseline_calendar_only: bool
    varieties: Optional[Dict[str, str]]
    field_label: Optional[str]
    model_fixture: Optional[Dict[str, Any]]
    use_llm: bool

    # Computed intermediate & output state
    field_meta: Dict[str, Any]
    in_maharashtra: bool
    district: str
    region: str
    district_covered: bool
    district_message: str
    retrieved_rules: List[Dict[str, Any]]
    active_bulletins: List[Dict[str, Any]]
    excluded_bulletins: List[Dict[str, Any]]
    plan: Dict[str, Any]
    followup_questions: List[str]
    explanation: Dict[str, Any]
    execution_trace: List[Dict[str, str]]


def resolve_district_node(state: PlanningState) -> PlanningState:
    poly = state.get("polygon_geojson")
    field_meta = compute_field_identifier(poly, base_label=state.get("field_label"))
    in_mh, dist, msg = verify_maharashtra_district(poly)
    meta = DISTRICT_METADATA.get(dist, {})
    covered = bool(in_mh and meta.get("covered", False))
    if state.get("target_season") == "kharif":
        covered = bool(in_mh and kharif_rules(dist))
    region = meta.get("region", "Unknown")

    trace = list(state.get("execution_trace") or [])
    if not field_meta.get("geometry_validation_passed"):
        branch = "invalid_geometry"
    elif not in_mh:
        branch = "outside_maharashtra"
    elif not covered:
        branch = "evidence_gap_district"
    else:
        branch = "covered_district"

    trace.append({
        "node": "resolve_district",
        "branch": branch,
        "detail": f"{field_meta.get('field_id')} -> {dist} ({region}): {msg}",
    })
    return {
        **state,
        "field_meta": field_meta,
        "in_maharashtra": in_mh,
        "district": dist,
        "region": region,
        "district_covered": covered,
        "district_message": msg,
        "execution_trace": trace,
    }


def retrieve_rules_node(state: PlanningState) -> PlanningState:
    dist = state.get("district", "Unknown")
    baseline_only = bool(state.get("baseline_calendar_only", False))
    eff_dec = state.get("decision_date") or date.today()
    sow_d = state["sowing_date"]

    rules = (
        get_rules_for_district(dist, pune_rules=PUNE_RABI_RULES, baseline_calendar_only=baseline_only)
        if state.get("district_covered")
        else []
    )
    active_b, excl_b = filter_applicable_bulletins(
        state.get("bulletins"), sowing_date=sow_d, decision_date=eff_dec
    )
    if state.get("target_season") == "kharif":
        rules = kharif_rules(dist) if state.get("district_covered") else []

    trace = list(state.get("execution_trace") or [])
    trace.append({
        "node": "retrieve_rules",
        "branch": "rules_loaded" if rules else "no_applicable_rules",
        "detail": f"Retrieved {len(rules)} scoped rule(s) for {dist}; {len(active_b)} active bulletin(s).",
    })
    return {
        **state,
        "retrieved_rules": rules,
        "active_bulletins": active_b,
        "excluded_bulletins": excl_b,
        "execution_trace": trace,
    }


def evaluate_rules_node(state: PlanningState) -> PlanningState:
    plan = evaluate_maharashtra_rabi_plan(
        polygon_geojson=state.get("polygon_geojson"),
        sowing_date=state["sowing_date"],
        target_season=state.get("target_season", "rabi"),
        irrigation=state.get("irrigation", "unknown"),
        decision_date=state.get("decision_date"),
        bulletins=state.get("bulletins"),
        baseline_calendar_only=bool(state.get("baseline_calendar_only", False)),
        varieties=state.get("varieties"),
        field_label=state.get("field_label"),
    )
    followups = [plan["next_question"]] if plan.get("next_question") else []
    trace = list(state.get("execution_trace") or [])
    trace.append({
        "node": "evaluate_rules",
        "branch": "evaluated" if plan.get("in_pilot") else "gated_out",
        "detail": (
            f"Evaluated {len(plan.get('candidates') or [])} crop(s) for {plan.get('district')}; "
            f"follow_up={'yes' if followups else 'no'}."
        ),
    })
    return {
        **state,
        "plan": plan,
        "followup_questions": followups,
        "execution_trace": trace,
    }


def route_after_evaluation(state: PlanningState) -> str:
    plan = state.get("plan") or {}
    if not plan.get("in_pilot"):
        return "gap_or_invalid"
    if state.get("followup_questions"):
        return "ask_followup"
    return "direct_explain"


def ask_followup_node(state: PlanningState) -> PlanningState:
    trace = list(state.get("execution_trace") or [])
    trace.append({
        "node": "ask_followup",
        "branch": "input_sensitive",
        "detail": " ".join(state.get("followup_questions") or []),
    })
    return {**state, "execution_trace": trace}


def record_gap_branch_node(state: PlanningState) -> PlanningState:
    plan = state.get("plan") or {}
    trace = list(state.get("execution_trace") or [])
    trace.append({
        "node": "record_gap_branch",
        "branch": "insufficient_or_out_of_scope",
        "detail": str(plan.get("pilot_message") or "Outside documented coverage."),
    })
    return {**state, "execution_trace": trace}


def generate_explanation_node(state: PlanningState) -> PlanningState:
    plan = dict(state.get("plan") or {})
    expl = explain_plan_with_langchain(
        plan,
        model_fixture=state.get("model_fixture"),
        use_llm=bool(state.get("use_llm", True)),
    )
    trace = list(state.get("execution_trace") or [])
    trace.append({
        "node": "generate_explanation",
        "branch": expl["explanation_mode"],
        "detail": (
            f"LangChain ({expl['langchain_pipeline']}) -> "
            f"validation_passed={expl['validation_passed']}, citations={len(expl.get('citations_used') or [])}."
        ),
    })
    plan["explanation"] = expl
    plan["execution_trace"] = trace
    return {
        **state,
        "plan": plan,
        "explanation": expl,
        "execution_trace": trace,
    }


def build_planning_graph():
    graph = StateGraph(PlanningState)
    graph.add_node("resolve_district", resolve_district_node)
    graph.add_node("retrieve_rules", retrieve_rules_node)
    graph.add_node("evaluate_rules", evaluate_rules_node)
    graph.add_node("ask_followup", ask_followup_node)
    graph.add_node("record_gap_branch", record_gap_branch_node)
    graph.add_node("generate_explanation", generate_explanation_node)

    graph.set_entry_point("resolve_district")
    graph.add_edge("resolve_district", "retrieve_rules")
    graph.add_edge("retrieve_rules", "evaluate_rules")
    graph.add_conditional_edges(
        "evaluate_rules",
        route_after_evaluation,
        {
            "ask_followup": "ask_followup",
            "direct_explain": "generate_explanation",
            "gap_or_invalid": "record_gap_branch",
        },
    )
    graph.add_edge("ask_followup", "generate_explanation")
    graph.add_edge("record_gap_branch", "generate_explanation")
    graph.add_edge("generate_explanation", END)
    return graph.compile()


def run_planning_graph(
    *,
    polygon_geojson: Optional[dict],
    sowing_date: date,
    target_season: str = "rabi",
    irrigation: str = "unknown",
    decision_date: Optional[date] = None,
    bulletins: Optional[List[Dict[str, Any]]] = None,
    baseline_calendar_only: bool = False,
    varieties: Optional[Dict[str, str]] = None,
    field_label: Optional[str] = None,
    model_fixture: Optional[Dict[str, Any]] = None,
    use_llm: bool = True,
) -> Dict[str, Any]:
    app = build_planning_graph()
    initial_state: PlanningState = {
        "polygon_geojson": polygon_geojson,
        "sowing_date": sowing_date,
        "target_season": (target_season or "rabi").strip().lower(),
        "irrigation": irrigation,
        "decision_date": decision_date,
        "bulletins": bulletins,
        "baseline_calendar_only": baseline_calendar_only,
        "varieties": varieties,
        "field_label": field_label,
        "model_fixture": model_fixture,
        "use_llm": use_llm,
        "execution_trace": [],
    }
    out = app.invoke(initial_state)
    return out["plan"]
