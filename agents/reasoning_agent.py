"""
Reasoning Agent
---------------
Combines the Vision Agent's classification with regional rainfall data to
evaluate competing agronomic explanations (e.g. distinguishing potential
drought-related canopy stress from non-drought stress) under strict scientific
safeguards: weather is contextual evidence, not proof of disease causality.
"""
from shapely.geometry import shape
from datetime import date

from agents.state import PipelineState
from utils.planting import compute_temporal_planting_context
from utils.weather import get_recent_weather


def _polygon_centroid(geojson: dict) -> tuple[float, float]:
    geom = shape(geojson)
    c = geom.centroid
    return c.y, c.x  # lat, lon


def reasoning_agent(state: PipelineState) -> PipelineState:
    if state.get("error"):
        return state

    lat, lon = _polygon_centroid(state["polygon_geojson"])

    # Determine temporal anchor for meteorological context:
    # Use the genuine satellite scene acquisition date when available,
    # rather than the end of the search query window.
    prov = state.get("provenance", {})
    acq_date_str = prov.get("acquisition_date") or state.get("acquisition_date")
    if acq_date_str:
        try:
            target_date = date.fromisoformat(str(acq_date_str)[:10])
        except Exception:
            target_date = state.get("date_end")
    else:
        target_date = state.get("date_end")

    weather = get_recent_weather(lat, lon, target_date)
    if isinstance(weather, dict):
        weather["target_date"] = target_date.isoformat()
        weather["window_days"] = weather.get("days", 14)
        weather["temporally_aligned_with_scene"] = bool(acq_date_str)

    classification = state["vision_classification"]
    confidence = state["vision_confidence"]
    rainfall = weather.get("total_rainfall_mm")
    is_crop_uncertain = (
        state.get("crop_decision_status") == "uncertain"
        or state.get("crop_type") == "uncertain"
    )

    if classification in ("nutrient_deficiency", "canopy_vigor_anomaly"):
        reasoning_lines = [
            f"Vision Agent observed a spectral canopy-vigor anomaly (heuristic consistency score: {confidence:.0%}, uncalibrated)."
        ]
    else:
        reasoning_lines = [
            f"Vision Agent observed '{classification}' pattern (heuristic consistency score: {confidence:.0%}, uncalibrated)."
        ]

    diagnosis = classification
    risk_level = "low"

    if state.get("imagery_status") == "insufficient_clear_imagery":
        diagnosis = "Insufficient Clear Imagery for This Field"
        risk_level = "low"
        reasoning_lines.append(
            state.get("validation_notes")
            or "Satellite observation contains insufficient usable clear-sky pixels due to heavy cloud obscuration, "
            "shadow contamination, or swath boundary limits. Field inspection recommended to assess crop status directly."
        )
    elif classification == "unavailable" or state.get("crop_decision_status") == "unavailable":
        diagnosis = "Insufficient Usable Imagery (Cloud Obscured / No-Data)"
        risk_level = "low"
        reasoning_lines.append(
            "Satellite observation contains insufficient usable clear-sky pixels due to heavy cloud obscuration, "
            "shadow contamination, or swath boundary limits. Field inspection recommended to assess crop status directly."
        )
    elif classification == "no_crop" or state.get("crop_type") == "no_crop" or state.get("is_non_agri"):
        diagnosis = "No Crop Detected (Non-Agricultural Ground)"
        risk_level = "low"
        ground_ctx = state.get("ground_context") or "Non-agricultural / built-up / campus ground"
        reasoning_lines.append(
            f"The analyzed location was identified as non-agricultural terrain ({ground_ctx}) based on independent land-cover / geographical context "
            f"(heuristic context confidence: {state.get('crop_confidence', 0.95):.0%}, rule-based classification; not a calibrated probability of crop absence). "
            "Flat spectral reflectance corresponds to artificial turf, educational campus ground, pavement, water, or built-up soil, "
            "rather than crop failure or disease. No agricultural intervention is required."
        )
    elif classification == "water_stress":
        obs_cnt = weather.get("observations_count")
        days_req = weather.get("days", 14)
        if obs_cnt is not None and isinstance(days_req, int) and obs_cnt < days_req:
            dur_str = f"across {obs_cnt} of {days_req} observed days"
        else:
            dur_str = f"in the past {days_req} days"

        if is_crop_uncertain:
            rain_str = f"Low precipitation ({rainfall}mm recorded {dur_str})" if (rainfall is not None and rainfall < 10) else ("Precipitation data unavailable" if rainfall is None else f"Recent precipitation: {rainfall}mm recorded {dur_str}")
            reasoning_lines.append(
                f"Spectral canopy moisture index depression (mean NDMI < 0.1) observed across parcel pixels ({rain_str}). "
                "However, because crop species, planting date, and maturity stage are unverified without local ground survey, "
                "this spectral signature cannot be diagnosed as plant moisture deficit stress or drought: natural post-monsoon "
                "crop desiccation/senescence, crop maturity prior to harvest, or dry soil background exhibit similar low NDMI values. "
                "Physical ground survey and root-zone soil inspection are required to assess actual field water status."
            )
            diagnosis = "Observed Low Moisture Spectral Signature (Unverified Crop Canopy)"
            risk_level = "low"
        elif rainfall is not None:
            if rainfall < 10:
                reasoning_lines.append(
                    f"Low precipitation ({rainfall}mm recorded {dur_str}) provides environmental "
                    "context consistent with potential canopy moisture deficit. Verify root-zone soil moisture in field "
                    "before altering irrigation schedules."
                )
                diagnosis = "Moisture Deficit Stress Pattern"
                risk_level = "high"
            else:
                reasoning_lines.append(
                    f"Recent precipitation ({rainfall}mm recorded {dur_str}) indicates adequate ambient moisture. "
                    "Observed canopy depression is therefore less likely to be a simple moisture deficit, and may reflect "
                    "drainage issues, root waterlogging, or pest/foliar pressure. Physical field inspection recommended."
                )
                diagnosis = "Canopy Stress (Non-Drought Pattern)"
                risk_level = "high"
        else:
            reasoning_lines.append(
                "Canopy moisture index depression (low NDMI) observed. Local rainfall records were unavailable "
                "to provide meteorological context. Field inspection recommended to assess root-zone soil moisture directly."
            )
            diagnosis = "Moisture Deficit Stress Pattern"
            risk_level = "high"
    elif classification == "disease":
        if is_crop_uncertain:
            reasoning_lines.append(
                "Localized canopy index variation (low NDVI with spatial texture) observed. "
                "Without confirmed crop species, emergence dates, and in-field diagnostic scouting, "
                "biological pathogen infestation cannot be inferred; variation may stem from soil differences, "
                "sparse stand density, or mixed surface vegetation. Assessed risk is qualified as low pending ground survey."
            )
            diagnosis = "Localized Canopy Depression (Unverified Crop Canopy)"
            risk_level = "low"
        else:
            reasoning_lines.append(
                "Spectral index pattern indicates localized canopy depression consistent with vegetative stress. "
                "Satellite observations cannot identify specific biological pathogens or pests; in-field scouting "
                "and laboratory diagnostic sampling are required for confirmation."
            )
            diagnosis = "Vegetative Stress Pattern (Unconfirmed Pathogen)"
            risk_level = "high"
    elif classification in ("nutrient_deficiency", "canopy_vigor_anomaly"):
        if is_crop_uncertain:
            reasoning_lines.append(
                "Moderate NDVI and red-edge variation observed across the parcel. "
                "Without confirmed crop species and local agronomic ground truth, biological nutrient deficiency "
                "cannot be established, as natural canopy variation, crop maturity, planting density, or soil background "
                "can produce similar spectral patterns. Assessed risk is qualified as low pending physical soil/tissue sampling."
            )
            diagnosis = "Spectral Canopy-Vigor Variation (Unverified Crop Canopy)"
            risk_level = "low"
        else:
            reasoning_lines.append(
                "Moderate NDVI and red-edge variation observed, representing a spectral canopy-vigor anomaly. "
                "While consistent with a potential nutrient-stress hypothesis, satellite reflectance alone cannot establish "
                "a biological nutrient deficiency, as natural canopy variation, crop maturity, planting density, or soil background "
                "can produce similar spectral patterns. Physical soil testing and plant tissue nutrient analysis are required "
                "to confirm or rule out nutrient limitations before applying any fertilizer."
            )
            diagnosis = "Spectral Canopy-Vigor Anomaly (Nutrient-Stress Hypothesis)"
            risk_level = "medium"
    else:
        if is_crop_uncertain:
            reasoning_lines.append(
                "Spectral vegetation indices fall within normal ranges for vegetative land cover in this region. "
                "General canopy vigor is observed; specific crop identity remains unverified without ground survey."
            )
            diagnosis = "Vegetative Canopy (Unverified Crop Species)"
            risk_level = "low"
        else:
            reasoning_lines.append(
                "Spectral vegetation indices fall within normal ranges for vegetative land cover in this region."
            )
            diagnosis = "Healthy Canopy"
            risk_level = "low"

    if state.get("crop_decision_status") == "uncertain" or state.get("crop_type") == "uncertain":
        reasoning_lines.append(
            f"Crop Identification Status: {state.get('crop_decision_reason', 'Surface assessment completed; crop species is uncertain.')} "
            "Vegetation condition is reported as general canopy vigor; crop-specific disease thresholds require ground verification."
        )

    t_ctx = state.get("temporal_context") or compute_temporal_planting_context(
        state.get("planting_record"),
        prov.get("acquisition_date"),
        imagery_status=state.get("imagery_status"),
        seasonal_series=state.get("seasonal_series"),
        provenance=prov,
    )
    if (
        isinstance(t_ctx, dict)
        and state.get("imagery_status") != "insufficient_clear_imagery"
        and classification not in ("unavailable", "no_crop")
        and state.get("crop_type") != "no_crop"
        and not state.get("is_non_agri")
    ):
        phase = t_ctx.get("temporal_phase")
        if phase == "pre_sowing_history":
            diagnosis = "Pre-Sowing Historical Surface Observation (Before Sowing Date)"
            risk_level = "low"
            reasoning_lines.append(
                f"{t_ctx['temporal_label']}. Because the satellite pass predates the farmer-reported actual sowing date "
                f"({t_ctx['actual_sowing_date']}), it reflects prior surface history and cannot assess the planted crop."
            )
        elif phase == "sowing_date_baseline":
            diagnosis = "Sowing-Date Surface Baseline (0 Days Since Sowing)"
            risk_level = "low"
            reasoning_lines.append(
                f"{t_ctx['temporal_label']}. This serves only as a sowing-day surface baseline; elapsed time is 0 days and "
                "does not reflect post-emergence crop growth."
            )
        elif phase == "post_sowing_canopy_window":
            reasoning_lines.append(
                f"{t_ctx['temporal_label']}. Elapsed calendar days alone do not establish a biological growth stage; "
                "physical field inspection is required."
            )

    return {
        **state,
        "temporal_context": t_ctx,
        "weather": weather,
        "diagnosis": diagnosis,
        "diagnosis_reasoning": " ".join(reasoning_lines),
        "risk_level": risk_level,
    }
