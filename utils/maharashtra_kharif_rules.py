"""Kharif-only transcriptions of ICAR-CRIDA district plan §1.12.

Rows below refer to the district PDF URLs in DISTRICT_METADATA. Only unambiguous
date cells are encoded; omissions mean unverified, never unsuitable.
"""
from datetime import date
from utils.maharashtra_rabi_rules import DISTRICT_METADATA

CROPS = {"cotton": "Cotton", "soybean": "Soybean", "tur": "Tur (Pigeon pea)",
         "jowar": "Kharif Jowar (Sorghum)", "bajra": "Bajra (Pearl millet)", "sugarcane": "Sugarcane"}

# District(s), PDF page, water regime, crop column(s), printed window.
# Grouped cells correspond to the same printed dates in each named document.
_CELLS = [
    # ICAR-CRIDA, Sangli §1.12. Exclude the separate sugarcane planting schedules.
    ("Sangli", 6, "rainfed", "jowar soybean", "06-15", "06-30"),
    ("Sangli", 6, "rainfed", "bajra", "06-15", "07-15"),
    ("Sangli", 6, "assured_irrigation", "jowar", "06-15", "06-30"),
    ("Sangli", 6, "assured_irrigation", "soybean", "05-15", "05-30"),
    # Amravati §1.12. Pre-monsoon irrigated cotton has extra conditions.
    ("Amravati", 7, "rainfed", "cotton", "06-15", "06-30"),
    ("Amravati", 7, "rainfed", "soybean", "06-15", "07-15"),
    ("Amravati", 7, "rainfed", "tur jowar", "06-15", "07-10"),
    ("Pune", 7, "rainfed", "bajra jowar", "06-15", "07-15"),
    ("Solapur", 6, "rainfed", "tur", "06-15", "07-15"),
    ("Solapur", 6, "assured_irrigation", "tur", "07-15", "08-15"),
    ("Satara", 7, "rainfed", "soybean", "06-15", "07-10"),
    ("Ahmednagar", 7, "rainfed", "soybean bajra", "06-15", "07-15"),
    ("Ahmednagar", 7, "assured_irrigation", "soybean", "07-15", "07-25"),
    ("Ahmednagar", 7, "assured_irrigation", "bajra", "06-15", "07-15"),
    ("Ahmednagar", 7, "assured_irrigation", "sugarcane", "07-15", "08-15"),  # Adsali only
    ("Akola", 8, "rainfed", "cotton", "06-15", "06-30"),
    ("Akola", 8, "rainfed", "soybean", "06-15", "07-15"),
    ("Akola", 8, "rainfed", "tur jowar", "06-15", "07-10"),
    ("Bhandara", 7, "rainfed", "soybean", "06-15", "07-15"),
    ("Bhandara", 7, "rainfed", "tur", "06-15", "07-07"),
    ("Buldhana", 8, "rainfed", "cotton soybean", "06-20", "07-15"),
    ("Buldhana", 8, "rainfed", "jowar", "06-20", "07-10"),
    ("Chandrapur,Gadchiroli", 7, "rainfed", "cotton tur soybean", "06-18", "07-01"),
    ("Nagpur", 7, "rainfed", "cotton jowar", "06-20", "07-10"),
    ("Nagpur", 7, "rainfed", "soybean tur", "06-20", "07-15"),
    ("Wardha", 7, "rainfed", "cotton", "06-20", "07-10"),
    ("Wardha", 7, "rainfed", "soybean tur", "06-15", "07-15"),
    ("Washim", 7, "rainfed", "cotton soybean", "06-20", "07-15"),
    ("Washim", 7, "rainfed", "jowar", "06-20", "07-10"),
    ("Yavatmal", 6, "rainfed", "cotton soybean", "06-20", "07-15"),
    ("Beed,Nanded", 5, "rainfed", "cotton soybean jowar", "06-15", "07-15"),
    ("Beed,Chhatrapati Sambhajinagar", 5, "rainfed", "bajra tur", "06-15", "07-30"),
    ("Chhatrapati Sambhajinagar", 5, "rainfed", "cotton jowar", "06-15", "07-15"),
    ("Chhatrapati Sambhajinagar", 5, "assured_irrigation", "bajra", "06-15", "07-30"),
    ("Beed,Nanded,Chhatrapati Sambhajinagar", 5, "assured_irrigation", "cotton", "05-15", "06-15"),
    ("Nanded", 5, "rainfed", "tur", "06-15", "07-30"),
    ("Latur", 6, "rainfed", "soybean jowar", "06-15", "07-15"),
    ("Latur,Hingoli,Jalna", 6, "rainfed", "tur", "06-15", "07-30"),
    ("Hingoli", 6, "rainfed", "cotton soybean jowar", "06-15", "07-15"),
    ("Hingoli,Jalna", 6, "assured_irrigation", "cotton", "05-15", "06-15"),
    ("Jalna", 6, "rainfed", "cotton", "06-15", "07-15"),
    ("Jalna", 6, "rainfed", "bajra", "06-15", "07-30"),
    ("Jalna", 6, "assured_irrigation", "tur", "05-15", "06-30"),
    ("Dharashiv", 5, "rainfed", "tur", "06-15", "07-15"),
    ("Dharashiv", 5, "rainfed", "jowar soybean", "06-15", "07-30"),
    ("Parbhani", 7, "rainfed", "cotton soybean jowar", "06-15", "07-15"),
    ("Parbhani", 7, "rainfed", "tur", "06-15", "07-30"),
    ("Parbhani", 7, "assured_irrigation", "cotton", "05-15", "06-15"),
]


def kharif_rules(district):
    rules = []
    for districts, page, regime, crops, start, end in _CELLS:
        if district not in districts.split(","):
            continue
        metadata = DISTRICT_METADATA[district]
        first, last = [date.fromisoformat(f"2000-{mmdd}") for mmdd in (start, end)]
        for crop in crops.split():
            label = f"{first:%d %b} - {last:%d %b}"
            if crop == "sugarcane":
                label = f"Adsali planting: {label}"
            rules.append({
                "rule_id": f"CRIDA-{district.upper().replace(' ', '_')}-1.12-KHARIF-{crop.upper()}-{regime.upper()}",
                "crop": crop, "district": district, "season": "kharif", "irrigation_regime": regime,
                "window_start": (first.month, first.day), "window_end": (last.month, last.day), "window_label": label,
                "scope_level": "district_general", "geographic_scope": f"{district} district, Maharashtra",
                "applicable_varieties": [], "rule_type": "recurring_calendar", "is_blank_in_source": False,
                "publisher": f"ICAR-CRIDA / {metadata['sau']}", "url": metadata["url"],
                "document_title": f"Agriculture Contingency Plan for District: {district}",
                "section_or_page": f"Section 1.12 (PDF page {page})", "publication_date": "District contingency plan",
                "variety_notes": "District calendar; no variety-specific claim.", "condition_note": label,
            })
    return rules


def kharif_coverage():
    rows = []
    for district in DISTRICT_METADATA:
        rules = kharif_rules(district)
        rows.append({"District": district, "Covered": bool(rules), "Status": "Verified windows" if rules else "Evidence gap",
                     "Documented Kharif Crops": ", ".join(sorted({CROPS[r["crop"]] for r in rules})),
                     "Document URL": DISTRICT_METADATA[district]["url"]})
    covered = sum(row["Covered"] for row in rows)
    return {"rows": rows, "covered_districts": covered, "total_districts": len(rows), "gap_districts": len(rows) - covered}
