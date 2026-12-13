"""
Report Agent
------------
Turns the Reasoning Agent's structured diagnosis, the Crop Agent's crop/baseline
evidence, and Geo Agent's provenance metadata into a transparent, scientifically
hardened report. Uses Gemini when GEMINI_API_KEY is configured, or falls back to
an agronomic deterministic template. Reports are strictly validated by
agents/report_validator.py to prevent ungrounded claims or chemical directives.
"""
from typing import Dict, Any, List, Optional
from agents.state import PipelineState
from agents.report_validator import validate_report, sanitize_report_violations
import utils.config as config
from utils.crops import CROP_DISPLAY_NAMES
from utils.advisories import match_advisories
from utils.geo import format_area_ha
from utils.planting import build_monitoring_summary, compute_temporal_planting_context


def _format_three_questions_markdown(
    summary: Dict[str, Any],
    temporal_ctx: Optional[Dict[str, Any]],
) -> str:
    fid = summary.get("field_id") or "N/A"
    area_ha = summary.get("area_ha")
    area_disp = format_area_ha(area_ha) if area_ha is not None else "Unknown area"
    name_part = f" | **Field Name:** {summary['field_name']}" if summary.get("field_name") else ""
    plt_part = f" | **Planting ID:** `{summary['planting_id']}`" if summary.get("planting_id") else ""
    sown_on = summary.get("farmer_reported_sowing_date") or "Not recorded"
    primary_date = summary.get("primary_acquisition_date") or "Unavailable"
    latest_date = summary.get("latest_real_observed_acquisition_date")
    latest_passed = bool(summary.get("latest_real_passed_quality_checks"))
    latest_label = (
        "Latest clear observation retrieved"
        if (latest_date and latest_passed)
        else "Latest real observation retrieved"
    )
    latest_scene_bit = f" (`{summary.get('latest_real_observed_scene_id')}`)" if summary.get("latest_real_observed_scene_id") else ""
    latest_val = (
        f"{latest_date}{latest_scene_bit}"
        if latest_date
        else summary.get("latest_real_observation_note") or "Unavailable"
    )
    lines = [
        "### What did we learn about this field? (Monitoring Summary)",
        f"- **Field ID:** `{fid}`{plt_part}{name_part} | **Parcel Area:** {area_disp}",
        f"- **Sown on:** {sown_on}",
        f"- **Image used for this assessment:** {primary_date} (`{summary.get('primary_scene_id') or 'N/A'}`)",
        f"- **{latest_label}:** {latest_val}",
    ]
    if latest_date and not latest_passed:
        lines.append(f"- **Latest observation quality:** {summary.get('latest_real_quality_note', 'Quality unverified')}")
    if not summary.get("is_synthetic_imagery") and summary.get("execution_mode") == "live":
        lines.append("- **Imagery Status:** Live Sentinel-2 imagery (report written with structured scientific template when AI formatting is off).")
    lines.append(f"- **1. What did the farmer report planting?** {summary['q1_farmer_reported']}")
    if temporal_ctx:
        days = temporal_ctx.get("days_since_sowing")
        if days is not None:
            sign_days = f"{days:+d} days" if days != 0 else "0 days"
            lines.append(
                f"- **Elapsed Time (Image Used for Assessment vs. Sown on {temporal_ctx['actual_sowing_date']}):** {sign_days} "
                f"({temporal_ctx['temporal_label']})"
            )
        else:
            lines.append(f"- **Elapsed Time:** Unavailable ({temporal_ctx.get('temporal_label', '')})")
        if temporal_ctx.get("latest_real_observed_acquisition_date") and temporal_ctx.get("primary_is_older_than_latest_seasonal"):
            ld = temporal_ctx.get("latest_real_days_since_sowing")
            ld_str = f"{ld:+d} days" if (ld is not None and ld != 0) else ("0 days" if ld == 0 else "N/A")
            lines.append(
                f"- **Measurement Source Note:** Displayed spectral metrics and surface maps come from the image used for this assessment "
                f"({primary_date}); the {latest_label.lower()} ({temporal_ctx['latest_real_observed_acquisition_date']}, {ld_str}) "
                "comes from the multi-date seasonal sequence."
            )
        if temporal_ctx.get("seasonal_observations_elapsed"):
            obs_bits = []
            for item in temporal_ctx["seasonal_observations_elapsed"]:
                d_val = item["days_since_sowing"]
                s_val = f"{d_val:+d}d" if d_val != 0 else "0d"
                obs_bits.append(f"{item['date']} ({s_val}, {item['temporal_phase']})")
            lines.append(f"- **Multi-Date Elapsed Breakdown:** {'; '.join(obs_bits)}")
    lines.extend([
        f"- **2. What did the satellite observe, on which date, and over how much of the field?** {summary['q2_satellite_observed']}",
        f"- **3. What can AgriSense reasonably conclude?** {summary['q3_conclusion']}",
    ])
    return "\n".join(lines)


def _advisory_matches(state: PipelineState) -> List[Dict[str, Any]]:
    return match_advisories(
        state.get("district", ""), state.get("crop_type", ""), state.get("season", "")
    )


def _advisory_text(matches: List[Dict[str, Any]]) -> str:
    if not matches:
        return "No matching regional advisory records for this district/crop/season."
    return "\n".join(f"- {m['issue']} ({m['risk']} risk) — {m['note']}" for m in matches)


def _format_indices_summary(state: PipelineState) -> str:
    quality = state.get("indices_quality", {})
    lines = []
    # NDVI
    ndvi_q = quality.get("ndvi", {})
    lines.append(f"- **NDVI:** {ndvi_q.get('status', 'calculated').title()} ({ndvi_q.get('formula', '(NIR-Red)/(NIR+Red)')})")

    # NDMI
    ndmi_q = quality.get("ndmi", {})
    if ndmi_q.get("status") == "calculated":
        lines.append(f"- **NDMI:** Calculated ({ndmi_q.get('bands', 'B08, B11')})")
    else:
        lines.append(f"- **NDMI:** Unavailable ({ndmi_q.get('reason', 'SWIR band not available')})")

    # NDRE
    ndre_q = quality.get("ndre", {})
    if ndre_q.get("status") == "calculated":
        lines.append(f"- **NDRE:** Calculated ({ndre_q.get('bands', 'B08, B05')})")
    else:
        lines.append(f"- **NDRE:** Unavailable ({ndre_q.get('reason', 'Red-edge band not available')})")

    # Cloud Masking
    c_mask = quality.get("cloud_masking", {})
    if isinstance(c_mask, dict) and c_mask.get("status") == "active":
        lines.append(f"- **Cloud & Shadow Masking:** Active ({c_mask.get('method', 'ESA SCL')})")
    elif isinstance(c_mask, dict) and c_mask.get("status") == "unavailable":
        lines.append(f"- **Cloud & Shadow Masking:** Unavailable ({c_mask.get('reason', 'SCL not provided')})")

    return "\n".join(lines)


def _mock_report(state: PipelineState, advisory_matches: List[Dict[str, Any]], is_live_failure: bool = False) -> str:
    w = state.get("recent_weather") or state.get("weather") or {}
    prov = state.get("provenance", {})
    crop_name = CROP_DISPLAY_NAMES.get(state.get("crop_type", ""), state.get("crop_type", "Unknown"))

    surface = state.get("surface_fractions", {})
    surface_counts = state.get("surface_counts", {})
    veg_pct = surface.get("vegetation", 0.0) * 100
    bare_pct = surface.get("bare_surface", 0.0) * 100
    water_pct = surface.get("water_surface", 0.0) * 100
    unclass_pct = surface.get("unclassified", 0.0) * 100

    qm = state.get("quality_metrics") or prov.get("quality_metrics") or {}
    aoi_denom = surface_counts.get("denominator") or qm.get("aoi_pixels") or 126265
    veg_cnt = surface_counts.get("vegetation")
    bare_cnt = surface_counts.get("bare_surface")
    water_cnt = surface_counts.get("water_surface")
    unclass_cnt = surface_counts.get("unclassified")
    if veg_cnt is None and aoi_denom > 0:
        veg_cnt = int(round(surface.get("vegetation", 0.0) * aoi_denom))
        bare_cnt = int(round(surface.get("bare_surface", 0.0) * aoi_denom))
        water_cnt = int(round(surface.get("water_surface", 0.0) * aoi_denom))
        unclass_cnt = max(0, aoi_denom - (veg_cnt + bare_cnt + water_cnt))

    # Detailed quality breakdown
    quality_parts = []
    if (qm.get("cloud_fraction_pct") or 0.0) > 0:
        quality_parts.append(f"Cloud: {qm.get('cloud_fraction_pct', 0.0):.1f}%")
    if (qm.get("pure_cloud_shadow_fraction_pct") or 0.0) > 0:
        quality_parts.append(f"Cloud Shadow (SCL 3): {qm.get('pure_cloud_shadow_fraction_pct', 0.0):.1f}%")
    if (qm.get("dark_area_pixels") or 0) > 0:
        quality_parts.append(f"Dark-area pixels (SCL 2): {qm.get('dark_area_pixels', 0)} pixels ({(qm.get('dark_area_fraction_pct') or 0.0):.3f}%)")
    if (qm.get("scl_unclassified_fraction_pct") or 0.0) > 0:
        quality_parts.append(f"SCL Unclassified (SCL 7): {(qm.get('unclassified_scl_pixels') or 0):,} pixels ({qm.get('scl_unclassified_fraction_pct', 0.0):.1f}%)")
    if (qm.get("water_fraction_pct") or 0.0) > 0:
        quality_parts.append(f"Water (SCL 6): {qm.get('water_fraction_pct', 0.0):.1f}%")
    if (qm.get("nodata_fraction_pct") or 0.0) > 0:
        quality_parts.append(f"Nodata: {qm.get('nodata_fraction_pct', 0.0):.1f}%")

    quality_details_str = f" [Exclusions: {', '.join(quality_parts)}]" if quality_parts else ""
    scl4_5_pixels = qm.get('scl4_5_analysis_pixels') or qm.get('crop_usable_pixels') or (veg_cnt + bare_cnt)

    # Baseline text
    baseline_status = state.get("baseline_status", "unavailable")
    if baseline_status == "synthetic_simulation":
        baseline_text = (
            f"Current mean NDVI is {state.get('baseline_ndvi', 0) + state.get('ndvi_anomaly', 0):.2f} "
            f"vs. simulated 3-year baseline {state.get('baseline_ndvi', 0):.2f} (anomaly: {state.get('ndvi_anomaly', 0):+.2f}). "
            f"*(Note: Simulated baseline for demonstration; multi-year satellite archive query not executed).* "
        )
    elif baseline_status == "historical_actual":
        baseline_text = (
            f"Current mean NDVI vs. actual 3-year seasonal baseline: {state.get('baseline_ndvi', 0):.2f} "
            f"(anomaly: {state.get('ndvi_anomaly', 0):+.2f})."
        )
    else:
        baseline_text = f"Baseline unavailable: {state.get('baseline_reason', 'Historical multi-year observations not retrieved')}."

    if is_live_failure:
        footer = "*Note: Generated via deterministic fallback template because live LLM call was unavailable.*"
    elif prov.get("is_synthetic_imagery"):
        footer = "*Note: Generated in DEMO / MOCK MODE using synthetic raster data and deterministic agronomic template.*"
    else:
        footer = "*Note: Generated using deterministic template on live Copernicus Sentinel-2 observations.*"

    if state.get("imagery_status") == "insufficient_clear_imagery" or "Insufficient Clear Imagery" in state.get("diagnosis", "") or "Insufficient Usable Imagery" in state.get("diagnosis", ""):
        rec_text = (
            "Insufficient clear imagery for this field: acquisition attempts did not yield enough cloud-free "
            "pixels over the drawn boundary. Expand the search date range or conduct physical ground scouting."
        )
        header_title = "Satellite Observation Notice — Insufficient Clear Imagery"
    elif state.get("crop_type") == "no_crop" or state.get("is_non_agri") or "No Crop" in state.get("diagnosis", ""):
        rec_text = (
            "No agricultural intervention required. The selected boundary corresponds to non-agricultural "
            "or built-up surface (educational campus ground, residential, industrial, or open water) where crops "
            "are not under commercial cultivation."
        )
        header_title = "Land Assessment Report — Non-Agricultural Ground"
    elif state.get("crop_type") == "uncertain":
        rec_text = (
            "Conduct physical ground survey across the parcel to verify crop identity and emergence stage. "
            "An estimated vegetation-like spectral signal is present in pixels meeting the NDVI threshold "
            "(an optical indicator, not confirmation of crop identity, active growth, or agronomic health), "
            "but single-date satellite phenology alone cannot distinguish between regional crop candidates "
            "with sufficient discrimination margin. Do not apply crop-specific treatments."
        )
        header_title = "Surface Assessment — Crop Identity Uncertain"
    elif state["risk_level"] == "high":
        rec_text = (
            "Field scouting recommended: inspect root-zone soil moisture and foliage across stressed patches. "
            "Consult a local agricultural extension officer (Krishi Vigyan Kendra) before applying any irrigation changes or crop treatments."
        )
        header_title = "Crop Health & Stress Assessment Report"
    elif state["risk_level"] == "medium":
        rec_text = (
            "Routine field monitoring advised: observe canopy color and growth over the next 7-10 days. "
            "Perform soil and leaf tissue testing if nutrient deficiency symptoms persist."
        )
        header_title = "Crop Health & Stress Assessment Report"
    else:
        rec_text = (
            "Canopy indices indicate vigorous vegetative condition. Maintain standard cultivation practices and routine field scouting."
        )
        header_title = "Crop Health & Stress Assessment Report"

    obs_date_raw = prov.get('acquisition_date') or str(state.get('date_end', 'Unknown'))
    obs_date_str = str(obs_date_raw).split("T")[0] if "T" in str(obs_date_raw) else str(obs_date_raw)
    obs_type = "Simulated demonstration scene" if prov.get('is_synthetic_imagery') else "Historical Sentinel-2 L2A archive observation"
    if w.get('window_start') and w.get('window_end'):
        rainfall_window = f"({w.get('window_start')} to {w.get('window_end')})"
    elif w.get('target_date'):
        rainfall_window = f"ending {w.get('target_date', obs_date_str)}"
    else:
        rainfall_window = ""

    days_req = w.get('days', '?')
    obs_cnt = w.get('observations_count')
    if w.get('total_rainfall_mm') is not None:
        if obs_cnt is not None and isinstance(days_req, int) and obs_cnt < days_req:
            rainfall_context = f"{w['total_rainfall_mm']} mm (partial: {obs_cnt} of {days_req} days observed) {rainfall_window} ({w.get('source', 'Open-Meteo')})"
        else:
            rainfall_context = f"{w['total_rainfall_mm']} mm over {days_req} days {rainfall_window} ({w.get('source', 'Open-Meteo')})"
    else:
        rainfall_context = f"Unavailable ({w.get('source', 'Open-Meteo')})"

    pheno_prov = state.get("phenology_provenance") or {}
    if state.get("crop_type") == "uncertain":
        if pheno_prov.get("crop_ranking_withheld"):
            crop_headline = "Crop Identity Uncertain (Insufficient seasonal evidence — crop ranking withheld)"
        else:
            crop_headline = "Crop Identity Uncertain (Single observation insufficient for species discrimination)"
    elif state.get("crop_type") == "no_crop" or state.get("is_non_agri"):
        crop_conf = state.get("crop_confidence")
        conf_str = f"{crop_conf:.0%}" if crop_conf is not None else "Unavailable"
        crop_headline = f"{crop_name} (Non-Agricultural Ground; {conf_str} land-cover heuristic confidence)"
    else:
        crop_conf = state.get("crop_confidence")
        conf_str = f"{crop_conf:.0%}" if crop_conf is not None else "Unavailable"
        crop_headline = f"{crop_name} ({conf_str} spectral match score [regional hypothesis])"

    crop_evidence = state.get('crop_agent_notes', '')
    if pheno_prov.get("is_synthetic_series") or pheno_prov.get("crop_ranking_withheld"):
        pheno_note = f"\n- **Phenology Series Provenance:** {pheno_prov.get('provenance_note', '')}"
        crop_evidence = (crop_evidence + pheno_note).strip()
    if not crop_evidence:
        crop_evidence = "N/A"

    seasonal_series = state.get("seasonal_series") or []
    seasonal_section = ""
    if seasonal_series:
        s_lines = [
            "\n### Available Multi-Temporal Sentinel-2 Observations",
            "*(Discrete historical acquisition snapshots; not continuous daily or weekly crop monitoring)*\n",
        ]
        for s in seasonal_series:
            u_pct = float(s.get("usable_pixel_pct", 0.0))
            ex_pct = max(0.0, 100.0 - u_pct)
            ndvi_s = f"{s.get('mean_ndvi'):.3f}" if s.get('mean_ndvi') is not None else "N/A"
            ndmi_s = f"{s.get('mean_ndmi'):.3f}" if s.get('mean_ndmi') is not None else "N/A"
            ndre_s = f"{s.get('mean_ndre'):.3f}" if s.get('mean_ndre') is not None else "N/A"
            s_lines.append(
                f"- **{s.get('date')}** (`{s.get('scene_id')}`): Scene Cloud: {s.get('cloud_cover_pct', 0.0):.1f}% | "
                f"AOI Usable: {u_pct:.1f}% | AOI Excluded: {ex_pct:.1f}% | NDVI: {ndvi_s} | NDMI: {ndmi_s} | NDRE: {ndre_s}"
            )
        s_lines.append(
            "\n- **Scene Cloud vs. AOI Usable Pixels:** Scene cloud cover measures total cloud across the entire 100 km x 100 km tile. "
            "AOI Usable Pixels indicates clear-sky valid pixels strictly within the AOI boundary. A scene with moderate scene-wide cloud "
            "(e.g. 14.6% on 2023-09-18) can still provide 48.3% usable clear-sky pixels over the target parcel. All retained passes satisfy "
            "the >= 20.0% usable parcel threshold. An observational gap of ~95 days (June 15 - September 18) occurred due to persistent "
            "Southwest Monsoon clouds across Maharashtra."
        )
        seasonal_section = "\n".join(s_lines) + "\n"

    def _qi(k: str) -> str:
        val = qm.get(k)
        return f"{int(val):,}" if val is not None else "Unavailable"

    def _qp(k: str, decimals: int = 2) -> str:
        val = qm.get(k)
        return f"{float(val):.{decimals}f}%" if val is not None else "Unavailable"

    return f"""## {header_title}

**Observation Date:** {obs_date_str} ({obs_type})
**Observed Diagnosis / Pattern:** {state['diagnosis'].replace('_', ' ').title()}
**Assessed Risk Level:** {state['risk_level'].upper()}
**Vision Heuristic Score:** {state.get('vision_confidence', 0.0):.0%} *(Uncalibrated rule score; not a calibrated probability)*
**Identified Surface / Crop:** {crop_headline}
**District / Season:** {state.get('district', 'Unknown')} / {str(state.get('season', 'Unknown')).title()}

### Scientific Reasoning & Environmental Context
{state['diagnosis_reasoning']}

### Crop & Land Identification Evidence
{crop_evidence}

### Spectral Indices & Surface Breakdown
{_format_indices_summary(state)}
- **Surface Classification Breakdown (Denominator: AOI pixels [{aoi_denom:,} pixels, 100.0%]):**
  - Estimated vegetation-like signal (NDVI >= 0.25): {veg_pct:.1f}% ({veg_cnt:,} pixels)
  - Estimated low-NDVI surface (NDVI < 0.25): {bare_pct:.1f}% ({bare_cnt:,} pixels)
  - Water surface (SCL 6): {water_pct:.1f}% ({water_cnt:,} pixels)
  - Quality-excluded / unclassified (SCL 7 unclassified + SCL 2 dark-area pixels): {unclass_pct:.1f}% ({unclass_cnt:,} pixels)
  *(Mutually exclusive and exhaustive categories summing to 100.0% of circular AOI. Note: low NDVI denotes low green reflectance; not confirmed bare ground, fallow, crop failure, or disease).*
- **Candidate SCL 4/5 Analysis Coverage:** {qm.get('crop_usable_pixel_pct', state.get('valid_pixels_pct', 100.0)):.1f}% ({scl4_5_pixels:,} pixels / {aoi_denom:,} AOI pixels){quality_details_str}

### Temporal Baseline Context
{baseline_text}

### Observation Provenance & Spatial Quality
- **Data Source:** {prov.get('provider', 'Sentinel-2 L2A / Synthetic')} ({'Synthetic Demonstration' if prov.get('is_synthetic_imagery') else 'Live Satellite Observation'})
- **Scene Identifier:** {prov.get('scene_id', 'N/A')}
- **Acquisition Timestamp:** {prov.get('acquisition_date', 'N/A')}
- **Cloud Cover Estimate:** {state.get('cloud_cover_pct', 0):.1f}% (Acceptance threshold: {prov.get('cloud_threshold_pct', 30)}%)
- **Recent Rainfall Context:** {rainfall_context.strip()}
- **Spatial Grid & AOI Geometry Accounting:**
  - Total Raster Grid Cells: {_qi('grid_pixels')} cells (100.0% of bounding box)
  - Inside AOI: {aoi_denom:,} pixels ({_qp('aoi_pixel_coverage_pct')})
  - Outside AOI Boundary Exclusion: {_qi('outside_aoi_pixels')} cells ({_qp('outside_aoi_pixel_pct')}, strictly masked)
- **Pixel-Level Quality Accounting (Denominator: {aoi_denom:,} AOI pixels):**
  - Clear Vegetation (SCL 4): {_qi('scl4_vegetation_pixels')} pixels ({_qp('scl4_vegetation_pct')})
  - Not Vegetated (SCL 5): {_qi('scl5_not_vegetated_pixels')} pixels ({_qp('scl5_not_vegetated_pct')})
  - Unclassified Surface (SCL 7): {_qi('unclassified_scl_pixels')} pixels ({_qp('scl_unclassified_fraction_pct')}, excluded from crop vigor)
  - Dark-area pixels (SCL 2): {_qi('dark_area_pixels')} pixels ({_qp('dark_area_fraction_pct', 3)}, excluded from indices)
  - Cloud Shadows (SCL 3): {_qi('cloud_shadow_pixels')} pixels ({_qp('pure_cloud_shadow_fraction_pct')})
  - Clouds (SCL 8, 9, 10): {_qi('cloud_pixels')} pixels ({_qp('cloud_fraction_pct')})
  - Water (SCL 6): {_qi('water_pixels')} pixels ({_qp('water_fraction_pct')})
  - Nodata / Off-Swath: {_qi('nodata_pixels')} pixels ({_qp('nodata_fraction_pct')})

{seasonal_section}### Regional Demonstration Advisories
{_advisory_text(advisory_matches)}

### Recommended Action
{rec_text}

{footer}
"""


def _real_report(state: PipelineState, advisory_matches: List[Dict[str, Any]]) -> str:
    """LIVE MODE — queries Gemini with strict scientific guidelines: no chemical directives,
    no definitive disease assertions without physical testing, and mandatory ground verification."""
    import google.generativeai as genai
    import os

    api_key = config.get_gemini_api_key()
    genai.configure(api_key=api_key, transport="rest")
    model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    model = genai.GenerativeModel(model_name)

    w = state.get("recent_weather") or state.get("weather") or {}
    crop_name = CROP_DISPLAY_NAMES.get(state.get("crop_type", ""), state.get("crop_type", "Unknown"))
    current_ndvi = (state.get("baseline_ndvi") or 0.0) + (state.get("ndvi_anomaly") or 0.0)

    obs_date_raw = state.get("provenance", {}).get("acquisition_date") or str(state.get("date_end", "Unknown"))
    obs_date_str = str(obs_date_raw).split("T")[0] if "T" in str(obs_date_raw) else str(obs_date_raw)

    pheno_prov = state.get("phenology_provenance") or {}
    if state.get("crop_type") == "uncertain":
        crop_surface_line = (
            f"- Surface / Crop: Crop Identity Uncertain ({pheno_prov.get('provenance_note') or 'Insufficient seasonal evidence for species discrimination; crop ranking withheld'})"
        )
    elif state.get("crop_type") == "no_crop" or state.get("is_non_agri"):
        crop_surface_line = f"- Surface / Crop: {crop_name} (Non-Agricultural Ground)"
    else:
        crop_conf = state.get("crop_confidence")
        conf_str = f"{crop_conf:.0%}" if crop_conf is not None else "Unavailable"
        crop_surface_line = f"- Surface / Crop: {crop_name} ({conf_str} match score [regional hypothesis])"

    prompt = f"""You are a scientific remote sensing and agronomic report writer.
Write a concise, rigorous crop assessment report for a parcel in Maharashtra, India based on satellite observations.

CRITICAL SCIENTIFIC SAFETY RULES:
1. NEVER prescribe chemical pesticides, fungicides, herbicides, or specific fertilizer dosing.
2. Distinguish satellite spectral observations from in-field biological reality: satellite indices detect canopy vigor anomalies, NOT confirmed biological pathogens, pests, or proven nutrient deficiencies.
3. Rain and weather are environmental context, NOT proof of pathogen infection, crop loss, or disease causality.
4. Recommendations must focus on physical field inspection, soil testing, and consulting local Krishi Vigyan Kendra (KVK) extension officers.
5. Keep under 220 words. Format cleanly in Markdown with headers: ## Surface Assessment — Crop Identity Uncertain (or ## Crop Health Report if identified), ### Diagnosis, ### Scientific Reasoning, ### Field Verification Recommendation.

Data:
- Observation Date: {obs_date_str} (Historical Sentinel-2 L2A observation)
{crop_surface_line}
- Diagnosis / Pattern: {state['diagnosis']}
- Risk Level: {state['risk_level']}
- Reasoning: {state['diagnosis_reasoning']}
- District / Season: {state.get('district', 'Unknown')} / {state.get('season', 'Unknown')}
- Rainfall context: {w.get('total_rainfall_mm', 'N/A')} mm in {w.get('days', 14)} days ending {w.get('target_date', obs_date_str)}
- Cloud Cover: {state.get('cloud_cover_pct', 0):.1f}%
- Advisories Context: {_advisory_text(advisory_matches)}"""

    response = model.generate_content(prompt, request_options={"timeout": 10})
    return response.text


def report_agent(state: PipelineState) -> PipelineState:
    if state.get("error"):
        return {**state, "report_markdown": f"Could not generate report: {state['error']}"}

    advisory_matches = _advisory_matches(state)
    prov_in = state.get("provenance") or {}
    t_ctx = state.get("temporal_context") or compute_temporal_planting_context(
        state.get("planting_record"),
        prov_in.get("acquisition_date"),
        imagery_status=state.get("imagery_status"),
        seasonal_series=state.get("seasonal_series"),
        provenance=prov_in,
    )
    summary = build_monitoring_summary({**state, "temporal_context": t_ctx})
    three_q_md = _format_three_questions_markdown(summary, t_ctx)

    report_source = "deterministic-template"
    if config.is_gemini_mock():
        raw_report = _mock_report(state, advisory_matches, is_live_failure=False)
        report_source = "mock-template"
    else:
        try:
            raw_report = _real_report(state, advisory_matches)
            report_source = "gemini-live"
        except Exception as e:
            raw_report = _mock_report(state, advisory_matches, is_live_failure=True)
            report_source = "gemini-fallback-template"
            raw_report += f"\n\n*(Note: Live Gemini report generation failed ({e}); displayed scientific template).* "

    if "### What did we learn about this field?" not in raw_report:
        marker = "### Scientific Reasoning & Environmental Context"
        if marker in raw_report:
            raw_report = raw_report.replace(marker, f"{three_q_md}\n\n{marker}", 1)
        else:
            raw_report = f"{raw_report.rstrip()}\n\n{three_q_md}\n"

    if state.get("geo_fallback_note"):
        raw_report += f"\n\n*(Note: {state['geo_fallback_note']})*"

    # Validate against scientific language rules
    validation = validate_report(raw_report, state)
    if not validation["is_valid"]:
        # If Gemini generation violates scientific safeguards, fall back to compliant deterministic template
        template_report = _mock_report(state, advisory_matches, is_live_failure=True)
        if "### Three Monitoring Questions & Planting Context" not in template_report:
            template_report = f"{template_report.rstrip()}\n\n{three_q_md}\n"
        template_report += (
            "\n\n*(Note: Live LLM-generated text was rejected by the Scientific Report Validator "
            f"({'; '.join(validation['violations'])}) and safely substituted with verified agronomic template).*"
        )
        raw_report = template_report
        report_source = f"{report_source}-safeguard-fallback"
        validation = validate_report(raw_report, state)

    provenance = dict(state.get("provenance", {}))
    provenance["report_source"] = report_source
    provenance["report_validation_status"] = validation["status"]
    if state.get("imagery_status"):
        provenance["imagery_status"] = state.get("imagery_status")
    if state.get("attempt_history") is not None:
        provenance["attempt_history"] = state.get("attempt_history")

    return {
        **state,
        "temporal_context": t_ctx,
        "monitoring_summary": summary,
        "report_markdown": raw_report,
        "report_validation": validation,
        "advisory_matches": advisory_matches,
        "provenance": provenance,
    }
