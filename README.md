<div align="center">

# AgriSense

### A Multi-Agent, Scientifically Guarded Framework for Satellite-Based Crop Monitoring and Pre-Sowing Planning in Maharashtra

[![Tests](https://github.com/n-a-n-d-a-n/AgriSense/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/n-a-n-d-a-n/AgriSense/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph-176B55)
![Streamlit](https://img.shields.io/badge/Frontend-Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![Sentinel-2](https://img.shields.io/badge/Imagery-Sentinel--2%20L2A-2D6A4F)
![Docker](https://img.shields.io/badge/Deployment-Docker-2496ED?logo=docker&logoColor=white)

**Plan before sowing. Monitor after planting. Understand the evidence behind every recommendation.**

[Planning demo](#offline-planning-demo) · [Features](#key-features) · [Architecture](#system-architecture) · [Installation](#getting-started) · [API](#rest-api) · [Testing](#testing-and-evaluation) · [Team](#team-contributions)

</div>

---

![AgriSense field tour showing the illustrated farm landscape](docs/images/tour.jpg)

**[Run the demo](#offline-planning-demo) · [Review the evidence](docs/validation.md) · [Configure storage](docs/operations.md) · [Release notes](docs/release-0.9.0.md)**

## Overview

AgriSense is a farmer-oriented agricultural decision-support and remote-sensing research prototype for Maharashtra, India. It combines documented agronomic rules, satellite-derived vegetation indices, weather context, machine learning, explainable AI and a persistent field workspace.

Unlike an approach that simply predicts a crop from a single satellite image or asks a language model to recommend a crop, AgriSense separates **pre-sowing planning** from **post-planting monitoring**. Two conditional LangGraph workflows use structured evidence, explicit uncertainty and validation rules to generate traceable outputs.

The project is an Engineering Design & Innovation (ED&I) team project. It is intended to support informed field inspection and planning, not to replace professional agronomic advice or laboratory diagnosis.

### What to look for

| Before sowing | After planting |
|---|---|
| Select **Plan a crop**, choose **Quick regional preset** and **Pune (Baramati)**, then try the 20 October example. Change irrigation to see how the decision changes. | Select **Monitor a field** and **Synthetic Raster** for a demonstration. Switch to **Earth Search** for an archive query. Check the acquisition date and pixel coverage before interpreting an index. |

[![District coverage for Rabi and Kharif](docs/images/coverage.jpg)](docs/images/coverage.jpg)

## Offline planning demo

**Why does the planner ask about irrigation?** Take one example field near Baramati in Pune district. Keep the crop (Rabi jowar) and sowing date (20 October 2026) fixed. Change only the water supply.

| Irrigation | District calendar | What the planner does |
|---|---|---|
| Unknown | Two different windows apply | Asks whether the field is rainfed or has assured irrigation |
| Rainfed | 15 September to 15 October | Flags 20 October as outside the window |
| Assured irrigation | 15 October to 30 October | Shows that 20 October fits the window |

After [installing the dependencies](#getting-started), run this from the repository root in the virtual environment. No API keys or running servers are needed.

```bash
python -m scripts.demo_planning
```

On Windows, use `.\.venv\Scripts\python.exe -m scripts.demo_planning` if the environment is inactive.

The [demo](scripts/demo_planning.py) skips online geocoding and runs the [planning graph](agents/planning_graph.py) with the built-in Baramati preset. It prints the source rule IDs and each step in the graph. Look for `ask_followup` in the first run. Both answers lead directly to an explanation.

This example uses the [Pune district calendar](utils/crop_planner.py) from ICAR-CRIDA section 1.12. It excludes variety-specific guidance and live advisories. A calendar match alone cannot establish field suitability.

[![Pune example showing the irrigation question and source references](docs/images/planner.jpg)](docs/images/planner.jpg)

### When should the system withhold a crop prediction?

A field can have a measurable vegetation index and still lack enough evidence to identify a crop. Run these checks after installing the Python dependencies.

```sh
python -m pytest -q tests/test_cloud_masking_and_pixel_quality.py tests/test_evidence_quality_and_terminology.py tests/test_false_crop_identification_fix.py
```

| Scenario | Expected behaviour |
| --- | --- |
| Cloud shadow crosses a field | Exclude contaminated pixels before computing indices. |
| Clear pixels cluster in one corner | Keep valid measurements and withhold a field-wide classification. |
| A residential area in Akola resembles a crop | Suppress the crop prediction when built-up land evidence contradicts it. |

These tests use controlled cases. Field accuracy requires independently labelled observations across locations and seasons.

## Problem statement

- Farmers need locally relevant sowing windows that account for season, location, irrigation and crop variety.
- Satellite observations can be misleading when clouds, mixed land cover, sparse observations or unreliable imagery are ignored.
- General-purpose AI may produce confident but unsupported explanations.
- Field observations, planting history and recommendations need to be tied to the correct parcel and observation date.

AgriSense addresses these problems with a rule-based planning engine, quality-gated remote sensing, scoped field records and validated explanations.

## Key features

| Capability | Implementation |
|---|---|
| Field selection | Draw or select a field polygon using an interactive labelled satellite map or regional preset |
| Pre-sowing planner | District-, season-, irrigation- and variety-scoped Rabi and Kharif sowing-window evaluation |
| Satellite monitoring | Sentinel-2 L2A imagery via Earth Search or Sentinel Hub, with acquisition dates and provenance |
| Spectral analysis | NDVI, NDMI and NDRE where required bands and valid pixels are available |
| Seasonal crop matching | Phenology curve matching with abstention for ambiguous or insufficient evidence |
| Optional ML classifier | Random Forest trained on four-stage vegetation features, with safeguards for synthetic models |
| Spatial analysis | Parcel anomaly overlays and comparisons of dated, aligned NDVI observations |
| Weather | Open-Meteo recent weather and seven-day precipitation forecast context |
| Field Assistant | Read-only scenario comparison, assessment inspection and crop-decision explanation |
| My fields | Private workspaces, planting confirmation, assessment history and JSON import/export |
| Market context | Agmarknet modal price comparisons, with clearly labelled illustrative fallback |
| Reports | Validated text, one-page PDF reports, parcel outline and read-only QR snapshot |
| Alerts | Scheduled monitoring, threshold crossings, private inbox and optional email/SMS/WhatsApp delivery |
| Localization | English, Marathi and Hindi |
| Web experience | Streamlit workspace, embedded scroll-driven 3D field tour, team and evaluation pages |
| Backend | FastAPI endpoints, Docker Compose and GitHub Actions |

## User workflow

```mermaid
flowchart TD
    A[Select or draw a field] --> B{Choose workflow}
    B -->|Before sowing| C[Select season, date, irrigation and varieties]
    C --> D[Resolve district and evaluate documented rules]
    D --> E[Review evidence and sowing windows]
    E --> F[Confirm actual planting]
    F --> G[Save to private workspace]
    B -->|Existing crop| H[Choose dates and imagery provider]
    G --> H
    H --> I[Retrieve and validate satellite observations]
    I --> J[Review indices, crop evidence and weather context]
    J --> K[Validated report and field history]
    K --> L[Optional scheduled alerts]
```

## System architecture

AgriSense uses two independent, stateful LangGraph workflows. The Streamlit interface calls the graphs directly; FastAPI exposes selected operations to other clients.

```mermaid
flowchart LR
    U[Farmer / operator] --> UI[Streamlit workspace]
    Client[API client] --> API[FastAPI]
    UI --> P[Planning graph]
    UI --> M[Monitoring graph]
    API --> P
    API --> M
    P --> R[District and agronomic rule base]
    M --> S[Sentinel-2 providers]
    M --> W[Weather context]
    P --> V[Validated explanations]
    M --> V
    UI --> F[Private field storage]
    API --> F
    F --> A[Scheduled alert agent]
    V --> UI
    UI --> PDF[PDF / QR reports]
    UI --> Q[Field Assistant]
    Q --> F
```

### 1. Pre-sowing planning graph

Implemented in [`agents/planning_graph.py`](agents/planning_graph.py).

```mermaid
flowchart TD
    Start([Start]) --> D[Resolve district]
    D --> R[Retrieve scoped rules]
    R --> E[Evaluate sowing windows]
    E -->|Missing decision-critical input| Q[Ask follow-up]
    E -->|Coverage or geometry gap| G[Record gap]
    E -->|Sufficient evidence| X[Generate explanation]
    Q --> X
    G --> X
    X --> End([Validated plan])
```

| Node | Responsibility |
|---|---|
| `resolve_district` | Identify field geography and district context |
| `retrieve_rules` | Retrieve applicable district/season rules and variety-scoped evidence |
| `evaluate_rules` | Compare requested date and irrigation against documented windows |
| `ask_followup` | Request decision-relevant missing information |
| `record_gap_branch` | Preserve unsupported or missing evidence rather than invent a rule |
| `generate_explanation` | Return a validated, source-aware explanation |

**Geographical and rule coverage**

- District lookup includes all 36 Maharashtra districts, using online Nominatim reverse geocoding and approximate offline bounding boxes.
- Rabi: the coverage table lists all 36 districts; 33 have encoded rules and Yavatmal, Mumbai City and Mumbai Suburban have explicit gaps.
- Kharif: unambiguous Section 1.12 cells from 23 district agriculture contingency-plan PDFs are encoded; remaining districts and unsupported irrigation regimes are evidence gaps.
- The Pune regression reference includes Rabi jowar, chickpea and wheat; it preserves blank cells and conflicting windows.
- Kharif rules include cotton, soybean, tur, jowar, bajra and Adsali sugarcane where documented.
- ICAR-CRIDA district contingency plans and applicable MPKV Rahuri variety guidance are represented by scoped source references. Variety-specific guidance is not automatically generalized to other varieties.

A missing rule is **not** evidence that a crop is unsuitable. Offline district matching is approximate and should be verified for fields close to administrative boundaries.

### 2. Satellite monitoring graph

Implemented in [`agents/graph.py`](agents/graph.py), using shared state in [`agents/state.py`](agents/state.py).

```mermaid
flowchart TD
    S([Start]) --> G[Geo Agent]
    G --> I[Input Agent]
    I -->|Retry| R[Widen search and refetch]
    R --> I
    I -->|Error| F([End with error])
    I -->|Accepted or insufficient evidence| C[Crop Agent]
    C --> V[Vision Agent]
    V --> A[Reasoning Agent]
    A --> T[Report Agent]
    T --> E([Validated report])
```

| Agent | Responsibility |
|---|---|
| [`geo_agent.py`](agents/geo_agent.py) | Retrieve imagery, compute indices, maintain scene and pixel provenance |
| [`input_agent.py`](agents/input_agent.py) | Validate parcel observation quality and decide retry/continuation |
| [`crop_agent.py`](agents/crop_agent.py) | Check agricultural eligibility and match temporal crop signatures |
| [`vision_agent.py`](agents/vision_agent.py) | Transparent heuristic interpretation of canopy and moisture patterns |
| [`reasoning_agent.py`](agents/reasoning_agent.py) | Combine observation and weather context without asserting unsupported causation |
| [`report_agent.py`](agents/report_agent.py) | Generate grounded reports using deterministic templates or optional Gemini |
| [`report_validator.py`](agents/report_validator.py) | Reject or sanitize unsupported wording and chemical directives |
| [`alert_agent.py`](agents/alert_agent.py) | Separately run scheduled checks and route qualifying notifications |

The vision component is a heuristic, not a validated deep-learning disease classifier. Gemini is an optional report-formatting and assistant component, not the source of agronomic rules.

## Remote sensing and scientific safeguards

### Satellite sources

| Provider | Role |
|---|---|
| AWS Earth Search / Element 84 | Keyless access to Sentinel-2 L2A public STAC items and cloud-optimized GeoTIFFs (COGs) |
| Sentinel Hub | Optional authenticated satellite imagery integration |
| Synthetic demonstration | Offline generated imagery, explicitly distinct from real satellite observations |

### Spectral indices

| Index | Formula | Interpretation |
|---|---|---|
| NDVI | `(B08 - B04) / (B08 + B04)` | Relative vegetation greenness |
| NDMI | `(B08 - B11) / (B08 + B11)` | Canopy moisture-related spectral response |
| NDRE | `(B08 - B05) / (B08 + B05)` | Red-edge vegetation response |

B04 is red, B08 near infrared, B11 short-wave infrared and B05 red-edge. The normalized differences are dimensionless; they are not direct measurements of soil nutrients, crop yield or laboratory-confirmed water content.

The system validates polygon geometry, calculates area on a metric grid, masks clouds/invalid pixels, aligns raster grids, tracks clear-pixel coverage and preserves dates and scene IDs. Masked pixels stay transparent in observation layers. Dated change maps compare aligned, eligible observations; anomaly layers identify deviations from the parcel median, not diagnoses.

### Crop identification

The default classifier compares seasonal NDVI curves with reference crop phenology. An optional scikit-learn Random Forest consumes four NDVI growth-stage features with optional NDMI and NDRE. Ambiguous, sparse and non-agricultural evidence can cause the system to withhold a crop label.

Synthetic models are excluded from live decisions. Synthetic benchmarks cannot establish real-world crop identification accuracy.

### Evidence policy

- Distinguish observed values, farmer-entered facts, estimates and illustrative data.
- Keep primary scene metrics separate from seasonal observations.
- Reject unsupported crop labels and chemical treatment instructions.
- Treat weather as contextual evidence, not proof of a specific cause.
- Never use synthetic observations as real seasonal evidence or alert triggers.
- Preserve coverage gaps, ambiguous results and conflicting sowing guidance.

## Field workspace, assistant and reports

A field identifier connects each parcel to its planting records and assessments. Open **My fields** to save or reopen a workspace. Copy the generated key from **Show private workspace key** and keep it private. Re-enter it after a page reload. Old `?ws=` links no longer open workspaces. Replace any such bookmarks and treat previously shared keys as exposed.

The sidebar reads only the open workspace's assessments. Runs made without a workspace stay in that Streamlit session. The app leaves any legacy `history.json` file untouched and no longer displays it. Close a workspace before changing users. Save or export any pending work first.

The Field Assistant implements three bounded tools:

| Tool | Purpose |
|---|---|
| `compare_planning_scenarios` | Preview irrigation changes without modifying saved records |
| `inspect_assessment` | Explain the exact dated scene, NDVI, usable coverage and provenance |
| `explain_crop_decision` | Explain gaps and conflicting rules and ask a relevant follow-up |

Quick questions run without a model. Configured Gemini can route free-text requests and phrase grounded answers under argument validation.

The report exporter builds a one-page field PDF with parcel outline and a QR code for an explicit read-only snapshot. Share the downloaded PDF as a WhatsApp document if desired. A reachable public URL is required for remotely accessible QR links.

### Alerts and market context

The alert job compares accepted, newer live acquisitions per planting. A first risk reading establishes a reference; NDVI alerts require a real seasonal baseline. Alerts are deduplicated, written to the private inbox and optionally sent by SMTP or Twilio. Notification failures do not remove inbox records.

Open-Meteo supplies recent weather and dated seven-day precipitation forecasts. Agmarknet/Data.gov.in supplies modal mandi prices in INR/quintal when configured; sample prices are clearly marked and are not forecasts or profit guarantees.

## Technology stack

| Layer | Technologies |
|---|---|
| Language | Python 3.11 recommended |
| Agent orchestration | LangGraph, LangChain Core |
| ML and numerical analysis | scikit-learn, NumPy, SciPy, OpenCV |
| Geospatial processing | Shapely, PyProj, tifffile, fsspec, Sentinel Hub SDK |
| Data integrations | Earth Search STAC, Sentinel-2 L2A, Nominatim, Open-Meteo, Agmarknet |
| Generative AI | Google Gemini (optional), deterministic fallbacks |
| Interface | Streamlit, Folium, Streamlit-Folium, HTML/CSS/JavaScript |
| Visualization/reporting | Matplotlib, Pillow, fpdf2, qrcode, Noto Sans Devanagari |
| Backend and storage | FastAPI, Uvicorn, local JSON records and SQLite alerts |
| Automation | Docker, Docker Compose, GitHub Actions, pytest |

See [`requirements.txt`](requirements.txt) for dependency constraints.

## Repository structure

```text
AgriSense/
├── agents/                      # LangGraph orchestration and agent modules
│   ├── graph.py                 # Monitoring graph
│   ├── planning_graph.py        # Planning graph
│   ├── state.py                 # Shared pipeline state
│   ├── geo_agent.py
│   ├── input_agent.py
│   ├── crop_agent.py
│   ├── vision_agent.py
│   ├── reasoning_agent.py
│   ├── report_agent.py
│   ├── report_validator.py
│   └── alert_agent.py
├── api/
│   └── main.py                  # FastAPI service
├── assets/fonts/                # Devanagari font and license
├── data/
│   └── evaluation_summary.json  # Checked-in benchmark results
├── pages/
│   └── team.py                  # Team page
├── scripts/
│   ├── evaluate_pipeline.py
│   ├── run_alerts.py
│   ├── train_crop_classifier.py
│   └── validate_live_sentinel.py
├── tests/                       # 39 test modules
├── ui/                          # Streamlit views, maps, session, localization
├── utils/                       # Rules, providers, field records, exports
├── website/                     # Embedded tour and team website assets
├── .github/workflows/           # CI tests and scheduled alert example
├── .env.example
├── .gitignore
├── .dockerignore
├── app.py                       # Main Streamlit entry point
├── CHANGELOG.md
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── README.md
```

### Core utility modules

| Files | Purpose |
|---|---|
| `geo.py`, `earth_search.py`, `field_layers.py`, `colormap.py` | Geometry, image retrieval, aligned map layers and palettes |
| `districts.py`, `crop_planner.py`, `maharashtra_rabi_rules.py`, `maharashtra_kharif_rules.py` | District detection, sowing rules and planning logic |
| `planning_explainer.py`, `advisories.py` | Source-aware explanations and advisory handling |
| `crops.py`, `ml_crop_classifier.py` | Crop phenology and optional learned classifier |
| `weather.py`, `market.py` | Forecast, historical weather and market integration |
| `field_store.py`, `planting.py`, `history.py`, `shared_records.py` | Field identity, planting persistence, assessment history and sharing |
| `field_assistant.py`, `alerts.py` | Grounded questions and private alert handling |
| `dashboard.py`, `pdfexport.py`, `i18n.py`, `translations.tsv` | Comparisons, exports and multilingual content |
| `config.py` | Provider settings and runtime configuration |

## Getting started

### Prerequisites

- Git
- Python 3.11 recommended
- Internet access for live imagery, basemaps, geocoding and weather (not required for offline planning or synthetic demos)

### Windows (PowerShell)

```powershell
git clone https://github.com/n-a-n-d-a-n/AgriSense.git
Set-Location AgriSense
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -c requirements.lock
.\.venv\Scripts\python.exe -m streamlit run app.py
```

### Linux / macOS

```bash
git clone https://github.com/n-a-n-d-a-n/AgriSense.git
cd AgriSense
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt -c requirements.lock
streamlit run app.py
```

Open **http://localhost:8501**. Choose **Workspace** to skip the embedded tour.

1. Select/draw a field polygon.
2. Choose planning or monitoring.
3. Enter the relevant date, crop and irrigation settings, or choose imagery provider and observation dates.
4. Inspect evidence quality, sources and limitations before acting.
5. Save planting details and export a report if desired.

### Environment configuration

No API key is required for offline planning, synthetic demos or Earth Search. Optional integrations may be configured by copying `.env.example` to `.env`.

```powershell
Copy-Item .env.example .env
```

| Variable(s) | Purpose |
|---|---|
| `IMAGERY_PROVIDER` | `earth_search`, `sentinel_hub` or `auto`; select Earth Search for keyless live imagery |
| `SENTINEL_HUB_CLIENT_ID`, `SENTINEL_HUB_CLIENT_SECRET` | Sentinel Hub OAuth credentials |
| `GEMINI_API_KEY` | Optional operator-managed reporting and assistant key. Set on the server before startup |
| `AGRISENSE_TEMPLATE_REPORT_ONLY` | Set `1` to force deterministic reporting |
| `ALLOW_LIVE_FALLBACK_TO_MOCK` | Set `false` to disable synthetic fallback |
| `RESTRICT_TO_MAHARASHTRA` | Geographic restriction configuration |
| `DATA_GOV_IN_API_KEY` | Live Agmarknet price quotes |
| `AGRISENSE_CROP_CLASSIFIER`, `AGRISENSE_CROP_MODEL` | Optional Random Forest selection and model path |
| `AGRISENSE_ACCOUNTS_FILE` | Optional account registry path for shared installations |
| `ALERT_ACCOUNT` | Owner whose workspaces the scheduled job checks in shared mode |
| `AGRISENSE_DATA_DIR` | Alternative directory for local field data |
| `AGRISENSE_PUBLIC_URL` | Reachable URL for read-only QR snapshots |
| `ALERT_WORKSPACE_KEY`, `ALERT_RISK_THRESHOLD`, `ALERT_NDVI_MARGIN` | Scheduled alert scope and thresholds |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_TO` | Optional email delivery |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, `TWILIO_TO_NUMBER` | Optional SMS/WhatsApp delivery |

Never commit `.env`, credentials, workspace keys, saved private field records or the virtual environment.

### Optional sign-in for shared installations

By default AgriSense runs locally without an account. Keep that mode on a trusted single-user machine. Configure **both** Streamlit and FastAPI before sharing an installation.

1. In a private terminal, run `python -m scripts.issue_token` once per account. Give the private access token only to its owner. Use generated random tokens, never human passwords.
2. Create an `accounts.json` file outside this repository. Replace the placeholder below with the **digest** printed by the command. Use a unique, permanent account ID with 1–48 lowercase letters, digits, underscores or hyphens. Restrict file permissions to operators and the app.
3. Set `AGRISENSE_ACCOUNTS_FILE` to its absolute path for both services and restart them. An unreadable or invalid configured file blocks access. Leaving the variable unset selects local mode.
4. Sign in with the account token, then open a workspace with its separate key. For API calls, send `Authorization: Bearer <account-token>` on every business endpoint. The two workspace reads also require `X-Workspace-Key`.

```json
{
  "demo_team": "<64 lowercase hexadecimal characters from scripts.issue_token>"
}
```

Each account has a separate data directory for fields, assessments, alerts and snapshots. QR links in shared mode require the originating account. Existing local data stays separate. Export planting JSON before switching modes, then import it under the intended account. This transfers planting records only. Keep a backup of the original data for past observations.

To rotate a token, replace its digest under the same account ID. Removing an entry revokes access on the next API request or Streamlit rerun. Never reassign a previous ID to another person. Use **Sign out** to clear session state. Account tokens are operator-managed and have no automatic expiry. Public hosting also needs HTTPS, request limits, backups and operational monitoring.

### Storage options

The default local file backend requires no database. For multiple writers, see [PostgreSQL setup, migration and rollback](docs/operations.md). Both backends preserve workspace boundaries. Back up existing records before switching.

## REST API

Start the API in a separate terminal using the same environment and data directory as Streamlit.

```bash
python -m uvicorn api.main:app --port 8000
```

Interactive Swagger documentation: **http://localhost:8000/docs**.

| Method | Route | Request / behavior |
|---|---|---|
| GET | `/ready` | Check the configured storage backend. Returns 200 when ready or 503 if unavailable. |
| POST | `/plan` | Polygon, sowing date, season, irrigation, optional crop-variety mapping; deterministic explanation |
| POST | `/monitor` | Polygon, start/end dates, imagery provider and optional seasonal series |
| GET | `/fields` | List planting records scoped to `X-Workspace-Key` |
| GET | `/alerts` | List alert inbox scoped to `X-Workspace-Key` |

For example, a planning request body is:

```json
{
  "polygon_geojson": {
    "type": "Polygon",
    "coordinates": [[[73.85, 18.52], [73.851, 18.52], [73.851, 18.521], [73.85, 18.521], [73.85, 18.52]]]
  },
  "sowing_date": "2026-11-15",
  "target_season": "rabi",
  "irrigation": "rainfed",
  "varieties": {}
}
```

Coordinates use GeoJSON order: longitude, latitude. This is an illustrative request shape, not a verified agricultural parcel or recommendation. Monitoring provider values are `earth_search`, `sentinel_hub` and `demo`; `demo` explicitly requests synthetic imagery. Invalid monitoring geometry or date order returns HTTP 422; pipeline errors return HTTP 503. Missing private workspace headers return HTTP 401 on protected routes.

## Deployment and automation

### Docker Compose

```bash
docker compose up --build -d
```

- Streamlit: `http://localhost:8501`
- FastAPI: `http://localhost:8000`
- Both host ports bind to loopback by default.
- The services share a persistent `field-data` volume.

For shared mode, set the host path in `AGRISENSE_ACCOUNTS_FILE` and use the override file. Both containers must be able to read the mounted registry. Recreate them after replacing the file. Keep the loopback bindings and configure an HTTPS reverse proxy with WebSocket support for Streamlit.

```bash
docker compose -f docker-compose.yml -f docker-compose.shared.yml up --build -d
```

Compose uses `.env` for interpolation. Pass any optional provider credentials explicitly to the appropriate services at runtime. The image excludes `.env`.

### Scheduled monitoring

```bash
python -m scripts.run_alerts
```

For the Docker deployment:

```bash
docker compose exec -T app python -m scripts.run_alerts
```

Run against the same data directory as the interactive application. For shared mode, set `ALERT_ACCOUNT` to one configured owner and run a separate job per account with the correct notification recipient. The example `.github/workflows/alerts.yml` requires an opted-in persistent self-hosted runner. External notifications require the corresponding channel configuration.

## Testing and evaluation

The [test suite](tests/) covers geometry, provider behavior, raster alignment, cloud masking, index math, seasonal evidence, false crop identification, rule scope, source provenance, the offline demo, field storage, assistant, API, alerts, multilingual UI, PDF exports and Streamlit integration.

```bash
python -m pytest tests/ -v
```

GitHub Actions (`.github/workflows/ci.yml`) runs pytest on pushes and pull requests using Python 3.11 and deterministic reporting.

### Evaluation commands

```bash
python -m scripts.evaluate_pipeline
python -m scripts.train_crop_classifier
python -m scripts.evaluate_pipeline --classifier-only
python -m scripts.validate_live_sentinel --provider earth_search --start-date 2023-10-01 --end-date 2023-10-30 --radius-km 0.5
```

The classifier training command creates a model from seeded synthetic four-stage curves by default. For a labelled dataset:

```bash
python -m scripts.train_crop_classifier --input parcels.csv
```

CSV/GeoJSON properties must include `crop`, `ndvi_1`, `ndvi_2`, `ndvi_3`, `ndvi_4` with optional `ndmi` and `ndre`. The features must already have been measured for labelled parcels. Set `AGRISENSE_CROP_CLASSIFIER=random_forest` to request the trained model and optionally specify `AGRISENSE_CROP_MODEL`.

The checked-in [`data/evaluation_summary.json`](data/evaluation_summary.json) is displayed on the Evaluation page. Interpret software regression results, synthetic classifier comparisons, live-provider verification and independent field accuracy separately. Run the synthetic checks separately from the dated live retrieval.

### Measured results and open questions

On 15 December 2026 the [Hingoli retrieval check](data/live_check.json) processed 7,860 usable pixels from a Sentinel-2 L2A scene acquired on 8 October 2023. This is an imagery check. Independent crop identification accuracy remains unmeasured. The [validation guide](docs/validation.md) documents the two new district sources, the query and the input format for parcel evaluation.

To refresh the screenshots, run the app on localhost port 8501 in a clean, empty demo environment without accounts or credentials. Install Playwright in a development environment with Google Chrome available and run `python scripts/capture_demo.py`.

## Team contributions

The project contains five complementary modules, documented in the embedded [team page](website/team.html).

| Member | Focus | Main responsibilities |
|---|---|---|
| Member 1 | Satellite and geospatial intelligence | Imagery providers, AOI validation, spectral indices, masking and monitoring orchestration |
| Member 2 | AI, ML and scientific validation | Crop phenology, Random Forest, vision heuristics, reasoning, report validation and evaluation |
| [Nandan Kabra](https://github.com/n-a-n-d-a-n) · Member 3 | Intelligent crop planning and explainable AI | Planning graph, district resolution, agronomic knowledge base, season/variety/irrigation scope, explanations and planner UI |
| Member 4 | Field assistant, backend and automation | Field storage, assistant, alerts, FastAPI, Docker and CI |
| Member 5 | Visualization, multilingual interface and integration | Streamlit, maps, dashboards, language support, PDF, market context and embedded website |

All members share responsibility for research, integration, testing and documentation. The GitHub account hosting this repository is [n-a-n-d-a-n](https://github.com/n-a-n-d-a-n); repository hosting does not imply sole authorship.

## Limitations and future work

- Satellite observations are constrained by acquisition availability, cloud cover and pixel resolution; small or mixed parcels can be difficult to assess.
- District rules have documented gaps and may need updating as official recommendations change.
- Offline district boundaries are approximate.
- Synthetic tests are useful for regression checks, not field-validated model accuracy.
- Vegetation indices cannot establish exact crop disease, nutrient deficiencies or damage causation on their own.
- Local file locking requires a filesystem that supports locks. PostgreSQL handles workspace transactions, while the alert inbox and QR snapshots still require persistent file storage.

Potential extensions include independent labelled field validation, higher-quality district boundary datasets, expanded sourced rule coverage, stronger authentication, scalable storage and production observability. These are proposed improvements, not claimed implemented features.

## Data sources and acknowledgements

- [Copernicus Sentinel-2](https://sentinels.copernicus.eu/) — satellite observations.
- [Earth Search](https://earth-search.aws.element84.com/v1) — public STAC catalog.
- [Sentinel Hub](https://www.sentinel-hub.com/) — optional authenticated imagery.
- [ICAR-CRIDA](https://www.icar-crida.res.in/) — agricultural contingency plan references.
- [MPKV Rahuri](https://mpkv.ac.in/) — applicable variety guidance.
- [OpenStreetMap](https://www.openstreetmap.org/) / [Nominatim](https://nominatim.org/) — district geocoding and map context.
- Esri World Imagery and reference layers — labelled satellite basemap.
- [Open-Meteo](https://open-meteo.com/) — weather information.
- [Data.gov.in](https://www.data.gov.in/) / Agmarknet — market quotations.
- Noto Sans Devanagari — SIL Open Font License; see [`assets/fonts/OFL.txt`](assets/fonts/OFL.txt).

See the scoped source references in the rule modules and generated plan for the evidence used in a specific recommendation. External data remain subject to their respective terms.

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)

## License and responsible use

No project-wide open-source license is declared in the supplied archive. Public visibility does not grant unrestricted rights to reuse, redistribute or modify the code. Agree on a license with all project contributors before adding one.

AgriSense is an academic decision-support prototype. Verify agricultural recommendations locally, inspect the field and consult a qualified agronomist where appropriate. Do not publish private field information or access credentials.

---

<div align="center">

**AgriSense · Engineering Design & Innovation · Maharashtra**

Built collaboratively for evidence-aware agricultural decision support.

</div>
