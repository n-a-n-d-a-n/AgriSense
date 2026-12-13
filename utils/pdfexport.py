"""
Turns a report_markdown string + a bit of metadata into a downloadable
PDF, so the app's output is a shareable deliverable rather than just a
webpage. Deliberately simple (no external markdown-to-PDF dependency
beyond fpdf2) — good enough for the headers/bullets/paragraphs the
Report Agent actually produces.

Does its own word-wrapping with cell() rather than relying on fpdf2's
multi_cell() auto-wrap, which has a known bug in some fpdf2 versions
("Not enough horizontal space to render a single character",
py-pdf/fpdf2#1250 / #1831, fixed in 2.8.8+) that can raise even on
short, plain ASCII lines. Wrapping manually sidesteps it regardless of
which fpdf2 version is installed.
"""
from fpdf import FPDF


def farmer_pdf(record, assessment, url, language="en"):
    """Single A4 sheet with a parcel sketch and QR for a read-only record."""
    from pathlib import Path
    from PIL import Image, ImageDraw
    from shapely.geometry import shape
    import qrcode
    from agents.report_validator import validate_report
    from utils.i18n import translate

    t = lambda key: translate(key, language)
    pdf = FPDF()
    pdf.add_page()
    pdf.add_font("Field", fname=str(Path(__file__).resolve().parents[1] / "assets/fonts/NotoSansDevanagari.ttf"))
    pdf.set_text_shaping(True)
    pdf.set_text_color(33, 77, 55)
    pdf.set_font("Field", size=22)
    pdf.cell(0, 16, f"AgriSense | {t('Field report')}", new_x="LMARGIN", new_y="NEXT")
    poly = shape(record["polygon_geojson"])
    left, bottom, right, top = poly.bounds
    import math
    lon_factor = math.cos(math.radians((top + bottom) / 2))
    scale = 220 / max((right - left) * lon_factor, top - bottom)
    sketch = Image.new("RGB", (250, 250), "#f6f5ed")
    pen = ImageDraw.Draw(sketch)
    for part in getattr(poly, "geoms", (poly,)):
        for ring, fill in [(part.exterior, "#aac294"), *((r, "#f6f5ed") for r in part.interiors)]:
            pen.polygon([(15 + (x - left) * lon_factor * scale, 15 + (top - y) * scale)
                         for x, y, *_ in ring.coords], fill=fill, outline="#214d37")
    pdf.image(sketch, x=12, y=35, w=67)
    pdf.image(qrcode.make(url).convert("RGB"), x=138, y=35, w=57)
    pdf.set_y(108)
    pdf.set_font("Field", size=12)
    values = [(t("Field report"), record.get("field_id")), (t("Actual crop planted"), record.get("actual_crop")),
              (t("Actual sowing date"), record.get("actual_sowing_date")),
              (t("Intended sowing date"), (record.get("planned_context") or {}).get("planned_sowing_date")),
              (t("Observation date"), (assessment or {}).get("primary_acquisition_date"))]
    for label, value in values:
        pdf.cell(0, 9, f"{label}: {str(value or '—')[:65]}", new_x="LMARGIN", new_y="NEXT")
    if assessment and assessment.get("execution_mode") != "live":
        _write_wrapped(pdf, t("Illustration only; not a satellite measurement."))
    for text in (t("Verify conditions in the field."), t("Compare the image date with the sowing date."),
                 t("Scan the QR code to view the shared record.")):
        if validate_report(text, {})["is_valid"]:
            pdf.ln(4)
            _write_wrapped(pdf, text)
    return bytes(pdf.output())


def _clean(text: str) -> str:
    # Core PDF fonts are latin-1 only; strip characters that would break
    # rendering (emoji, curly quotes from LLM output, etc.) rather than crash.
    return text.replace("’", "'").replace("‘", "'").replace("—", "-").encode(
        "latin-1", "ignore"
    ).decode("latin-1")


def _write_wrapped(pdf: FPDF, text: str, line_height: float = 6) -> None:
    """Writes `text` to the current position, wrapping at word boundaries
    to fit within the page's printable width, using cell() line-by-line
    instead of multi_cell()'s internal (occasionally buggy) wrapper."""
    if not text:
        pdf.ln(line_height)
        return

    effective_width = pdf.w - pdf.l_margin - pdf.r_margin
    line = ""
    for word in text.split(" "):
        candidate = f"{line} {word}".strip()
        if pdf.get_string_width(candidate) <= effective_width or not line:
            line = candidate
        else:
            pdf.cell(0, line_height, line, new_x="LMARGIN", new_y="NEXT")
            line = word

        # A single word wider than the whole line (long URL/token) — hard
        # break it character by character so we never hand cell() text
        # that can't fit, whatever the wrap outcome above was.
        while pdf.get_string_width(line) > effective_width and len(line) > 1:
            cut = len(line)
            while cut > 1 and pdf.get_string_width(line[:cut]) > effective_width:
                cut -= 1
            pdf.cell(0, line_height, line[:cut], new_x="LMARGIN", new_y="NEXT")
            line = line[cut:]

    if line:
        pdf.cell(0, line_height, line, new_x="LMARGIN", new_y="NEXT")


def build_pdf(report_markdown: str, meta: dict) -> bytes:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 16)
    crop_type = str(meta.get("crop_type", "")).lower()
    if crop_type in ("uncertain", "no_crop") or "surface assessment" in report_markdown.lower():
        title = "Surface Assessment - Maharashtra"
    else:
        title = "Crop Health Report - Maharashtra"
    _write_wrapped(pdf, _clean(title), line_height=10)

    pdf.set_font("Helvetica", "", 10)
    meta_line = (
        f"District: {meta.get('district', '-')}   "
        f"Season: {meta.get('season', '-')}   "
        f"Crop/Surface: {'No Crop (Non-Agricultural Ground)' if str(meta.get('crop_type', '-')).lower() == 'no_crop' else meta.get('crop_type', '-')}   "
        f"Generated: {meta.get('generated_at', '-')}"
    )
    _write_wrapped(pdf, _clean(meta_line), line_height=6)
    pdf.ln(4)

    for raw_line in report_markdown.splitlines():
        line = raw_line.strip()
        if not line:
            pdf.ln(3)
            continue
        if line.startswith("### "):
            pdf.set_font("Helvetica", "B", 12)
            _write_wrapped(pdf, _clean(line[4:]), line_height=7)
            pdf.set_font("Helvetica", "", 10)
        elif line.startswith("## "):
            pdf.set_font("Helvetica", "B", 14)
            _write_wrapped(pdf, _clean(line[3:]), line_height=8)
            pdf.set_font("Helvetica", "", 10)
        elif line.startswith("- "):
            _write_wrapped(pdf, _clean(f"  - {line[2:]}"), line_height=6)
        elif line.startswith("*") and line.endswith("*") and len(line) > 1:
            pdf.set_font("Helvetica", "I", 9)
            _write_wrapped(pdf, _clean(line.strip("*")), line_height=6)
            pdf.set_font("Helvetica", "", 10)
        else:
            _write_wrapped(pdf, _clean(line.replace("**", "")), line_height=6)

    out = pdf.output()
    return bytes(out)
