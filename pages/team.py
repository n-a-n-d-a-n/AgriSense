from base64 import b64encode
from pathlib import Path

import streamlit as st

from ui.theme import _inject_theme_css
from ui.access import require_account
from utils import config  # Load operator settings for direct Team page visits.
from website.navigation import render_team_navigation


st.set_page_config(page_title="Team · AgriSense", layout="wide")
require_account()
_inject_theme_css()

assets = Path(__file__).resolve().parents[1] / "website"
st.html(assets / "team.css")
page = (assets / "team.html").read_text(encoding="utf-8")
flow = (assets / "team_flow.html").read_text(encoding="utf-8")
landscape = b64encode((assets / "team_landscape.svg").read_bytes()).decode("ascii")
with st.container(key="team-content", width=1200):
    render_team_navigation()
    st.html(page.replace("<!-- workflow diagram -->", flow).replace("{{landscape}}", landscape))
