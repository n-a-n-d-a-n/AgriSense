# Changelog

## 0.9.0 preview · 15 December 2026

- Added transactional workspace storage, an import preview, storage readiness checks and PostgreSQL CI.
- Added nine Kharif rules across Amravati and Sangli, with boundary tests and page references.
- Recorded a successful Hingoli archive retrieval and added disjoint parcel evaluation.
- Added screenshots, deployment and validation guides, and a dependency lock.

## Earlier improvements

- Added an offline planning walkthrough and isolated synthetic imagery from live provider settings.
- Stopped restoring workspace keys from links. Use **My fields** to enter a key directly.
- Scoped sidebar history to the workspace or session and moved Gemini configuration to the operator.
- Added optional account sign-in for shared Streamlit and FastAPI installations.
- Included the Team page and its illustration in container builds.

## Earlier milestones

- **Phase 0 — Cleanup:** Split the Streamlit entry point into UI modules,
  documented both graphs and actual district coverage, and replaced the unused
  PyTorch dependency with dependencies used by Earth Search and the test suite.
- **Phase 1 — Monitoring alerts:** Scheduled live field checks, transactional
  crossing detection, private inbox and optional workspace-bound notifications.
- **Phase 2 — Languages:** English, Marathi and Hindi control labels, deterministic
  plan summaries and alert templates; optional browser read-aloud for answers and alerts.
- **Phase 3 — Kharif planning:** District-scoped Section 1.12 windows for six
  crops, explicit gaps, seasonal graph routing and separate coverage tables.
- **Phase 4 — Optional ML:** RandomForest training from labeled feature tables or
  demo curves, JSON model artifacts and synthetic holdout comparison with the heuristic.
- **Phase 5 — Monitoring:** Mask-aware NDVI change and within-parcel anomaly
  layers, date-pair slider, and optional seven-day Open-Meteo rainfall context.
- **Phase 6 — Farmer exports and market context:** Optional Agmarknet quotes with
  labeled sample fallback; one-page multilingual PDF with parcel sketch and private-key-free share QR.
- **Phase 7 — Backend and deployment:** Graph-backed FastAPI endpoints, scoped
  workspace reads, evaluation tables/charts, Compose deployment and push/PR CI.
- **Phase 8 — Landing page:** Expanded the 3D scroll story with feature cards,
  both graph paths, benchmark results, district atlas/table and in-page demo actions.

## Verification

The full local suite passed after each phase: 226 tests at baseline; 237, 240,
242, 244, 246, 248, 252, 254 and 255 after phases 0–8 respectively. Final
integration checks added a localized assistant regression and verified that a
Kharif planting keeps its crop key through handoff: **256 passed, none skipped**.

- All 36 Maharashtra districts appear in the atlas. Verified windows are
  encoded for 21 Kharif districts and 33 Rabi districts. Untranscribed source
  cells remain gaps; the atlas uses approximate centers.
- On 75 held-out synthetic samples, curve matching scored 86.7% and the
  RandomForest 76.0%. Independent field accuracy was not evaluated.
- Marathi and Hindi cover structured summaries, assistant results, alerts and
  the one-page report. The landing tour and some source and technical text remain English.
- No production notifications were sent. Live price retrieval, end-to-end
  dated imagery comparison, Docker deployment and hosted CI were not verified
  in this release. The local Streamlit health endpoint was checked.
