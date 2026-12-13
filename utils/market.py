"""Comparable daily mandi quotations (INR/quintal), never trade recommendations."""
from datetime import datetime
import math
import os

import requests
from agents.report_validator import validate_report

COMMODITIES = {"cotton": "Cotton", "soybean": "Soyabean", "tur": "Arhar (Tur/Red Gram)(Whole)",
               "bajra": "Bajra(Pearl Millet/Cumbu)", "jowar": "Jowar(Sorghum)",
               "rabi_jowar": "Jowar(Sorghum)", "sugarcane": "Sugarcane", "wheat": "Wheat",
               "chickpea": "Bengal Gram(Gram)(Whole)"}
SAMPLES = {"wheat": (2800, 2830), "chickpea": (5600, 5550), "soybean": (4400, 4480),
           "cotton": (7000, 7010), "tur": (7200, 7160), "rabi_jowar": (3000, 3050),
           "jowar": (3000, 3050), "bajra": (2650, 2640), "sugarcane": (350, 355)}


def market_context(crop):
    commodity = COMMODITIES.get(crop)
    records = []
    key = os.getenv("DATA_GOV_IN_API_KEY")
    if commodity and key:
        try:
            response = requests.get("https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070",
                                    params={"api-key": key, "format": "json", "limit": 100,
                                            "filters[state]": "Maharashtra", "filters[commodity]": commodity},
                                    timeout=6)
            response.raise_for_status()
            for row in response.json()["records"]:
                if row["state"] != "Maharashtra" or row["commodity"].casefold() != commodity.casefold():
                    continue
                price = float(row["modal_price"])
                if not math.isfinite(price) or price <= 0:
                    continue
                day = datetime.strptime(row["arrival_date"], "%d/%m/%Y").date().isoformat()
                records.append({"date": day, "market": row["market"], "variety": row["variety"],
                                "grade": row.get("grade", ""), "INR/quintal": price})
        except (requests.RequestException, ValueError, TypeError, KeyError):
            records = []
    source = "Agmarknet / data.gov.in" if records else "Illustrative sample — not current prices"
    if not records:
        records = [{"date": f"2025-10-{day}", "market": "Demo mandi", "variety": "Demo", "grade": "Demo",
                    "INR/quintal": price} for day, price in zip(("01", "08"), SAMPLES.get(crop, ()))]
    note = "Market context only. Compare dated quotations for the same market, variety and grade."
    assert validate_report(note, {})["is_valid"]
    return {"source": source, "note": note, "rows": sorted(records, key=lambda r: r["date"])}
