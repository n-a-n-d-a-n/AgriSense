from io import BytesIO
from urllib.parse import parse_qs, urlsplit

import pdfplumber
import pytest
from utils.market import market_context
from utils.pdfexport import farmer_pdf
from utils.shared_records import share_record, shared_record
from utils.geo import point_radius_to_geojson


def test_market_sample_is_labeled(monkeypatch):
    monkeypatch.delenv("DATA_GOV_IN_API_KEY", raising=False)
    result = market_context("wheat")
    assert "sample" in result["source"] and len(result["rows"]) == 2
    assert not market_context("unknown")["rows"]


@pytest.mark.parametrize("language", ["en", "mr", "hi"])
def test_one_page_and_scoped_share(tmp_path, monkeypatch, language):
    monkeypatch.setenv("AGRISENSE_DATA_DIR", str(tmp_path))
    rec = {"field_id": "FLD-1", "actual_sowing_date": "2026-06-15", "workspace_key": "secret",
           "polygon_geojson": point_radius_to_geojson(18.15, 74.58, .1)}
    url = share_record(rec, "https://example.org/app?ws=secret")
    assert "secret" not in url
    public = shared_record(parse_qs(urlsplit(url).query)["record"][0])
    assert public["field_id"] == "FLD-1" and "workspace_key" not in public
    with pdfplumber.open(BytesIO(farmer_pdf(rec, None, url, language))) as doc:
        assert len(doc.pages) == 1 and len(doc.pages[0].images) == 2
