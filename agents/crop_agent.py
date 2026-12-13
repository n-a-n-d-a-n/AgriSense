"""
Crop-Type Identification Agent
-------------------------------
Implements an explainable 3-stage evidence-based crop decision pipeline:

STAGE 1: Agricultural Eligibility
  Determines whether an area of interest represents genuine agricultural land
  versus non-agricultural terrain (urban built-up, residential colony, campus
  ground, industrial estate, road network, or open water body).
  SCIENTIFIC SAFEGUARD: Low NDVI alone (e.g. from early-season seedlings,
  harvested stubble, bare fallow soil, or severe drought stress) does NOT
  disqualify land as agricultural.

STAGE 2: Crop Similarity Matching
  Compares the observed 4-stage NDVI phenology series against reference
  signatures using Root-Mean-Square (RMS) spectral distance:
      RMS = sqrt(mean((observed - reference)^2))
  Smaller RMS distance represents higher morphological curve similarity.
  Inverse-distance weights are computed as explainable similarity scores
  (NOT calibrated statistical probabilities).

STAGE 3: Confidence & Uncertainty Gating
  Validates whether satellite evidence supports an identified crop or requires
  an explicit UNCERTAIN state:
    1. 'no_crop':   Non-agricultural / residential / campus / industrial / water.
    2. '<crop>':    Agricultural area with strong RMS similarity, clear margin
                    over second-best crop, and seasonal/district support.
    3. 'uncertain': Agricultural area where evidence is insufficient or where
                    two crops have near-equal similarity (margin below threshold).
"""
from datetime import date
import numpy as np

from agents.state import PipelineState
from utils.crops import CROP_SIGNATURES, classify_ndvi_series
from utils.planting import compute_temporal_planting_context
from utils.districts import locate_district, season_for_date, plausible_crops, detect_ground_context
from utils.config import (
    CROP_MAX_RMS_DISTANCE,
    CROP_MIN_CONFIDENCE_MARGIN,
    AGRICULTURAL_MIN_VEG_FRACTION,
)

PHENOLOGY_STAGE_LABELS = ["Early season", "Vegetative", "Peak growth", "Late season"]
CONFIDENCE_TOLERANCE = 0.15


import hashlib


def _rabi_cycle_year(d: date) -> int:
    """Group Nov-Dec of year Y with Jan-May of year Y+1 into Rabi cycle Y."""
    return d.year if d.month >= 11 else d.year - 1


def _same_season_and_year(obs_date: date, ref_date: date, target_season: str) -> bool:
    if season_for_date(obs_date) != target_season:
        return False
    if target_season == "rabi":
        return _rabi_cycle_year(obs_date) == _rabi_cycle_year(ref_date)
    return obs_date.year == ref_date.year


def collect_eligible_seasonal_observations(
    state: PipelineState,
    target_season: str,
    current_mean_ndvi: float,
    min_required_pixels: int,
    min_usable_pct: float = 20.0,
) -> list[dict]:
    """Collect, filter, deduplicate, and chronologically sort genuine live observations.

    Excludes synthetic entries, non-finite NDVI, low-quality readings, and
    out-of-season/out-of-year scenes. Deduplicates same-day acquisitions
    deterministically by highest usable_pixel_pct (then usable_count, scene_id).
    """
    prov = state.get("provenance") or {}
    ref_date_raw = state.get("date_end") or prov.get("acquisition_date")
    ref_date: date | None = None
    if isinstance(ref_date_raw, date):
        ref_date = ref_date_raw
    elif ref_date_raw:
        try:
            ref_date = date.fromisoformat(str(ref_date_raw)[:10])
        except ValueError:
            ref_date = None

    candidates: list[dict] = []
    for obs in (state.get("seasonal_series") or []):
        if isinstance(obs, dict):
            candidates.append(obs)

    acq_raw = prov.get("acquisition_date")
    if acq_raw and np.isfinite(current_mean_ndvi):
        qm = state.get("quality_metrics") or {}
        candidates.append({
            "date": str(acq_raw)[:10],
            "scene_id": prov.get("scene_id"),
            "tile": prov.get("mgrs_tile"),
            "cloud_cover_pct": state.get("cloud_cover_pct"),
            "usable_pixel_pct": state.get("valid_pixels_pct", qm.get("usable_pixel_pct", 0.0)),
            "usable_count": qm.get("crop_usable_pixels"),
            "mean_ndvi": current_mean_ndvi,
            "is_synthetic": bool(prov.get("is_synthetic_imagery", False)),
            "provider": prov.get("provider"),
        })

    by_date: dict[str, dict] = {}
    for entry in candidates:
        if entry.get("is_synthetic", False):
            continue
        d_raw = entry.get("date")
        if not d_raw:
            continue
        try:
            obs_date = date.fromisoformat(str(d_raw)[:10])
        except ValueError:
            continue
        if ref_date is not None and not _same_season_and_year(obs_date, ref_date, target_season):
            continue

        ndvi_val = entry.get("mean_ndvi")
        if ndvi_val is None or isinstance(ndvi_val, bool):
            continue
        try:
            ndvi_f = float(ndvi_val)
        except (TypeError, ValueError):
            continue
        if not np.isfinite(ndvi_f):
            continue

        u_pct_raw = entry.get("usable_pixel_pct")
        if u_pct_raw is None or isinstance(u_pct_raw, bool):
            continue
        try:
            u_pct = float(u_pct_raw)
        except (TypeError, ValueError):
            continue
        if not np.isfinite(u_pct) or u_pct < min_usable_pct:
            continue

        u_cnt = entry.get("usable_count")
        if u_cnt is not None:
            try:
                if int(u_cnt) < min_required_pixels:
                    continue
            except (TypeError, ValueError):
                continue

        d_key = obs_date.isoformat()
        cleaned = {
            **entry,
            "date": d_key,
            "mean_ndvi": round(ndvi_f, 3),
            "usable_pixel_pct": round(u_pct, 1),
            "is_synthetic": False,
        }
        rank = (u_pct, int(u_cnt) if u_cnt is not None else 0, str(entry.get("scene_id") or ""))
        prev = by_date.get(d_key)
        if prev is None:
            by_date[d_key] = {"obs": cleaned, "rank": rank}
        else:
            if rank > prev["rank"]:
                by_date[d_key] = {"obs": cleaned, "rank": rank}

    return [by_date[k]["obs"] for k in sorted(by_date.keys())]


def _seeded_rng(polygon_geojson: dict, salt: str) -> np.random.Generator:
    h = hashlib.md5(f"{polygon_geojson}{salt}".encode("utf-8")).hexdigest()
    seed = int(h[:8], 16)
    return np.random.default_rng(seed)


def _mock_phenology_series(polygon_geojson: dict) -> list[float]:
    """Synthesizes a 4-date NDVI time series across the growing season.
    LIVE MODE would instead average NDVI over the polygon for 3-4 real
    Sentinel-2 scenes spaced across the season (see README)."""
    rng = _seeded_rng(polygon_geojson, "phenology")
    # Only choose among valid agricultural crop signatures for synthetic test phenology
    agri_crops = [c for c in CROP_SIGNATURES.keys() if c != "no_crop"]
    true_crop = rng.choice(agri_crops)
    signature = CROP_SIGNATURES[true_crop]
    return [float(np.clip(v + rng.normal(0, 0.035), 0.0, 1.0)) for v in signature]


def _mock_baseline_ndvi(polygon_geojson: dict, current_mean_ndvi: float) -> float:
    """3-year historical average NDVI for this area at the same time of
    year, so results can be judged as 'unusual' relative to local history
    rather than a single-snapshot threshold."""
    rng = _seeded_rng(polygon_geojson, "baseline")
    years = [current_mean_ndvi + rng.normal(0, 0.05) for _ in range(3)]
    return float(np.clip(np.mean(years), 0.0, 1.0))


def crop_agent(state: PipelineState) -> PipelineState:
    if state.get("error"):
        return state

    prov_init = state.get("provenance") or {}
    t_ctx = compute_temporal_planting_context(
        state.get("planting_record"),
        prov_init.get("acquisition_date"),
        imagery_status=state.get("imagery_status"),
        seasonal_series=state.get("seasonal_series"),
        provenance=prov_init,
    )

    if state.get("imagery_status") == "insufficient_clear_imagery":
        polygon = state["polygon_geojson"]
        district = locate_district(polygon)
        season = season_for_date(state["date_end"])
        return {
            **state,
            "crop_type": "uncertain",
            "crop_decision_status": "unavailable",
            "crop_confidence": None,
            "crop_similarity_margin": None,
            "crop_scores": {},
            "crop_confidence_map": None,
            "phenology_stage_labels": [],
            "ndvi_timeseries": [],
            "baseline_ndvi": None,
            "baseline_status": "unavailable",
            "baseline_reason": "Insufficient clear imagery for this field.",
            "ndvi_anomaly": None,
            "crop_decision_reason": "Insufficient clear imagery for this field.",
            "agricultural_area": None,
            "agricultural_confidence": None,
            "district": district,
            "season": season,
            "temporal_context": t_ctx,
            "phenology_provenance": {
                "is_synthetic_series": False,
                "synthetic_stages": [],
                "observed_stages": [],
                "crop_ranking_withheld": True,
                "provenance_note": "Insufficient clear imagery for this field.",
            },
            "crop_agent_notes": state.get("validation_notes") or "Insufficient clear imagery for this field.",
        }

    polygon = state["polygon_geojson"]
    ndvi = state.get("ndvi")
    crop_ndvi = state.get("crop_ndvi") if state.get("crop_ndvi") is not None else ndvi
    target_ndvi = ndvi if ndvi is not None else crop_ndvi

    # Usable finite pixels for general index vs crop canopy
    usable_ndvi = target_ndvi[np.isfinite(target_ndvi)] if target_ndvi is not None else np.array([], dtype=float)
    finite_crop_ndvi = crop_ndvi[np.isfinite(crop_ndvi)] if crop_ndvi is not None else np.array([], dtype=float)
    usable_count = len(finite_crop_ndvi)
    valid_pixels_pct = state.get("valid_pixels_pct", 100.0)
    ndvi_status = state.get("indices_quality", {}).get("ndvi", {}).get("status")
    qm = state.get("quality_metrics", {})
    _raw_water_pct = qm.get("water_fraction_pct")
    water_pct = float(_raw_water_pct) if _raw_water_pct is not None else 0.0

    # Detect surface water body from SCL metrics or negative general NDVI
    spectral_water_frac = float(np.mean((usable_ndvi < 0.0) & (usable_ndvi > -1.0))) if len(usable_ndvi) > 0 else 0.0
    is_water_body = (water_pct > 50.0) or (spectral_water_frac > 0.50)

    # =========================================================================
    # SCIENTIFIC EVIDENCE SAFEGUARDS:
    # Tier 1: Spectral Measurement Availability
    # Tier 2: Crop Classification Spatial Evidence Eligibility
    # =========================================================================
    # Note on valid_pixels_pct: expressed as a percentage [0.0, 100.0] derived from
    # (n_crop_usable / n_aoi * 100.0).
    has_spectral_measurement_data = (
        (len(usable_ndvi) > 0)
        and (usable_count > 0)
        and (valid_pixels_pct > 0.0)
        and (ndvi_status != "insufficient_usable_pixels")
    )

    if (not has_spectral_measurement_data) and not is_water_body:
        district = locate_district(polygon)
        season = season_for_date(state["date_end"])
        return {
            **state,
            "crop_type": "uncertain",
            "crop_decision_status": "unavailable",
            "crop_confidence": 0.0,
            "crop_similarity_margin": 0.0,
            "crop_scores": {c: 0.0 for c in CROP_SIGNATURES},
            "crop_decision_reason": (
                "Insufficient usable clear pixels or non-finite (NaN/Inf) spectral index data "
                f"within AOI ({valid_pixels_pct:.1f}% usable pixels). Crop ranking and agronomic diagnosis cannot proceed without valid observational evidence."
            ),
            "agricultural_area": None,
            "agricultural_confidence": 0.0,
            "district": district,
            "season": season,
            "ndvi_timeseries": [],
            "phenology_provenance": {
                "is_synthetic_series": False,
                "synthetic_stages": [],
                "observed_stages": [],
                "provenance_note": "No valid observations available for phenology extraction.",
            },
            "crop_agent_notes": "Scene marked unavailable due to non-finite spectral indices, cloud obscuration, or missing data.",
        }

    current_mean_ndvi = float(np.mean(finite_crop_ndvi)) if len(finite_crop_ndvi) > 0 else float(np.mean(usable_ndvi)) if len(usable_ndvi) > 0 else 0.0
    if not np.isfinite(current_mean_ndvi):
        district = locate_district(polygon)
        season = season_for_date(state["date_end"])
        return {
            **state,
            "crop_type": "uncertain",
            "crop_decision_status": "unavailable",
            "crop_confidence": 0.0,
            "crop_similarity_margin": 0.0,
            "crop_scores": {c: 0.0 for c in CROP_SIGNATURES},
            "crop_decision_reason": "Mean NDVI is non-finite (NaN/Inf). Crop classification cannot proceed.",
            "agricultural_area": None,
            "agricultural_confidence": 0.0,
            "district": district,
            "season": season,
            "crop_agent_notes": "Non-finite mean NDVI encountered.",
        }

    # Evaluate Spatial Distribution of Usable Pixels for Crop Classification
    # To support crop-level identification across an agricultural parcel:
    # 1. Total usable pixels: at least 15 pixels for small parcels (or 10% coverage, whichever is higher, capped at 30 pixels).
    # 2. Quadrant coverage check: usable pixels must not be exclusively concentrated in a single quadrant.
    # 3. Sub-grid spatial dispersion check:
    #    - If >= 80% of usable pixels are clustered within a single 4x4 sub-cell (<7% of AOI bounding grid),
    #      or >= 90% of usable pixels are clustered within a single 2x2 contiguous sub-block (<25% of grid),
    #      the sample is spatially concentrated (e.g. edge artifacts or localized cluster) and fails parcel-wide representation.
    # When spatial evidence is insufficient, spectral metrics (NDVI, NDMI, NDRE) remain available,
    # but crop identification is held as uncertain/unavailable.
    total_aoi_pixels = qm.get("aoi_pixels") or len(target_ndvi) if target_ndvi is not None else 100
    spatial_quadrant_coverage = 1.0
    is_spatially_concentrated = False

    if crop_ndvi is not None and crop_ndvi.ndim == 2:
        h_arr, w_arr = crop_ndvi.shape
        mid_h, mid_w = h_arr // 2, w_arr // 2
        q1 = np.sum(np.isfinite(crop_ndvi[:mid_h, :mid_w]))
        q2 = np.sum(np.isfinite(crop_ndvi[:mid_h, mid_w:]))
        q3 = np.sum(np.isfinite(crop_ndvi[mid_h:, :mid_w]))
        q4 = np.sum(np.isfinite(crop_ndvi[mid_h:, mid_w:]))
        occupied_quadrants = sum(1 for q in (q1, q2, q3, q4) if q > 0)
        spatial_quadrant_coverage = occupied_quadrants / 4.0
        # If usable pixels are concentrated exclusively in a single quadrant while total AOI is multi-quadrant
        if occupied_quadrants == 1 and (h_arr >= 4 and w_arr >= 4) and usable_count > 1:
            is_spatially_concentrated = True

        # Enhanced Sub-Grid Spatial Concentration Check:
        # Divide grid into 4x4 sub-cells (16 cells)
        if not is_spatially_concentrated and (h_arr >= 4 and w_arr >= 4) and usable_count >= 5:
            r_bins = np.linspace(0, h_arr, 5, dtype=int)
            c_bins = np.linspace(0, w_arr, 5, dtype=int)
            grid_counts = np.zeros((4, 4), dtype=int)
            for ri in range(4):
                for ci in range(4):
                    cell = crop_ndvi[r_bins[ri]:r_bins[ri+1], c_bins[ci]:c_bins[ci+1]]
                    grid_counts[ri, ci] = int(np.sum(np.isfinite(cell)))
            
            # Single cell holding >= 80%
            max_cell = np.max(grid_counts)
            if max_cell >= 0.80 * usable_count and max_cell < usable_count:
                is_spatially_concentrated = True
            
            # Contiguous 2x2 cluster holding >= 90%
            if not is_spatially_concentrated and usable_count >= 8:
                for ri in range(3):
                    for ci in range(3):
                        sub_2x2 = np.sum(grid_counts[ri:ri+2, ci:ci+2])
                        if sub_2x2 >= 0.90 * usable_count and sub_2x2 < usable_count:
                            is_spatially_concentrated = True
                            break
                    if is_spatially_concentrated:
                        break

    min_required_pixels = min(30, max(15, int(0.10 * total_aoi_pixels)))
    has_adequate_classification_evidence = (
        (usable_count >= min_required_pixels)
        and (valid_pixels_pct >= 10.0)
        and (not is_spatially_concentrated)
    )

    district = locate_district(polygon)
    season = season_for_date(state["date_end"])

    # =========================================================================
    # STAGE 1: AGRICULTURAL ELIGIBILITY
    # =========================================================================
    # Evaluate land-use context from coordinate geofencing and OpenStreetMap
    ground_info = detect_ground_context(polygon, current_mean_ndvi)
    is_explicit_non_agri = ground_info.get("is_non_agri", False)

    # Check for surface water bodies via SCL and spectral indices:
    if is_water_body:
        ground_info = {
            "is_non_agri": True,
            "category": "Water Body",
            "reason": f"Predominantly surface water body ({max(water_pct, spectral_water_frac*100):.0f}% water) with zero crop canopy.",
        }
        is_explicit_non_agri = True

    # Spatial vegetation fraction in crop-usable area
    veg_fraction = float(np.mean(finite_crop_ndvi > 0.22)) if len(finite_crop_ndvi) > 0 else 0.0

    # Determine eligibility:
    # CRITICAL PRINCIPLE: Low NDVI alone (from bare soil, recent harvest, early emergence,
    # or drought stress) does NOT make an area non-agricultural if it sits in an agricultural landscape.
    # Confidence in a geographic/administrative heuristic must not be presented as calibrated
    # certainty that zero crops exist; it represents land-cover categorization confidence.
    if is_explicit_non_agri:
        agricultural_area = False
        agricultural_confidence = 0.95
    else:
        agricultural_area = True
        agricultural_confidence = 0.90 if ground_info.get("agricultural_status") == "confirmed" else 0.70

    prov = state.get("provenance") or {}
    is_synth_imagery = bool(prov.get("is_synthetic_imagery", True))
    exec_mode = prov.get("execution_mode")
    is_live_imagery = (not is_synth_imagery) and (exec_mode not in ("mock", "live_fallback_to_mock"))

    stage_labels = PHENOLOGY_STAGE_LABELS
    eligible_obs: list[dict] = []
    ranking_withheld = False

    # =========================================================================
    # STAGE 2: CROP SIMILARITY MATCHING
    # =========================================================================
    if not agricultural_area:
        best_crop = "no_crop"
        crop_decision_status = "no_crop"
        confidence = 0.95  # Land-cover classification confidence (rule-based heuristic), NOT a calibrated crop-absence probability
        similarity_margin = 0.0
        best_dist = 0.0
        distances = {}
        scores = {c: (0.95 if c == "no_crop" else 0.01) for c in CROP_SIGNATURES}
        is_synthetic_phenology = False

        series = [
            round(max(0.06, current_mean_ndvi - 0.02), 2),
            round(max(0.07, current_mean_ndvi - 0.01), 2),
            round(current_mean_ndvi, 2),
            round(current_mean_ndvi, 2),
        ]
        crop_decision_reason = (
            f"Non-agricultural built-up terrain detected ({ground_info.get('category', 'built-up / urban / water')}). "
            f"Independent land-cover evidence indicates non-agricultural surface ({ground_info.get('reason', '')}); "
            f"crop identification suppressed."
        )
    else:
        # Evaluate agricultural candidate signatures only (never compare to 'no_crop')
        agri_signatures = {c: sig for c, sig in CROP_SIGNATURES.items() if c not in ("no_crop", "uncertain")}

        if "ndvi_timeseries" in state and state["ndvi_timeseries"] is not None:
            series = list(state["ndvi_timeseries"])
            is_synthetic_phenology = False
        elif is_live_imagery:
            eligible_obs = collect_eligible_seasonal_observations(
                state, season, current_mean_ndvi, min_required_pixels
            )
            series = [float(o["mean_ndvi"]) for o in eligible_obs]
            stage_labels = [o["date"] for o in eligible_obs]
            is_synthetic_phenology = False
            ranking_withheld = True
        else:
            series = _mock_phenology_series(polygon)
            series[-1] = current_mean_ndvi
            is_synthetic_phenology = True

        if ranking_withheld:
            best_crop = "uncertain"
            crop_decision_status = "uncertain"
            confidence = None
            similarity_margin = None
            best_dist = None
            distances = {}
            scores = {}
            sorted_candidates = []
            n_obs = len(eligible_obs)
            dates_str = ", ".join(stage_labels) if stage_labels else "none"
            if t_ctx is not None:
                crop_decision_reason = (
                    f"Insufficient seasonal evidence for satellite species ranking: {n_obs} eligible satellite "
                    f"observation(s) ({dates_str}) retrieved for {district} ({season}). "
                    f"Farmer-reported actual sowing date ({t_ctx['actual_sowing_date']}) tracks elapsed calendar days only "
                    "and does not calibrate biological growth stages or assign a species score; crop ranking is withheld."
                )
            elif n_obs <= 1:
                crop_decision_reason = (
                    f"Insufficient seasonal evidence for crop identification: {n_obs} eligible satellite "
                    f"observation ({dates_str}) available for {district} ({season}). "
                    "Single-date canopy monitoring remains valid, but crop ranking is withheld."
                )
            else:
                crop_decision_reason = (
                    f"Insufficient seasonal evidence for crop identification: {n_obs} eligible satellite "
                    f"observations ({dates_str}) retrieved, but no recorded sowing date or crop-stage calendar "
                    "windows exist to align dates to the 4 reference growth stages. "
                    "Dated trajectory is shown; crop ranking is withheld."
                )
        elif len(series) < 4 or any(not np.isfinite(v) for v in series):
            best_crop = "uncertain"
            crop_decision_status = "unavailable"
            confidence = 0.0
            similarity_margin = 0.0
            best_dist = 0.0
            distances = {}
            scores = {c: 0.0 for c in CROP_SIGNATURES}
            sorted_candidates = [("uncertain", 0.0)]
            if any(not np.isfinite(v) for v in series):
                crop_decision_reason = (
                    "Insufficient or invalid multi-temporal satellite observations across phenology cycle (contains non-finite NaN/Inf values). "
                    "Crop ranking cannot proceed without valid observational evidence."
                )
            else:
                crop_decision_reason = (
                    "Insufficient multi-temporal satellite observations across phenology cycle "
                    f"(requires 4 valid stages, received {len(series)})."
                )
        else:
            # Compute RMS distances and normalized inverse-distance similarity weights
            _, scores, distances = classify_ndvi_series(
                series, signatures=agri_signatures, return_distances=True
            )

            sorted_candidates = sorted(distances.items(), key=lambda kv: kv[1])
            best_cand, best_dist = sorted_candidates[0]
            second_cand, second_dist = sorted_candidates[1]

            best_score = scores[best_cand]
            second_score = scores[second_cand]
            similarity_margin = best_score - second_score

            # =========================================================================
            # STAGE 3: CONFIDENCE & UNCERTAINTY GATING
            # =========================================================================
            # 1. Absolute similarity check: does the observed series fit ANY signature?
            # 2. Margin check: is the top candidate sufficiently separated from #2?
            # 3. Weak candidate check: does top candidate stand out from uniform ambient distribution?
            # 4. Contextual district/season check.
            plausible = [c for c in plausible_crops(district, season) if c not in ("no_crop", "uncertain")]

            agri_status = ground_info.get("agricultural_status", "unverified")

            # 0. Spatial evidence sufficiency check for crop-level classification
            if not has_adequate_classification_evidence:
                best_crop = "uncertain"
                crop_decision_status = "uncertain"
                confidence = round(best_score, 3)
                if is_spatially_concentrated:
                    crop_decision_reason = (
                        f"Spectral index measurements are available, but usable pixels are spatially concentrated "
                        f"in a single quadrant of the parcel. Reliable parcel-wide crop classification requires distributed spatial coverage."
                    )
                else:
                    crop_decision_reason = (
                        f"Spectral index measurements are available, but parcel clear-pixel evidence ({usable_count} pixels, {valid_pixels_pct:.1f}% coverage) "
                        f"is insufficient for confident crop classification (requires >= {min_required_pixels} pixels and >= 10.0% coverage)."
                    )
            elif best_dist > CROP_MAX_RMS_DISTANCE:
                # Curve morphology does not match any known reference signature closely
                best_crop = "uncertain"
                crop_decision_status = "uncertain"
                confidence = round(best_score, 3)
                crop_decision_reason = (
                    f"Vegetated surface detected, but temporal NDVI pattern deviates from reference "
                    f"crop signatures (RMS distance {best_dist:.3f} exceeds threshold {CROP_MAX_RMS_DISTANCE})."
                )
            elif similarity_margin < CROP_MIN_CONFIDENCE_MARGIN:
                # Top two crops are too close to distinguish reliably (e.g. cotton vs soybean ambiguity)
                best_crop = "uncertain"
                crop_decision_status = "uncertain"
                confidence = round(best_score, 3)
                crop_decision_reason = (
                    f"Vegetated surface detected, but crop signatures for '{best_cand}' and "
                    f"'{second_cand}' are ambiguous (similarity margin {similarity_margin:.1%} is "
                    f"below discrimination threshold {CROP_MIN_CONFIDENCE_MARGIN:.1%})."
                )
            elif best_score < 0.22:
                # Top candidate score is barely above uniform distribution across 6 classes (1/6 = 16.7%)
                best_crop = "uncertain"
                crop_decision_status = "uncertain"
                confidence = round(best_score, 3)
                crop_decision_reason = (
                    f"Weak candidate match: highest heuristic similarity score ({best_score:.1%}) "
                    f"does not sufficiently distinguish '{best_cand}' from ambient distribution."
                )
            elif agri_status == "unverified" and is_synthetic_phenology:
                # Agricultural land use is unverified, and phenology is simulated
                best_crop = "uncertain"
                crop_decision_status = "uncertain"
                confidence = round(best_score, 3)
                crop_decision_reason = (
                    f"Surface assessment completed. Agricultural land use is unverified by independent ground data, "
                    f"and single-date satellite observations cannot resolve crop phenology or confirm species. "
                    f"Heuristic similarity score against '{best_cand}' is {best_score:.0%} (RMS distance {best_dist:.3f}), "
                    f"which is an uncalibrated demonstration hypothesis only. Crop identity remains strictly uncertain."
                )
            else:
                # Clear mathematical winner with sufficient evidence
                if plausible and best_cand not in plausible:
                    # Top match isn't standard for district/season; check if a plausible candidate is close
                    plausible_dists = {c: distances[c] for c in plausible if c in distances}
                    if plausible_dists:
                        best_plausible = min(plausible_dists, key=plausible_dists.get)
                        p_dist = plausible_dists[best_plausible]
                        if p_dist <= CROP_MAX_RMS_DISTANCE and (p_dist - best_dist) <= 0.05:
                            best_crop = best_plausible
                            confidence = round(scores[best_plausible], 3)
                            crop_decision_status = "identified"
                            if is_synthetic_phenology:
                                crop_decision_reason = (
                                    f"Simulated reference phenology match re-ranked to '{best_plausible}' (RMS {p_dist:.3f}) "
                                    f"to align with {district} {season} crop calendar. Stages 1-3 are simulated reference points."
                                )
                            else:
                                crop_decision_reason = (
                                    f"NDVI shape closest to '{best_cand}' but re-ranked to '{best_plausible}' "
                                    f"(RMS {p_dist:.3f}) to align with {district} {season} crop calendar."
                                )
                        else:
                            best_crop = "uncertain"
                            confidence = round(scores[best_cand], 3)
                            crop_decision_status = "uncertain"
                            crop_decision_reason = (
                                f"Heuristic phenology curve matching against regional references produced an uncalibrated {confidence:.0%} "
                                f"inverse-distance similarity score against '{best_cand}'. However, this candidate was rejected as an unverified "
                                f"hypothesis because a single satellite observation cannot resolve crop phenology, and '{best_cand}' is not a standard "
                                f"crop for the {district} {season} calendar. Multi-date satellite catalog pulls and physical field verification are "
                                f"required to establish crop species. Crop identity remains strictly uncertain."
                            )
                    else:
                        best_crop = best_cand
                        confidence = round(best_score, 3)
                        crop_decision_status = "identified"
                        if is_synthetic_phenology:
                            crop_decision_reason = (
                                f"Simulated reference phenology match for '{best_cand}' (demonstration heuristic similarity score {confidence:.0%}, "
                                f"RMS distance {best_dist:.3f}). Stages 1-3 are simulated reference points. Heuristic similarity cannot verify "
                                f"crop identity; multi-temporal satellite catalog observations required."
                            )
                        else:
                            crop_decision_reason = f"Observed phenology match for '{best_cand}' (RMS distance {best_dist:.3f})."
                else:
                    # Strong match with calendar agreement
                    best_crop = best_cand
                    confidence = round(best_score, 3)
                    crop_decision_status = "identified"
                    if is_synthetic_phenology:
                        crop_decision_reason = (
                            f"Simulated reference phenology match for '{best_cand}' (demonstration heuristic similarity {confidence:.0%}, "
                            f"RMS distance {best_dist:.3f}, margin {similarity_margin:.1%}). Stages 1-3 are simulated demonstration points; "
                            f"multi-temporal satellite catalog pulls required for confirmed crop verification."
                        )
                    else:
                        crop_decision_reason = (
                            f"Observed phenology match for '{best_cand}' (RMS distance {best_dist:.3f}, "
                            f"margin {similarity_margin:.1%}) with verified agricultural ground context."
                        )

        # Check for mixed land-cover (e.g. peri-urban parcel with low vegetation and substantial bare/impervious surface)
        surface_fracs = state.get("surface_fractions", {})
        bare_frac = surface_fracs.get("bare_surface", 0.0)
        if 0.10 <= veg_fraction <= 0.60 and bare_frac >= 0.30:
            crop_decision_reason += (
                f" (Mixed surface coverage observed within AOI: Active canopy {veg_fraction:.1%}, "
                f"Bare/built-up {bare_frac:.1%}. Cultivation cannot be assumed homogeneous across parcel.)"
            )

        if agricultural_area and is_synthetic_phenology and best_crop == "uncertain" and "uncalibrated" not in crop_decision_reason.lower() and "unverified" not in crop_decision_reason.lower():
            crop_decision_reason += (
                " (Single-date observation; stages 1-3 were simulated reference points. "
                "Uncalibrated heuristic curve similarity cannot resolve crop species; multi-date satellite catalog pulls required)."
            )

    model_source = None
    if best_crop in CROP_SIGNATURES and best_crop not in {"no_crop", "fallow"} and not ranking_withheld:
        from utils.ml_crop_classifier import model_prediction
        def mean_index(name):
            arr = state.get(name)
            return float(np.nanmean(arr)) if arr is not None and np.any(np.isfinite(arr)) else None
        prediction = model_prediction(series, mean_index("ndmi"), mean_index("ndre"), is_synthetic_phenology)
        if prediction:
            scores, model_source = prediction
            ordered = sorted(scores, key=scores.get, reverse=True)
            candidate = ordered[0]
            confidence = scores[candidate]
            similarity_margin = confidence - scores[ordered[1]]
            if candidate in plausible and confidence >= .55 and similarity_margin >= .1:
                best_crop = candidate
            else:
                best_crop = "uncertain"
                crop_decision_status = "uncertain"
            crop_decision_reason = (f"Random forest ({model_source}); field verification required. "
                                    "Tree votes are not calibrated species probabilities.")

    # 3-year historical baseline comparison
    is_synth_imagery = state.get("provenance", {}).get("is_synthetic_imagery", True)
    if is_synth_imagery:
        baseline = _mock_baseline_ndvi(polygon, current_mean_ndvi)
        anomaly = round(float(current_mean_ndvi - baseline), 3)
        baseline_status = "synthetic_simulation"
        baseline_reason = "Simulated 3-year baseline for demonstration. Not based on real multi-year satellite pulls."
    else:
        # In live mode without a multi-year historical retrieval pipeline
        baseline = None
        anomaly = None
        baseline_status = "unavailable"
        baseline_reason = "Multi-year historical satellite catalog retrieval was not performed for this query."

    # Spatial confidence map:
    # Expected NDVI at this stage for the decision (withheld when crop ranking is withheld)
    if ranking_withheld:
        confidence_map = None
    else:
        if best_crop in CROP_SIGNATURES:
            expected_ndvi = CROP_SIGNATURES[best_crop][-1]
        elif agricultural_area and sorted_candidates and sorted_candidates[0][0] in CROP_SIGNATURES:
            expected_ndvi = CROP_SIGNATURES[sorted_candidates[0][0]][-1]
        else:
            expected_ndvi = 0.10

        target_ndvi = ndvi if ndvi is not None else crop_ndvi
        if target_ndvi is not None:
            confidence_map = 1.0 - np.abs(target_ndvi - expected_ndvi) / CONFIDENCE_TOLERANCE
            confidence_map = np.clip(confidence_map, 0.0, 1.0)
        else:
            confidence_map = None

    from utils.crops import REFERENCE_METADATA

    if agricultural_area and ranking_withheld:
        pheno_prov_dict = {
            "is_synthetic_series": False,
            "synthetic_stages": [],
            "observed_stages": list(range(len(eligible_obs))),
            "eligible_observation_count": len(eligible_obs),
            "eligible_dates": stage_labels,
            "eligible_scene_ids": [o.get("scene_id") for o in eligible_obs],
            "stage_alignment_basis": "unavailable (no sowing date or crop-stage calendar windows)",
            "crop_ranking_withheld": True,
            "provenance_note": (
                f"Used {len(eligible_obs)} eligible Sentinel-2 observation(s) ({', '.join(stage_labels) if stage_labels else 'none'}). "
                "No simulated growth stages used; crop ranking withheld."
            ),
        }
    else:
        pheno_prov_dict = {
            "is_synthetic_series": is_synthetic_phenology if agricultural_area else False,
            "synthetic_stages": [0, 1, 2] if (agricultural_area and is_synthetic_phenology) else [],
            "observed_stages": [3] if (agricultural_area and is_synthetic_phenology) else (list(range(len(series))) if agricultural_area else []),
            "crop_ranking_withheld": False,
            "provenance_note": (
                "Stages 1-3 are simulated reference values; Stage 4 is the current satellite observation NDVI. "
                "Multi-date satellite archive not retrieved; curve matching is a heuristic demonstration."
                if (agricultural_area and is_synthetic_phenology)
                else "Multi-temporal observed satellite phenology."
            ),
        }

    if t_ctx and t_ctx.get("temporal_phase") in ("pre_sowing_history", "sowing_date_baseline"):
        crop_decision_reason = (
            f"{crop_decision_reason} Temporal Note: {t_ctx['temporal_label']}; "
            "this observation does not evaluate post-emergence vigor of the farmer-reported crop."
        )

    return {
        **state,
        "temporal_context": t_ctx,
        "crop_type": best_crop,
        "crop_confidence": round(float(confidence), 3) if confidence is not None else None,
        "crop_scores": {k: round(float(v), 3) for k, v in scores.items()},
        "crop_confidence_map": confidence_map,
        "phenology_stage_labels": stage_labels,
        "ndvi_timeseries": [round(v, 3) for v in series],
        "district": district,
        "season": season,
        "baseline_ndvi": round(baseline, 3) if baseline is not None else None,
        "baseline_status": baseline_status,
        "baseline_reason": baseline_reason,
        "ndvi_anomaly": anomaly,
        "crop_agent_notes": crop_decision_reason,
        "is_non_agri": not agricultural_area,
        "ground_context": ground_info.get("category", ""),
        "agricultural_area": agricultural_area,
        "agricultural_confidence": round(float(agricultural_confidence), 3),
        "crop_decision_status": crop_decision_status,
        "crop_decision_reason": crop_decision_reason,
        "crop_similarity_margin": round(float(similarity_margin), 3) if (agricultural_area and similarity_margin is not None) else (None if agricultural_area else 0.0),
        "crop_score_type": "random_forest_vote" if model_source else ("unavailable" if ranking_withheld else "normalized_heuristic_similarity"),
        "phenology_provenance": pheno_prov_dict,
        "crop_evidence": {
            "model_source": model_source,
            "score_type": "random_forest_vote" if model_source else ("unavailable (ranking withheld)" if ranking_withheld else "normalized_heuristic_similarity (inverse RMS distance weighting)"),
            "mean_ndvi": round(current_mean_ndvi, 3),
            "vegetation_fraction": round(veg_fraction, 3),
            "ground_category": ground_info.get("category", ""),
            "distances": {k: round(float(v), 3) for k, v in distances.items()} if (agricultural_area and distances) else {},
            "best_rms_distance": round(float(best_dist), 3) if (agricultural_area and best_dist is not None) else None,
            "margin": round(float(similarity_margin), 3) if (agricultural_area and similarity_margin is not None) else None,
            "eligible_observation_count": len(eligible_obs) if ranking_withheld else None,
            "eligible_dates": stage_labels if ranking_withheld else None,
            "crop_ranking_withheld": ranking_withheld,
            "phenology_provenance": pheno_prov_dict,
            "reference_metadata": REFERENCE_METADATA,
        },
    }
