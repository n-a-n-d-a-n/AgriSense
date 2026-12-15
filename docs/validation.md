# Evaluating AgriSense

## What has been measured

| Evidence | Result | Interpretation |
|---|---|---|
| [Hingoli archive check](../data/live_check.json) | 7,860 usable pixels, mean NDVI 0.536 | The pipeline retrieved and processed one historical Sentinel-2 L2A observation. |
| [Synthetic comparison](../data/evaluation_summary.json) | 75 simulated holdout examples | Compares two classification methods on generated curves. |
| Independently identified fields | Pending | No measured field accuracy is available. |

The [retrieval log](https://github.com/n-a-n-d-a-n/AgriSense/actions/runs/49511089368/job/152425709003) records the Earth Search query on 15 December 2026. The satellite observed the area on 8 October 2023. Scene selection can change as catalogs are updated. Reproduce the search from the repository root with the dependencies installed.

```bash
python -m scripts.validate_live_sentinel --provider earth_search --start-date 2023-10-01 --end-date 2023-10-30 --radius-km 0.5
```

The synthetic regression command preserves this dated record. A new benchmark requires saving the new acquisition date, scene ID, query, run link and pixel counts together. Vegetation indices alone cannot confirm crop identity.

## District calendar review

These additions transcribe dated entries in section 1.12 of the published district plans. They describe recurring calendar windows. Confirm local advisories and actual rainfall separately.

| District and source | Encoded observations |
|---|---|
| [Sangli, PDF page 6](https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra%28Pdf%29/MPKVV%2C%20Rahuri/MH9-SANGLI%2031.03.2011.pdf#page=6) | Five combinations for sorghum, soybean and pearl millet, with separate water regimes where documented |
| [Amravati, PDF page 7](https://www.icar-crida.res.in/CP-2012/statewiseplans/Maharastra%28Pdf%29/PDKV%2C%20Akola/Amravati.pdf#page=7) | Four rainfed combinations for cotton, soybean, pigeon pea and sorghum |

The [boundary tests](../tests/test_evidence.py) check each opening and closing date and the day on either side. They use a fixed district to isolate the calendar logic. Pre-monsoon conditions and ambiguous week-based ranges were excluded.

## Parcel holdout protocol

Use independent, consented crop labels for Maharashtra from field surveys or documented planting records. Keep names, addresses, coordinates, API keys and direct identifiers outside the evaluation files. Use stable pseudonymous parcel IDs across both splits.

1. Prepare separate training and holdout files. Reserve locations or seasons before tuning. Use one row per parcel and keep neighboring or related fields together in one split.
2. Use four comparable, cloud-screened observation stages per field in chronological order. Document the crop, dates, stage selection and source of the field label. Never derive a reference label from the classifier being measured.
3. Store the files outside the repository or under the ignored `private-fields/` directory. Include the following CSV header in both files. GeoJSON feature properties with the same names also work.

```csv
parcel_id,crop,label_source,date_1,ndvi_1,date_2,ndvi_2,date_3,ndvi_3,date_4,ndvi_4,ndmi,ndre
```

Use ISO dates (`YYYY-MM-DD`). NDVI values must be between −1 and 1. NDMI and NDRE are optional. Crop codes are `cotton`, `jowar`, `soybean`, `sugarcane` and `tur`. Include at least two training classes and every test class in training.

```bash
python -m scripts.evaluate_fields --train private-fields/train.csv --holdout private-fields/holdout.csv
```

The command trains a fresh forest and compares it with fixed reference curves on the same held-out parcels. It rejects repeated identifiers, missing provenance and invalid dates. It prints only counts, support, accuracy, macro F1 over observed classes and confusion matrices (actual rows, predicted columns). It cannot verify the truth of a supplied label or detect the same field given different IDs. Review those manually. Report results with class counts, geography, time period and limitations. This experiment measures classifiers on prepared features. It excludes full pipeline retrieval, quality gating and abstention.
