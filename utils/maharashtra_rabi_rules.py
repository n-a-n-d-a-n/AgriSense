"""
Statewide Maharashtra Rabi Sowing-Window Rules & District Coverage Table
----------------------------------------------------------------------
Encodes verified ICAR-CRIDA District Agriculture Contingency Plan (Section 1.12)
sowing windows across all 36 districts of Maharashtra, plus regionally scoped
SAU variety guidance where published geographic scope covers the district.

Pune district rules remain anchored in `utils.crop_planner.PUNE_RABI_RULES` as
the regression reference.
"""
from typing import Any, Dict, List, Optional, Tuple

MAHARASHTRA_CROP_LABELS: Dict[str, str] = {
    "rabi_jowar": "Rabi Jowar (Sorghum)",
    "chickpea": "Chickpea (Gram)",
    "wheat": "Wheat",
    "safflower": "Safflower",
    "sunflower": "Sunflower",
    "rabi_maize": "Rabi Maize",
    "linseed": "Linseed",
    "rabi_rice": "Rabi Rice",
    "groundnut": "Groundnut (Rabi/Summer)",
    "sesame": "Sesame",
    "wal_pulses": "Wal / Cowpea / Rabi Pulses",
}

MPKV_JURISDICTION_DISTRICTS = {
    "Pune",
    "Solapur",
    "Satara",
    "Sangli",
    "Kolhapur",
    "Ahmednagar",
    "Nashik",
    "Dhule",
    "Nandurbar",
    "Jalgaon",
}

# Verified ICAR-CRIDA PDF URLs and documented Section 1.12 metadata for all 36 districts
DISTRICT_METADATA: Dict[str, Dict[str, Any]] = {
    # Western Maharashtra (MPKV Rahuri)
    "Pune": {
        "region": "Western Maharashtra",
        "sau": "MPKV Rahuri",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MPKVV,%20Rahuri/MH8-%20PUNE%2031.03.2011.pdf",
        "section_or_page": "Section 1.12 (Page 7)",
        "covered": True,
        "gap_reason": None,
    },
    "Solapur": {
        "region": "Western Maharashtra",
        "sau": "MPKV Rahuri",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MPKVV,%20Rahuri/MH1-Solapur%203.2.2011.pdf",
        "section_or_page": "Section 1.12 (Page 6)",
        "covered": True,
        "gap_reason": None,
    },
    "Satara": {
        "region": "Western Maharashtra",
        "sau": "MPKV Rahuri",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MPKVV,%20Rahuri/MH10-SATARA%2031.03.2011.pdf",
        "section_or_page": "Section 1.12 (Pages 7-8)",
        "covered": True,
        "gap_reason": None,
    },
    "Sangli": {
        "region": "Western Maharashtra",
        "sau": "MPKV Rahuri",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MPKVV,%20Rahuri/MH9-SANGLI%2031.03.2011.pdf",
        "section_or_page": "Section 1.12 (Pages 6-7)",
        "covered": True,
        "gap_reason": None,
    },
    "Kolhapur": {
        "region": "Western Maharashtra",
        "sau": "MPKV Rahuri",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MPKVV,%20Rahuri/MH5-%20KOLHAPUR%2031.03.2011.pdf",
        "section_or_page": "Section 1.12 (Page 7)",
        "covered": True,
        "gap_reason": None,
    },
    # North Maharashtra & Khandesh (MPKV Rahuri)
    "Ahmednagar": {
        "region": "North Maharashtra",
        "sau": "MPKV Rahuri",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MPKVV,%20Rahuri/MH2-AHMEDNAGAR%2031.03.2011.pdf",
        "section_or_page": "Section 1.12 (Page 7)",
        "covered": True,
        "gap_reason": None,
    },
    "Nashik": {
        "region": "North Maharashtra",
        "sau": "MPKV Rahuri",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MPKVV,%20Rahuri/MH7-NASIK%2031.03.2011.pdf",
        "section_or_page": "Section 1.12 (Page 5)",
        "covered": True,
        "gap_reason": None,
    },
    "Dhule": {
        "region": "North Maharashtra",
        "sau": "MPKV Rahuri",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MPKVV,%20Rahuri/MH3-DHULE%2031.03.2011.pdf",
        "section_or_page": "Section 1.12 (Page 6)",
        "covered": True,
        "gap_reason": None,
    },
    "Nandurbar": {
        "region": "North Maharashtra",
        "sau": "MPKV Rahuri",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MPKVV,%20Rahuri/MH6-NANDURBAR%2031.03.2011.pdf",
        "section_or_page": "Section 1.12 (Page 7)",
        "covered": True,
        "gap_reason": None,
    },
    "Jalgaon": {
        "region": "North Maharashtra",
        "sau": "MPKV Rahuri",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MPKVV,%20Rahuri/MH4-JALGAON%2031.03.2011.pdf",
        "section_or_page": "Section 1.12 (Page 7)",
        "covered": True,
        "gap_reason": None,
    },
    # Marathwada (VNMKV / MAU Parbhani)
    "Chhatrapati Sambhajinagar": {
        "region": "Marathwada",
        "sau": "MAU Parbhani (VNMKV)",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MAU,%20Parbhani/Maharashtra%2026-Aurangabad-3%201-12-2011.pdf",
        "section_or_page": "Section 1.12 (Page 5)",
        "covered": True,
        "gap_reason": None,
    },
    "Beed": {
        "region": "Marathwada",
        "sau": "MAU Parbhani (VNMKV)",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MAU,%20Parbhani/Maharashtra%2027-Beed-3%201-12-2011.pdf",
        "section_or_page": "Section 1.12 (Page 5)",
        "covered": True,
        "gap_reason": None,
    },
    "Latur": {
        "region": "Marathwada",
        "sau": "MAU Parbhani (VNMKV)",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MAU,%20Parbhani/Maharashtra%2028%20-Latur-%2031-12-2011.pdf",
        "section_or_page": "Section 1.12 (Page 6)",
        "covered": True,
        "gap_reason": None,
    },
    "Nanded": {
        "region": "Marathwada",
        "sau": "MAU Parbhani (VNMKV)",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MAU,%20Parbhani/Maharashtra%2029-Nanded-%2031-12-2011.pdf",
        "section_or_page": "Section 1.12 (Page 5)",
        "covered": True,
        "gap_reason": None,
    },
    "Dharashiv": {
        "region": "Marathwada",
        "sau": "MAU Parbhani (VNMKV)",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MAU,%20Parbhani/Maharashtra%2030-Osmanabad-%2031-12-2011.pdf",
        "section_or_page": "Section 1.12 (Page 5)",
        "covered": True,
        "gap_reason": None,
    },
    "Parbhani": {
        "region": "Marathwada",
        "sau": "MAU Parbhani (VNMKV)",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MAU,%20Parbhani/Maharashtra%2031-Parbhani-%2031-12-2011.pdf",
        "section_or_page": "Section 1.12 (Page 7)",
        "covered": True,
        "gap_reason": None,
    },
    "Hingoli": {
        "region": "Marathwada",
        "sau": "MAU Parbhani (VNMKV)",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MAU,%20Parbhani/Maharashtra%2032-Hingoli-%2031-12-2011.pdf",
        "section_or_page": "Section 1.12 (Page 6)",
        "covered": True,
        "gap_reason": None,
    },
    "Jalna": {
        "region": "Marathwada",
        "sau": "MAU Parbhani (VNMKV)",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MAU,%20Parbhani/Maharashtra%2033-Jalna-31-12-2011.pdf",
        "section_or_page": "Section 1.12 (Page 6)",
        "covered": True,
        "gap_reason": None,
    },
    # Vidarbha (Dr. PDKV Akola)
    "Akola": {
        "region": "Vidarbha",
        "sau": "Dr. PDKV Akola",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/PDKV,%20Akola/Akola.pdf",
        "section_or_page": "Section 1.12 (Page 8)",
        "covered": True,
        "gap_reason": None,
    },
    "Amravati": {
        "region": "Vidarbha",
        "sau": "Dr. PDKV Akola",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/PDKV,%20Akola/Amravati.pdf",
        "section_or_page": "Section 1.12 (Page 7)",
        "covered": True,
        "gap_reason": None,
    },
    "Bhandara": {
        "region": "Vidarbha",
        "sau": "Dr. PDKV Akola",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/PDKV,%20Akola/Bhandara.pdf",
        "section_or_page": "Section 1.12 (Page 7)",
        "covered": True,
        "gap_reason": None,
    },
    "Buldhana": {
        "region": "Vidarbha",
        "sau": "Dr. PDKV Akola",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/PDKV,%20Akola/Buldhana.pdf",
        "section_or_page": "Section 1.12 (Page 8)",
        "covered": True,
        "gap_reason": None,
    },
    "Chandrapur": {
        "region": "Vidarbha",
        "sau": "Dr. PDKV Akola",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/PDKV,%20Akola/Chandrapur.pdf",
        "section_or_page": "Section 1.12 (Page 7)",
        "covered": True,
        "gap_reason": None,
    },
    "Gadchiroli": {
        "region": "Vidarbha",
        "sau": "Dr. PDKV Akola",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/PDKV,%20Akola/Gadchiroli.pdf",
        "section_or_page": "Section 1.12 (Page 7)",
        "covered": True,
        "gap_reason": None,
    },
    "Gondia": {
        "region": "Vidarbha",
        "sau": "Dr. PDKV Akola",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/PDKV,%20Akola/Gondia.pdf",
        "section_or_page": "Section 1.12 (Page 6)",
        "covered": True,
        "gap_reason": None,
    },
    "Nagpur": {
        "region": "Vidarbha",
        "sau": "Dr. PDKV Akola",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/PDKV,%20Akola/Nagpur.pdf",
        "section_or_page": "Section 1.12 (Page 7)",
        "covered": True,
        "gap_reason": None,
    },
    "Wardha": {
        "region": "Vidarbha",
        "sau": "Dr. PDKV Akola",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/PDKV,%20Akola/Wardha.pdf",
        "section_or_page": "Section 1.12 (Page 7)",
        "covered": True,
        "gap_reason": None,
    },
    "Washim": {
        "region": "Vidarbha",
        "sau": "Dr. PDKV Akola",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/PDKV,%20Akola/Washim.pdf",
        "section_or_page": "Section 1.12 (Page 7)",
        "covered": True,
        "gap_reason": None,
    },
    "Yavatmal": {
        "region": "Vidarbha",
        "sau": "Dr. PDKV Akola",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/PDKV,%20Akola/Yavatmal.pdf",
        "section_or_page": "Section 1.12 (Pages 6-7)",
        "covered": False,
        "gap_reason": (
            "Published ICAR-CRIDA Yavatmal Section 1.12 (pp. 6-7) lists Kharif crops only; "
            "both Rabi-Rainfed and Rabi-Irrigated rows are blank ('-')."
        ),
    },
    # Konkan (Dr. BSKKV Dapoli + Urban Mumbai)
    "Thane": {
        "region": "Konkan",
        "sau": "Dr. BSKKV Dapoli",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/BSKKV,%20Dapoli/MH22-Thane%20%2004.10.2011.pdf",
        "section_or_page": "Section 1.12 (Page 6)",
        "covered": True,
        "gap_reason": None,
    },
    "Palghar": {
        "region": "Konkan",
        "sau": "Dr. BSKKV Dapoli",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/MH34-Palghar-07.05.2016.pdf",
        "section_or_page": "Section 1.12 (Page 6)",
        "covered": True,
        "gap_reason": None,
    },
    "Raigad": {
        "region": "Konkan",
        "sau": "Dr. BSKKV Dapoli",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/BSKKV,%20Dapoli/MH23-Raigarh%2004.10.2011.pdf",
        "section_or_page": "Section 1.12 (Page 7)",
        "covered": True,
        "gap_reason": None,
    },
    "Ratnagiri": {
        "region": "Konkan",
        "sau": "Dr. BSKKV Dapoli",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/BSKKV,%20Dapoli/MH24-Ratnagiri%2004.10.2011.pdf",
        "section_or_page": "Section 1.12 (Page 7)",
        "covered": True,
        "gap_reason": None,
    },
    "Sindhudurg": {
        "region": "Konkan",
        "sau": "Dr. BSKKV Dapoli",
        "url": "https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra(Pdf)/BSKKV,%20Dapoli/MH25-Sindhudurg%2004.10.2011.pdf",
        "section_or_page": "Section 1.12 (Page 7)",
        "covered": True,
        "gap_reason": None,
    },
    "Mumbai City": {
        "region": "Konkan",
        "sau": "Urban (no CRIDA CP)",
        "url": None,
        "section_or_page": "Not published",
        "covered": False,
        "gap_reason": "Urban island district; no ICAR-CRIDA Agriculture Contingency Plan exists.",
    },
    "Mumbai Suburban": {
        "region": "Konkan",
        "sau": "Urban (no CRIDA CP)",
        "url": None,
        "section_or_page": "Not published",
        "covered": False,
        "gap_reason": "Urban suburban district; no ICAR-CRIDA Agriculture Contingency Plan exists.",
    },
}


def _make_crida_rule(
    district: str,
    crop: str,
    regime: str,
    start_mmdd: Optional[Tuple[int, int]],
    end_mmdd: Optional[Tuple[int, int]],
    label: str,
    *,
    note: str = "",
) -> Dict[str, Any]:
    meta = DISTRICT_METADATA[district]
    code_dist = district.upper().replace(" ", "_")
    code_crop = crop.upper()
    code_reg = "RAINFED" if regime == "rainfed" else "IRRIGATED"
    return {
        "rule_id": f"CRIDA-{code_dist}-1.12-{code_crop}-{code_reg}",
        "crop": crop,
        "district": district,
        "geographic_scope": f"{district} district, {meta['region']}, Maharashtra",
        "scope_level": "district_general",
        "applicable_varieties": [],
        "season": "rabi",
        "irrigation_regime": regime,
        "window_start": start_mmdd,
        "window_end": end_mmdd,
        "window_label": label,
        "rule_type": "recurring_calendar",
        "publisher": f"ICAR-CRIDA / {meta['sau']}",
        "document_title": f"Agriculture Contingency Plan for District: {district}",
        "url": meta["url"],
        "section_or_page": meta["section_or_page"],
        "publication_date": "CRIDA District Contingency Plan",
        "is_blank_in_source": start_mmdd is None,
        "variety_notes": f"District-level CRIDA Section 1.12 calendar for {district} (no variety restriction).",
        "condition_note": note or f"{regime.replace('_', ' ').title()} Rabi {MAHARASHTRA_CROP_LABELS[crop]} window in {district}.",
    }


# Explicit district-level Rabi rules for the 32 newly covered districts
# (Pune uses utils.crop_planner.PUNE_RABI_RULES directly).
_RAW_DISTRICT_WINDOWS: Dict[str, List[Tuple[str, str, Optional[Tuple[int, int]], Optional[Tuple[int, int]], str]]] = {
    # Western Maharashtra
    "Solapur": [
        ("rabi_jowar", "rainfed", (9, 15), (10, 15), "15 Sep - 15 Oct"),
        ("rabi_jowar", "assured_irrigation", (9, 30), (10, 15), "30 Sep - 15 Oct"),
        ("chickpea", "rainfed", (9, 25), (10, 15), "25 Sep - 15 Oct"),
        ("chickpea", "assured_irrigation", (10, 20), (11, 20), "20 Oct - 20 Nov"),
        ("wheat", "assured_irrigation", (11, 15), (12, 15), "15 Nov - 15 Dec"),
        ("safflower", "rainfed", (9, 15), (10, 15), "15 Sep - 15 Oct"),
        ("safflower", "assured_irrigation", (9, 15), (10, 30), "15 Sep - 30 Oct"),
        ("sunflower", "rainfed", (9, 15), (10, 15), "15 Sep - 15 Oct"),
        ("sunflower", "assured_irrigation", (9, 15), (10, 30), "15 Sep - 30 Oct"),
    ],
    "Satara": [
        ("rabi_jowar", "rainfed", (9, 15), (10, 15), "15 Sep - 15 Oct"),
        ("chickpea", "rainfed", (9, 15), (10, 15), "15 Sep - 15 Oct"),
        ("wheat", "assured_irrigation", (11, 1), (11, 15), "1 Nov - 15 Nov (1st fortnight Nov)"),
    ],
    "Sangli": [
        ("rabi_jowar", "rainfed", (9, 15), (10, 15), "15 Sep - 15 Oct"),
        ("rabi_jowar", "assured_irrigation", (9, 30), (10, 15), "30 Sep - 15 Oct"),
    ],
    "Kolhapur": [
        ("wheat", "assured_irrigation", (10, 1), (11, 15), "1 Oct - 15 Nov (1st fortnight Oct - 1st fortnight Nov)"),
        ("chickpea", "assured_irrigation", (10, 20), (11, 10), "20 Oct - 10 Nov"),
    ],
    # North Maharashtra
    "Ahmednagar": [
        ("rabi_jowar", "rainfed", (9, 15), (10, 15), "15 Sep - 15 Oct"),
        ("chickpea", "rainfed", (9, 15), (9, 25), "15 Sep - 25 Sep"),
        ("chickpea", "assured_irrigation", (10, 20), (11, 10), "20 Oct - 10 Nov"),
        ("wheat", "assured_irrigation", (11, 1), (11, 15), "1 Nov - 15 Nov"),
    ],
    "Nashik": [
        ("wheat", "assured_irrigation", (11, 1), (11, 15), "1 Nov - 15 Nov (1st fortnight Nov)"),
    ],
    "Dhule": [
        ("rabi_jowar", "rainfed", (9, 15), (10, 15), "15 Sep - 15 Oct (3rd wk Sep - 2nd wk Oct)"),
        ("chickpea", "rainfed", (10, 8), (11, 15), "8 Oct - 15 Nov (2nd wk Oct - 2nd wk Nov)"),
    ],
    "Nandurbar": [
        ("rabi_jowar", "rainfed", (9, 15), (10, 15), "15 Sep - 15 Oct (3rd wk Sep - 2nd wk Oct)"),
        ("chickpea", "rainfed", (10, 8), (11, 15), "8 Oct - 15 Nov (2nd wk Oct - 2nd wk Nov)"),
    ],
    "Jalgaon": [
        ("rabi_jowar", "rainfed", (9, 15), (10, 7), "15 Sep - 7 Oct (3rd wk Sep - 1st wk Oct)"),
        ("rabi_maize", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov (3rd wk Oct - mid Nov)"),
    ],
    # Marathwada
    "Chhatrapati Sambhajinagar": [
        ("wheat", "assured_irrigation", (11, 1), (11, 20), "1 Nov - 20 Nov"),
        ("chickpea", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("chickpea", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("rabi_jowar", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("rabi_jowar", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("safflower", "rainfed", (9, 15), (10, 15), "15 Sep - 15 Oct"),
        ("safflower", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("rabi_maize", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
    ],
    "Beed": [
        ("wheat", "assured_irrigation", (11, 1), (11, 20), "1 Nov - 20 Nov"),
        ("chickpea", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("chickpea", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("rabi_jowar", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("rabi_jowar", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("safflower", "rainfed", (9, 25), (10, 15), "25 Sep - 15 Oct"),
        ("safflower", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
    ],
    "Latur": [
        ("wheat", "assured_irrigation", (11, 1), (11, 20), "1 Nov - 20 Nov"),
        ("rabi_jowar", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("rabi_jowar", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("chickpea", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("chickpea", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("safflower", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("safflower", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("sunflower", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("sunflower", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
    ],
    "Nanded": [
        ("wheat", "rainfed", (10, 15), (10, 30), "15 Oct - 30 Oct"),
        ("wheat", "assured_irrigation", (11, 15), (12, 15), "15 Nov - 15 Dec"),
        ("rabi_jowar", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("rabi_jowar", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("chickpea", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("chickpea", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("safflower", "rainfed", (9, 15), (10, 15), "15 Sep - 15 Oct"),
    ],
    "Dharashiv": [
        ("wheat", "assured_irrigation", (11, 1), (11, 20), "1 Nov - 20 Nov"),
        ("rabi_jowar", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("rabi_jowar", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("chickpea", "rainfed", (10, 15), (10, 30), "15 Oct - 30 Oct"),
        ("chickpea", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("safflower", "rainfed", (9, 15), (10, 15), "15 Sep - 15 Oct"),
        ("safflower", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("sunflower", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("sunflower", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
    ],
    "Parbhani": [
        ("wheat", "assured_irrigation", (11, 1), (11, 20), "1 Nov - 20 Nov"),
        ("rabi_jowar", "rainfed", (9, 23), (10, 15), "23 Sep - 15 Oct"),
        ("rabi_jowar", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("chickpea", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("chickpea", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("safflower", "rainfed", (9, 23), (10, 15), "23 Sep - 15 Oct"),
        ("safflower", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
    ],
    "Hingoli": [
        ("wheat", "assured_irrigation", (11, 1), (11, 20), "1 Nov - 20 Nov"),
        ("rabi_jowar", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("rabi_jowar", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("chickpea", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("chickpea", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("safflower", "rainfed", (9, 15), (10, 15), "15 Sep - 15 Oct"),
        ("safflower", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("sunflower", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("sunflower", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
    ],
    "Jalna": [
        ("wheat", "assured_irrigation", (11, 1), (11, 20), "1 Nov - 20 Nov"),
        ("chickpea", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("chickpea", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("rabi_jowar", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("rabi_jowar", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("safflower", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("safflower", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("sunflower", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("sunflower", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
    ],
    # Vidarbha (note Yavatmal has all blank Rabi rows in Sec 1.12 -> zero usable rules)
    "Akola": [
        ("wheat", "assured_irrigation", (11, 1), (11, 15), "1 Nov - 15 Nov"),
        ("chickpea", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("safflower", "assured_irrigation", (10, 1), (10, 30), "1 Oct - 30 Oct"),
    ],
    "Amravati": [
        ("wheat", "assured_irrigation", (11, 1), (11, 15), "1 Nov - 15 Nov"),
        ("chickpea", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("chickpea", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("safflower", "rainfed", (9, 25), (10, 7), "25 Sep - 7 Oct"),
        ("safflower", "assured_irrigation", (10, 1), (10, 30), "1 Oct - 30 Oct"),
    ],
    "Bhandara": [
        ("linseed", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("linseed", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("chickpea", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("chickpea", "assured_irrigation", (10, 15), (10, 25), "15 Oct - 25 Oct"),
    ],
    "Buldhana": [
        ("chickpea", "rainfed", (10, 8), (10, 15), "8 Oct - 15 Oct (2nd wk Oct)"),
        ("safflower", "rainfed", (9, 15), (10, 7), "15 Sep - 7 Oct (3rd wk Sep - 1st wk Oct)"),
        ("wheat", "assured_irrigation", (11, 1), (12, 15), "1 Nov - 15 Dec (1st wk Nov - 15 Dec)"),
    ],
    "Chandrapur": [
        ("rabi_jowar", "rainfed", (9, 27), (9, 30), "27 Sep - 30 Sep"),
        ("rabi_jowar", "assured_irrigation", (9, 27), (9, 30), "27 Sep - 30 Sep"),
        ("chickpea", "rainfed", (10, 1), (11, 4), "1 Oct - 4 Nov"),
        ("chickpea", "assured_irrigation", (10, 1), (11, 4), "1 Oct - 4 Nov"),
        ("wheat", "rainfed", (11, 5), (12, 2), "5 Nov - 2 Dec"),
        ("wheat", "assured_irrigation", (11, 5), (12, 2), "5 Nov - 2 Dec"),
    ],
    "Gadchiroli": [
        ("rabi_jowar", "rainfed", (9, 27), (9, 30), "27 Sep - 30 Sep"),
        ("chickpea", "rainfed", (10, 1), (11, 4), "1 Oct - 4 Nov"),
        ("wheat", "rainfed", (11, 5), (12, 2), "5 Nov - 2 Dec"),
    ],
    "Gondia": [
        ("wheat", "assured_irrigation", (11, 15), (12, 15), "15 Nov - 15 Dec"),
        ("chickpea", "rainfed", (11, 15), (12, 15), "15 Nov - 15 Dec"),
        ("chickpea", "assured_irrigation", (11, 15), (12, 15), "15 Nov - 15 Dec"),
    ],
    "Nagpur": [
        ("wheat", "assured_irrigation", (11, 1), (11, 15), "1 Nov - 15 Nov"),
        ("chickpea", "rainfed", (10, 1), (10, 15), "1 Oct - 15 Oct"),
        ("chickpea", "assured_irrigation", (10, 15), (11, 1), "15 Oct - 1 Nov"),
    ],
    "Wardha": [
        ("chickpea", "rainfed", (10, 15), (11, 15), "15 Oct - 15 Nov"),
        ("wheat", "assured_irrigation", (11, 15), (12, 15), "15 Nov - 15 Dec"),
    ],
    "Washim": [
        ("chickpea", "rainfed", (10, 8), (10, 15), "8 Oct - 15 Oct (2nd wk Oct)"),
        ("safflower", "rainfed", (9, 15), (10, 7), "15 Sep - 7 Oct (3rd wk Sep - 1st wk Oct)"),
        ("wheat", "assured_irrigation", (11, 1), (12, 15), "1 Nov - 15 Dec (1st wk Nov - 15 Dec)"),
    ],
    # Konkan
    "Thane": [
        ("rabi_rice", "assured_irrigation", (12, 15), (12, 31), "15 Dec - 31 Dec (2nd fortnight Dec)"),
        ("groundnut", "assured_irrigation", (12, 15), (12, 31), "15 Dec - 31 Dec (2nd fortnight Dec)"),
        ("sesame", "assured_irrigation", (11, 15), (11, 30), "15 Nov - 30 Nov (2nd fortnight Nov)"),
    ],
    "Palghar": [
        ("rabi_rice", "assured_irrigation", (12, 15), (12, 31), "15 Dec - 31 Dec (2nd fortnight Dec)"),
        ("groundnut", "assured_irrigation", (12, 15), (12, 31), "15 Dec - 31 Dec (2nd fortnight Dec)"),
        ("sesame", "assured_irrigation", (11, 15), (11, 30), "15 Nov - 30 Nov (2nd fortnight Nov)"),
    ],
    "Raigad": [
        ("rabi_rice", "assured_irrigation", (11, 15), (11, 30), "15 Nov - 30 Nov (2nd fortnight Nov)"),
        ("groundnut", "assured_irrigation", (12, 15), (12, 31), "15 Dec - 31 Dec (2nd fortnight Dec)"),
        ("wal_pulses", "assured_irrigation", (10, 15), (11, 15), "15 Oct - 15 Nov (Cowpea/Wal/Pulses)"),
    ],
    "Ratnagiri": [
        ("rabi_rice", "assured_irrigation", (11, 8), (12, 14), "8 Nov - 14 Dec (2nd wk Nov - 2nd wk Dec)"),
        ("groundnut", "assured_irrigation", (12, 8), (1, 14), "8 Dec - 14 Jan (2nd wk Dec - 2nd wk Jan)"),
    ],
    "Sindhudurg": [
        ("rabi_rice", "assured_irrigation", (11, 8), (12, 14), "8 Nov - 14 Dec (2nd wk Nov - 2nd wk Dec)"),
        ("groundnut", "assured_irrigation", (12, 8), (1, 14), "8 Dec - 14 Jan (2nd wk Dec - 2nd wk Jan)"),
        ("wal_pulses", "assured_irrigation", (10, 8), (11, 14), "8 Oct - 14 Nov (2nd wk Oct - 2nd wk Nov)"),
    ],
}

MAHARASHTRA_CRIDA_RABI_RULES: List[Dict[str, Any]] = [
    _make_crida_rule(dist, crop, regime, start_mmdd, end_mmdd, label)
    for dist, rows in _RAW_DISTRICT_WINDOWS.items()
    for (crop, regime, start_mmdd, end_mmdd, label) in rows
]


def get_rules_for_district(
    district: str,
    *,
    pune_rules: List[Dict[str, Any]],
    baseline_calendar_only: bool = False,
) -> List[Dict[str, Any]]:
    """Return rules strictly scoped to `district` (and regional SAU scope where applicable)."""
    if district == "Pune":
        if baseline_calendar_only:
            return [r for r in pune_rules if "CRIDA-PUNE-1.12" in r["rule_id"]]
        return list(pune_rules)

    dist_rules = [r for r in MAHARASHTRA_CRIDA_RABI_RULES if r["district"] == district]
    if baseline_calendar_only or district not in MPKV_JURISDICTION_DISTRICTS:
        return dist_rules

    # Apply MPKV variety-specific compendia ONLY within MPKV Rahuri's 10-district jurisdiction
    # and ONLY for crops that already exist in that district's CRIDA Sec 1.12 crop list.
    dist_crops = {r["crop"] for r in dist_rules}
    mpkv_var_rules = [
        {**r, "district": district}
        for r in pune_rules
        if r.get("scope_level") == "variety_specific" and r["crop"] in dist_crops
    ]
    return dist_rules + mpkv_var_rules


def get_district_crops(district: str, pune_rules: List[Dict[str, Any]]) -> List[str]:
    """Return ordered list of documented Rabi crop keys for a covered district."""
    if district == "Pune":
        return ["rabi_jowar", "chickpea", "wheat"]
    seen: List[str] = []
    for r in MAHARASHTRA_CRIDA_RABI_RULES:
        if r["district"] == district and r["crop"] not in seen:
            seen.append(r["crop"])
    return seen


def get_maharashtra_district_coverage_table() -> Dict[str, Any]:
    """Build statewide 36-district coverage summary with URLs, crops, and evidence gaps."""
    rows: List[Dict[str, Any]] = []
    covered_count = 0
    for dist, meta in DISTRICT_METADATA.items():
        if dist == "Pune":
            crops = ["Rabi Jowar (Sorghum)", "Chickpea (Gram)", "Wheat"]
        else:
            crops = [
                MAHARASHTRA_CROP_LABELS[c]
                for c in get_district_crops(dist, [])
            ]
        is_cov = bool(meta["covered"]) and len(crops) > 0
        if is_cov:
            covered_count += 1
        rows.append({
            "District": dist,
            "Region": meta["region"],
            "SAU / Publisher": meta["sau"],
            "Status": "Covered" if is_cov else "Evidence gap",
            "Covered": is_cov,
            "Documented Rabi Crops": ", ".join(crops) if crops else "None in Sec 1.12",
            "Section / Page": meta["section_or_page"],
            "Document URL": meta["url"] or "Unavailable",
            "Gap Note": meta["gap_reason"] or "-",
        })
    return {
        "total_districts": len(DISTRICT_METADATA),
        "covered_districts": covered_count,
        "gap_districts": len(DISTRICT_METADATA) - covered_count,
        "rows": rows,
    }
