import html
from ui.language import tr
import streamlit as st


def _inject_theme_css() -> None:
    st.markdown(
        """
        <style>
        :root {
            color-scheme: light;
            --agri-header-height: 3.75rem;
        }
        .stApp, [data-testid="stAppViewContainer"] {
            background-color: #f6f5ed !important;
            color: #183528 !important;
        }
        header[data-testid="stHeader"] {
            background-color: #f6f5ed !important;
            color: #163322 !important;
        }
        header[data-testid="stHeader"] * {
            color: #163322 !important;
        }
        [data-testid="stSidebar"] {
            background-color: #eeefe4 !important;
            border-right: 1px solid #cdd2c3 !important;
            color: #1c261f !important;
        }
        [data-testid="stSidebar"] h1,
        [data-testid="stSidebar"] h2,
        [data-testid="stSidebar"] h3,
        [data-testid="stSidebar"] p,
        [data-testid="stSidebar"] span,
        [data-testid="stSidebar"] label,
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] * {
            color: #1c261f !important;
        }
        .main .block-container {
            max-width: 1180px;
            padding-top: calc(var(--agri-header-height) + .5rem) !important;
            padding-bottom: 1.5rem;
        }
        [data-testid="stMainBlockContainer"] {
            width: min(90%, 1480px);
            max-width: none;
            padding: calc(var(--agri-header-height) + .5rem) 0 4rem !important;
        }
        h1, h2, h3, h4 {
            color: #183528 !important;
            letter-spacing: -0.035em;
            font-weight: 600;
            margin-top: 0.1rem !important;
            margin-bottom: 0.2rem !important;
        }
        hr {
            margin: 0.3rem 0 !important;
        }
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stMarkdownContainer"] li,
        [data-testid="stWidgetLabel"] p,
        [data-testid="stWidgetLabel"] label,
        [data-testid="stCaptionContainer"] p,
        [data-baseweb="radio"] label,
        [data-baseweb="radio"] label p,
        [data-baseweb="radio"] div,
        [data-baseweb="checkbox"] label p,
        [data-testid="stExpander"] summary,
        [data-testid="stExpander"] summary p,
        [data-testid="stMetricLabel"] *,
        [data-testid="stMetricValue"] * {
            color: #1c261f !important;
        }
        [data-testid="stCaptionContainer"] p {
            color: #4a594e !important;
        }
        [data-testid="stAlert"] {
            border-radius: 14px;
        }
        [data-testid="stAlert"] * {
            color: #1c261f !important;
        }
        [data-testid="stVerticalBlockBorderWrapper"] {
            background-color: #ffffff;
            border-color: #d7e1d9 !important;
        }
        [data-baseweb="select"] > div,
        [data-baseweb="input"] > div,
        [data-testid="stDateInput"] input,
        [data-baseweb="popover"],
        [data-baseweb="menu"],
        [role="listbox"],
        [data-baseweb="calendar"] {
            background-color: #ffffff !important;
            color: #1c261f !important;
            border-color: #c8d5cb !important;
        }
        [data-baseweb="menu"] *,
        [role="listbox"] *,
        [data-baseweb="calendar"] * {
            color: #1c261f !important;
        }
        button[kind="primary"] {
            background-color: #214d37 !important;
            border-color: #214d37 !important;
            color: #ffffff !important;
        }
        button[kind="primary"] * {
            color: #ffffff !important;
        }
        button[kind="secondary"],
        [data-testid="stDownloadButton"] button {
            background-color: #fbfaf4 !important;
            border-color: #b9c8b4 !important;
            color: #163322 !important;
        }
        button[kind="secondary"] *,
        [data-testid="stDownloadButton"] button * {
            color: #163322 !important;
        }
        .agri-hero {
            border-top: 1px solid #cdd2c3;
            padding: clamp(1.2rem, 3vw, 3rem) 0 .5rem;
            scroll-margin-top: calc(var(--agri-header-height) + .25rem);
        }
        .agri-kicker {
            font: 550 .68rem/1.4 ui-monospace, SFMono-Regular, Menlo, monospace;
            text-transform: uppercase;
            letter-spacing: .11em;
            color: #4c644f;
        }
        [data-testid="stMarkdownContainer"] h2.agri-hero-title {
            font-size: clamp(2.4rem, 5vw, 5rem);
            font-weight: 600;
            line-height: 1.03;
            letter-spacing: -.052em;
            padding: .4rem 0;
        }
        .agri-hero-sub {
            font-size: 1rem;
            color: #4f5f52;
            margin: 0;
        }
        .st-key-workflow_navigation [role="radiogroup"] {
            gap: .45rem;
            flex-wrap: wrap;
        }
        .st-key-workflow_navigation label {
            padding: .42rem .8rem;
            border: 1px solid #b9c8b4;
            border-radius: 2rem;
            background: #fbfaf4;
            margin: 0;
        }
        .st-key-workflow_navigation label:has(input:checked) {
            background: #e4ead7;
            border-color: #698063;
        }
        .agri-field-ribbon {
            background: #edf5ef;
            border: 1px solid #bfd4c5;
            border-radius: 8px;
            padding: 0.35rem 0.75rem;
            margin: 0.2rem 0 0.35rem 0;
            font-size: 0.88rem;
            color: #163322;
        }
        .agri-badge {
            display: inline-block;
            padding: 0.16rem 0.55rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
            border: 1px solid transparent;
        }
        .agri-badge-good { background: #e6f4ea; color: #165934; border-color: #b7dec3; }
        .agri-badge-warn { background: #fef3c7; color: #92400e; border-color: #fcd34d; }
        .agri-badge-bad  { background: #fee2e2; color: #991b1b; border-color: #fca5a5; }
        .agri-badge-info { background: #eef2f6; color: #2b3a4a; border-color: #cbd5e1; }
        iframe[title*="streamlit_folium"] {
            width: 100% !important;
            max-width: 100% !important;
            border-radius: 10px;
        }
        @media (max-width: 768px) {
            html, body, .stApp, .main, .main .block-container {
                overflow-x: hidden !important;
                max-width: 100vw !important;
            }
            .main .block-container {
                padding: calc(var(--agri-header-height) + .5rem) 0.75rem 2rem !important;
            }
            [data-testid="stHorizontalBlock"] {
                flex-wrap: wrap !important;
                gap: 0.65rem !important;
            }
            [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
                width: 100% !important;
                flex: 1 1 100% !important;
                min-width: 0 !important;
            }
            [data-baseweb="radio"] [role="radiogroup"] {
                flex-wrap: wrap !important;
                gap: 0.45rem !important;
            }
            button, [data-testid="stDownloadButton"] button {
                white-space: normal !important;
                height: auto !important;
                min-height: 2.5rem !important;
                line-height: 1.25 !important;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _badge_class_for_status(status_text: str) -> str:
    low = (status_text or "").lower()
    if any(w in low for w in ("suitable", "clear", "live", "low")):
        return "agri-badge-good"
    if any(w in low for w in ("not in", "outside", "insufficient", "high")):
        return "agri-badge-bad"
    if any(w in low for w in ("marginal", "depends", "caution", "medium", "fallback")):
        return "agri-badge-warn"
    return "agri-badge-info"


def _badge_html(text: str) -> str:
    cls = _badge_class_for_status(text)
    return f'<span class="agri-badge {cls}">{html.escape(tr(str(text)))}</span>'
