# TerraLens AI Research Foundation (Spatial AI Challenge 2027)

Branch: `feat/spatial-ai-research-scaffold` (production baseline `main` / `v2.5-final` at `88f3846` is untouched).

## Environment & Lightweight Execution
- Python virtual environment (`.venv`) on Windows 11 / 8 GB RAM friendly.
- Generated panel exports (`research/data/*.csv` and `research/data/*_meta.json`) are Git-ignored.

## Reproducible Workflow
1. **Extract panel (GEE):** `python -m research.extract_county_panel` (47 counties, 2018?2025, 376 expected rows).
2. **Validate & inspect notebook:** Execute the panel cell in `notebooks/terralens_spatial_ai_2027.ipynb` (`validate_panel_records`, provisional 2018?2025 rainfall anomaly baseline, 5 expanding-window folds `val_2021`?`val_2025`).
3. **Check registry & sidecar:** `python -c "from research.research_centre import load_manifest_summary, load_panel_audit_summary; print(load_manifest_summary()); print(load_panel_audit_summary())"`

## Data Sources & Aggregation
- **CHIRPS v3** (`UCSB-CHC/CHIRPS/V3/DAILY_SAT`): Annual sum reduced to county mean at `5000 m`.
- **Sentinel-2 NDVI**: Masked (`CLOUDY_PIXEL_PERCENTAGE <= 60`, SCL 3/8/9), annual composite reduced at `500 m`.
- **Landsat 8/9 LST**: Merged `QA_PIXEL`-masked median reduced at `500 m` (note L8/L9 sensor transition).
- **SRTM** (`USGS/SRTMGL1_003`): Static terrain (`elevation_m`, `slope_deg`) extracted once and joined across all years (`250 m` reduction).
- **Reference Drought/Flood (`ref_drought_flood`)**: `pending_verification` ? no validated ground-truth labels or redistribution license verified.

## Scientific Limitations & Audit Caveats
- **2025 window:** Uses full calendar year `2025-01-01` to `2026-01-01`; late-period revision/provisional status is not logged in the sidecar.
- **Audit granularity:** Sidecar records row/county/null/duplicate counts, not per-county valid-pixel counts or coastal/island boundary-clipping metrics.
- **Anomaly baseline:** 2018?2025 county-mean rainfall baseline is provisional pending longer climatology.
- **Validation boundary:** 5 rolling temporal folds do not establish unseen-county generalization; keep spatial validation separate.
- **ML status:** Hazard-specific drought/flood ML models are future work contingent on verified, licensed reference labels.
