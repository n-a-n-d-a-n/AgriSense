import json
from pathlib import Path

import pandas as pd
import streamlit as st
from ui.language import tr


def load_evaluation():
    path = Path(__file__).resolve().parents[1] / "data/evaluation_summary.json"
    return json.loads(path.read_text())


def render_evaluation():
    summary = load_evaluation()
    st.subheader(tr("Evaluation"))
    for tier in summary["evaluation_tiers"].values():
        st.markdown(f"**{tier['status']}** · {tier['scope']}")
        if tier.get("scene_id"):
            st.caption(f"{tier['scene_id']} · observed {tier['acquired_at'][:10]} · "
                       f"retrieved {tier['retrieved_at'][:10]} · {tier['usable_index_pixels']:,} usable pixels")
            st.link_button("View retrieval run", tier["run_url"])
        records = tier.get("scenarios") or tier.get("results")
        if records:
            data = pd.DataFrame(records)
            st.dataframe(data, hide_index=True)
            if "vegetation_fraction" in data.columns:
                st.bar_chart(data.set_index("target_region")["vegetation_fraction"].dropna(),
                             y_label="Vegetation fraction (scenario)")
    comparison = summary.get("classifier_comparison")
    if comparison:
        st.subheader(tr("Classifier comparison"))
        st.caption(f"{comparison['source']} · {comparison['test_samples']} holdout rows · {comparison['split']}")
        for method in ("heuristic", "random_forest"):
            result = comparison[method]
            st.markdown(f"**{method.replace('_', ' ').title()}** · {result['accuracy']:.1%}")
            st.dataframe(pd.DataFrame(result["confusion_matrix"], index=comparison["labels"],
                                      columns=comparison["labels"]).rename_axis("Actual / predicted"))
