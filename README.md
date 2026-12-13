# AgriSense

AgriSense is a Streamlit workspace for Maharashtra farmers to compare documented
sowing windows, record what they planted, and inspect dated satellite observations.

## Run locally

Use Python 3.11 in a virtual environment:

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Open `http://localhost:8501`. The scroll-driven 3D field tour and working tools share
one page. Select **Workspace** to skip the tour. No API keys are required.

## Features and evidence

- **Plan a crop:** choose a polygon or regional preset, intended sowing date,
  variety and irrigation. The Maharashtra Rabi coverage table lists all **36**
  districts; **33** have rules, while Yavatmal, Mumbai City and Mumbai Suburban
  have explicit gaps. Source IDs distinguish district evidence from regional
  rules and variety-specific guidance. The Pune regression reference preserves
  blank cells and conflicting windows rather than filling them in.
- **Monitor a field:** select AWS Earth Search for keyless Sentinel-2 L2A STAC/COG
  retrieval. Review clear-pixel quality, observation dates, NDVI and, where bands
  support them, NDMI and NDRE. Seasonal observations can support crop matching;
  sparse, ambiguous or non-agricultural evidence can withhold a label. A
  separate synthetic demonstration works offline. Map basemaps require internet.
- **Kharif calendars:** the app transcribes unambiguous Section 1.12 crop and
  irrigation cells from 21 district PDFs, for cotton, soybean, tur, jowar, bajra
  and Adsali sugarcane where documented. The other districts and unsupported
  regimes remain evidence gaps. A gap is not evidence of unsuitability.
- **Forecast and market context:** optionally view seven forecast days and compare
  Agmarknet modal prices in INR/quintal for crops that fit the window. Set
  `DATA_GOV_IN_API_KEY` for live quotes; otherwise the UI labels sample figures.
- **Languages and reports:** choose English, Marathi or Hindi in the sidebar.
  Plan summaries and alerts use deterministic templates. The one-page field PDF
  includes a parcel outline and QR for a read-only snapshot. Send the downloaded
  PDF as a WhatsApp document. Font: Noto Sans Devanagari, SIL Open Font License;
  see `assets/fonts/OFL.txt`.
- **My fields:** confirm an actual planting, save it under a private workspace key,
  reopen its assessment history, or export/import a portable planting JSON.
  A workspace key grants access to its records. Local data defaults to `data/`;
  set `AGRISENSE_DATA_DIR` to use another directory.
- **Field Assistant:** ask about a planning decision, compare irrigation scenarios,
  or inspect the source of an NDVI value. Preset questions work offline. Reports
  and answers distinguish farmer-entered facts, observations and estimates.
- **Scientific safeguards:** satellite patterns are not a laboratory diagnosis,
  a chemical prescription, or proof that weather caused damage. Check the field
  and consult an agronomist before acting on an interpretation.

## Architecture

```mermaid
flowchart TD
  UI[Streamlit field workspace]
  subgraph Planning
    D[Resolve district] --> R[Retrieve scoped rules] --> E[Evaluate rules]
    E -->|missing input| Q[Ask follow-up] --> X[Generate validated explanation]
    E -->|coverage or geometry gap| G[Record gap] --> X
    E -->|direct| X
  end
  subgraph Monitoring
    Geo[Fetch imagery and indices] --> I[Validate parcel quality]
    I -->|retry| W[Widen range and refetch] --> I
    I -->|error| Stop[End]
    I -->|accepted or insufficient| C[Crop eligibility and matching]
    C --> V[Heuristic vision assessment] --> A[Reasoning with weather] --> T[Validated report]
  end
  UI --> D
  UI --> Geo
```

`agents/planning_graph.py` and `agents/graph.py` implement the two LangGraph graphs.
`utils/` contains rules, providers, storage and exports; `ui/` contains Streamlit
views, and `website/` supplies the embedded 3D tour.

## Optional integrations

### Crop classifier

Curve matching is the default. `python -m scripts.train_crop_classifier` builds
a RandomForest from seeded **synthetic** four-stage curves. To train on labeled
data, pass `--input parcels.csv` or a GeoJSON FeatureCollection whose properties
contain `crop, ndvi_1, ndvi_2, ndvi_3, ndvi_4` and optional `ndmi, ndre`.
Features must be measured for the labeled polygons in advance. Enable the
artifact with `AGRISENSE_CROP_CLASSIFIER=random_forest` and optionally set
`AGRISENSE_CROP_MODEL`. Synthetic models are excluded from live decisions;
missing models and unsupported inputs retain the heuristic. Both methods respect
the observation-quality gates. `python -m scripts.evaluate_pipeline --classifier-only`
updates the synthetic holdout comparison; it is **not real-world accuracy**.

Copy `.env.example` to `.env` only if you want local settings. Sentinel Hub needs
its OAuth client ID and secret; Earth Search does not. Gemini can format reports
when configured. `AGRISENSE_TEMPLATE_REPORT_ONLY=1` selects deterministic report
text. `ALLOW_LIVE_FALLBACK_TO_MOCK=false` disables synthetic fallback on provider
failure. Imagery and report provenance are reported independently.

## API and VPS deployment

Run `uvicorn api.main:app --port 8000` alongside Streamlit, or on a VPS with
Docker Compose run `docker compose up --build -d`. The app and API share the
`field-data` volume. Both ports bind to loopback. Publish the app behind an HTTPS
reverse proxy with WebSocket support; set `AGRISENSE_PUBLIC_URL` to its reachable
URL before generating QR reports. Protect access to the app and API at the proxy,
particularly the operator settings. Back up the volume; keep `.env` out of images.
Run the daily alert job with `docker compose exec -T app python -m scripts.run_alerts`.
Configure optional service credentials in the container environment.

`/docs` describes `POST /monitor` and `POST /plan`; `GET /fields` and `GET /alerts`
require a private `X-Workspace-Key` header. Streamlit calls the graphs directly.
The **Evaluation** destination reads the checked-in benchmark file and separates
synthetic comparisons from live verification and independent field accuracy.

**Scheduled alerts:** run `python -m scripts.run_alerts` daily from the project
directory against the same `AGRISENSE_DATA_DIR` as Streamlit. For example, use
`30 7 * * * cd /path/to/AgriSense && .venv/bin/python -m scripts.run_alerts`.
The example Actions workflow requires an opted-in persistent self-hosted runner.
Accepted, newer live acquisitions are compared per planting; a first risk reading
establishes a reference. NDVI alerts require a real seasonal baseline. Synthetic
and quality-unknown scenes never trigger notifications. My fields shows the
private inbox. Set the workspace-specific SMTP or Twilio settings in `.env.example`
for external delivery. Channel failures leave the inbox entry intact.

## Tests

```sh
pytest tests/ -v
```

The suite covers parcel geometry, masks, spectral indices, provider failures,
seasonal evidence, scientific wording, district and variety rule scope, PDF
exports, workspace isolation and end-to-end Streamlit workflows.
