from html import escape
from pathlib import Path
from urllib.parse import urlencode

import streamlit as st

from ui.session import WORKFLOW_VIEWS


def app_path(page=""):
    prefix = st.get_option("server.baseUrlPath").strip("/")
    return f"/{prefix}/{page}" if prefix else f"/{page}"


_assets = Path(__file__).resolve().parent
_navbar_template = (_assets / "nav.html").read_text(encoding="utf-8")
navbar_css = (_assets / "navbar.css").read_text(encoding="utf-8")
navigation_js = (_assets / "navigation.js").read_text(encoding="utf-8")


def navbar_html(team="./team", label="Main navigation"):
    return (_navbar_template.replace("{{team}}", escape(team, quote=True))
            .replace("{{label}}", escape(label, quote=True)))


_team_navigation = st.components.v2.component(
    "agrisense_team_navigation",
    html=navbar_html(),
    css=navbar_css,
    js=navigation_js + """
    export default function({parentElement, data}) {
      const nav = parentElement.querySelector("nav");
      nav.querySelectorAll("a").forEach(link => {
        const team = link.dataset.page === "team";
        link.href = team ? data.team : data.home + link.hash;
        if (team) link.setAttribute("aria-current", "page");
      });
      function navigate(event) {
        const link = event.target.closest("a");
        if (link && isPrimaryClick(event)) {
          link.closest("[popover]")?.hidePopover();
          visitAppPage(event, link);
        }
      }
      nav.addEventListener("click", navigate);
      return () => nav.removeEventListener("click", navigate);
    }
    """,
)


def team_url(workspace):
    params = {"ws": workspace} if workspace else {}
    return app_path("team") + ("?" + urlencode(params) if params else "")


def render_team_navigation():
    workspace = st.query_params.get("ws") or st.session_state.get("active_workspace_key")
    params = {"ws": workspace} if workspace else {}
    view = st.session_state.get("_last_view")
    if view in WORKFLOW_VIEWS:
        params["view"] = view
    home = app_path() + ("?" + urlencode(params) if params else "")
    _team_navigation(key="team_navigation", data={"home": home, "team": team_url(workspace)})
