from pathlib import Path
from html import escape
import json

import streamlit as st
import qrcode
from qrcode.image.svg import SvgPathImage
from utils.districts import DISTRICTS
from utils.maharashtra_rabi_rules import DISTRICT_METADATA
from utils.maharashtra_kharif_rules import kharif_coverage
from website.navigation import navbar_css, navbar_html, navigation_js


_assets = Path(__file__).resolve().parent


def landing_html():
    """Generate accessible coverage and evaluation from the same data as the app."""
    kharif = kharif_coverage()
    points, rows = [], []
    for row in kharif["rows"]:
        name = row["District"]
        rabi = DISTRICT_METADATA[name]["covered"]
        west, south, east, north = DISTRICTS[name]
        x = 30 + ((west + east) / 2 - 72.6) * 54
        y = 22 + (22.1 - (south + north) / 2) * 54
        status = int(rabi) + int(row["Covered"])
        fill = ["none", "url(#half)", "#214d37"][status]
        label = escape(name)
        points.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6" stroke="#214d37" stroke-width="2" fill="{fill}"><title>{label}</title></circle>')
        rows.append(f"<tr><th scope='row'>{label}</th><td>{'Covered' if rabi else 'Gap'}</td><td>{row['Status']}</td></tr>")
    svg = ('<svg viewBox="0 0 510 400" role="img" aria-label="Maharashtra district coverage. The table below lists every district.">'
           '<defs><linearGradient id="half"><stop offset="50%" stop-color="#214d37"/><stop offset="50%" stop-color="#f6f5ed"/></linearGradient></defs>'
           + '<g id="district-centers">' + "".join(points) + '</g></svg>')
    table = '<table><thead><tr><th>District</th><th>Rabi</th><th>Kharif</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table>"
    evaluation = json.loads((_assets.parent / "data/evaluation_summary.json").read_text())
    comparison = evaluation["classifier_comparison"]
    metrics = "".join(f'<div><small>{title} · {comparison["test_samples"]} demo samples</small>'
                      f'<strong>{comparison[key]["accuracy"]:.1%}</strong></div>'
                      for key, title in [("heuristic", "Curve matching"), ("random_forest", "RandomForest")])
    summary = f"Of 36 districts, {sum(m['covered'] for m in DISTRICT_METADATA.values())} have Rabi rules and {kharif['covered_districts']} have verified Kharif windows."
    sample_qr = qrcode.make("AgriSense sample field report. Illustrated observation: 20 Feb 2024.",
                            image_factory=SvgPathImage).to_string().decode()
    return ((_assets / "tour.html").read_text(encoding="utf-8")
            .replace("{{navbar}}", navbar_html()).replace("{{sample_qr}}", sample_qr)
            .replace("{{coverage_summary}}", summary).replace("{{coverage_svg}}", svg)
            .replace("{{coverage_table}}", table).replace("{{benchmark}}", metrics))


field_tour = st.components.v2.component(
    "agrisense_field_tour",
    html=landing_html(),
    css=navbar_css + (_assets / "style.css").read_text(encoding="utf-8"),
    js=navigation_js + (_assets / "field.js").read_text(encoding="utf-8"),
)
