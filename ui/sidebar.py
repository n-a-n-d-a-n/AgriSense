from ui.language import tr
import streamlit as st
from utils.config import (
    get_gemini_api_key,
    get_sentinel_hub_credentials,
    is_template_report_only,
)
from utils.field_store import list_workspace_assessments


METHODOLOGY_MD = """
**Spectral Indices.** NDVI = (NIR − Red) / (NIR + Red). NDMI and NDRE approximate canopy moisture and
red-edge chlorophyll sensitivity. Live Copernicus Sentinel-2 mode uses real SWIR and red-edge bands;
synthetic demonstration mode approximates bands from seeded inputs (`agents/geo_agent.py`).

**3-Stage Evidence-Based Crop Pipeline.**
1. *Agricultural Eligibility:* Separates rural parcels from built-up land and water without misclassifying fallow soil.
2. *Crop Phenology Matching:* Compares multi-date eligible NDVI curves against reference crop profiles via RMS distance.
3. *Confidence & Uncertainty Gating:* Withholds species labels as *Uncertain / Surface Assessment* when evidence is single-date or ambiguous.

**Pre-Sowing Planner Sources.** Pune district Rabi evaluations apply verified rules from the ICAR-CRIDA Agriculture Contingency Plan for Pune (Section 1.12) and MPKV Rahuri variety circulars locally without internet or LLM calls.
"""


def _render_sidebar_technical_panel() -> None:
    with st.sidebar:
        from utils.i18n import LANGUAGES
        st.selectbox("Language / भाषा", list(LANGUAGES), format_func=LANGUAGES.get, key="language")
        st.header(tr("Technical Settings"))
        current_gemini_key = get_gemini_api_key()
        template_only = is_template_report_only()
        if template_only:
            st.info(
                "Report mode: **Deterministic template** (`AGRISENSE_TEMPLATE_REPORT_ONLY=1`)",
                icon="🧪",
            )
        elif current_gemini_key:
            st.success("Gemini API: **Live formatting enabled**", icon="✨")
        else:
            st.info("Gemini API: **Deterministic template (Mock)**", icon="🧪")

        sh_client_id, sh_client_secret = get_sentinel_hub_credentials()
        if sh_client_id and sh_client_secret:
            st.success("Sentinel Hub OAuth: **Configured**", icon="🟢")
        else:
            st.info("AWS Earth Search requires no key (Sentinel Hub optional).", icon="ℹ️")

        with st.expander(tr("Technical methodology & limits"), expanded=False):
            st.markdown(METHODOLOGY_MD)

        with st.expander(tr("Local run history log"), expanded=False):
            workspace = st.session_state.get("active_workspace_key")
            history = (list_workspace_assessments(workspace)[::-1] if workspace
                       else st.session_state.get("_session_history", []))
            if not history:
                st.caption("No monitoring runs logged yet.")
            else:
                for entry in history[:15]:
                    mode_badge = "Live" if entry.get("execution_mode") == "live" else "Mock"
                    st.markdown(
                        f"**{entry.get('field_name') or 'Field'}** (`{mode_badge}`) — `{str(entry.get('saved_at', ''))[:16]}`  \n"
                        f"Scene: `{entry.get('primary_scene_id') or '-'}` · {entry.get('diagnosis', '—')}"
                    )
