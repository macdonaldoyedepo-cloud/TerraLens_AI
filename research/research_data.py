"""Dataset registry and manifest helpers for TerraLens AI (2018-2025, 47 counties)."""

from dataclasses import dataclass
from pathlib import Path
import json


@dataclass(frozen=True)
class DatasetSpec:
    dataset_id: str
    title: str
    source: str
    temporal_window: str
    spatial_scope: str
    status: str
    license_status: str
    notes: str


DEFAULT_REGISTRY: tuple[DatasetSpec, ...] = (
    DatasetSpec(
        dataset_id="s2_veg",
        title="Sentinel-2 Vegetation Indicators (NDVI)",
        source="COPERNICUS/S2_SR_HARMONIZED (Google Earth Engine)",
        temporal_window="2018-2025",
        spatial_scope="Kenya (47 counties, GAUL1_NAME)",
        status="panel_available",
        license_status="open_satellite_gee",
        notes="Annual SCL-masked median in 376-row panel; verify pixel counts.",
    ),
    DatasetSpec(
        dataset_id="chirps_v3",
        title="CHIRPS v3 Rainfall & Anomalies",
        source="UCSB-CHC/CHIRPS/V3/DAILY_SAT (GEE / TerraLens v2.5)",
        temporal_window="2018-2025",
        spatial_scope="Kenya (47 counties, GAUL1_NAME)",
        status="panel_available",
        license_status="open_satellite_gee",
        notes="Annual sum reduced to county mean; align anomaly baseline window.",
    ),
    DatasetSpec(
        dataset_id="landsat_lst",
        title="Landsat Land Surface Temperature",
        source="LANDSAT/LC08/C02/T1_L2 + LANDSAT/LC09/C02/T1_L2 (GEE)",
        temporal_window="2018-2025",
        spatial_scope="Kenya (47 counties, GAUL1_NAME)",
        status="panel_available",
        license_status="open_satellite_gee",
        notes="QA_PIXEL-masked annual median in deg C; verify thermal coverage.",
    ),
    DatasetSpec(
        dataset_id="srtm_terrain",
        title="SRTM Elevation & Terrain Derivatives",
        source="USGS/SRTMGL1_003 (Google Earth Engine)",
        temporal_window="static",
        spatial_scope="Kenya (47 counties, GAUL1_NAME)",
        status="panel_available",
        license_status="open_satellite_gee",
        notes="Static elevation_m and slope_deg joined across all years.",
    ),
    DatasetSpec(
        dataset_id="admin_ke",
        title="Kenya Administrative Boundaries",
        source="FAO/GAUL/2025/level1 (filtered by GAUL0_NAME=Kenya)",
        temporal_window="current",
        spatial_scope="47 counties (GAUL1_NAME)",
        status="baseline_available",
        license_status="verify_gaul_terms",
        notes="Verified against gee_engine.get_kenya_counties(); fix extractor label.",
    ),
    DatasetSpec(
        dataset_id="ref_drought_ndma",
        title="NDMA Drought Early Warning Reference",
        source="Kenya NDMA KnowledgeWeb (pending download & audit)",
        temporal_window="2018-2025 (verify archive)",
        spatial_scope="ASAL counties subset (not all 47)",
        status="pending_verification",
        license_status="pending_audit",
        notes="Do not train ML models until coverage and redistribution license are verified.",
    ),
    DatasetSpec(
        dataset_id="ref_flood_events",
        title="Historical Flood Event & Extent Reference",
        source="UNOSAT / HDX / ReliefWeb / EM-DAT candidates (pending)",
        temporal_window="2018-2025 (event-based)",
        spatial_scope="Affected counties / footprints (sparse)",
        status="pending_verification",
        license_status="pending_audit",
        notes="Treat unmapped county-years as unknown/unlabeled, not automatic zero.",
    ),
)


def write_manifest(output_path: str | Path = "research/dataset_manifest.json") -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "project": "TerraLens AI",
        "coverage": "All 47 Kenya counties",
        "period": "2018-2025",
        "datasets": [spec.__dict__ for spec in DEFAULT_REGISTRY],
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path
