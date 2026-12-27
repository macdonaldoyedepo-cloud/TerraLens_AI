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
    notes: str


DEFAULT_REGISTRY: tuple[DatasetSpec, ...] = (
    DatasetSpec(
        dataset_id="s2_veg",
        title="Sentinel-2 Vegetation Indicators",
        source="Google Earth Engine",
        temporal_window="2018-2025",
        spatial_scope="Kenya (47 counties)",
        status="planned",
        notes="Subject to cloud-masking and availability.",
    ),
    DatasetSpec(
        dataset_id="chirps_v3",
        title="CHIRPS v3 Rainfall & Anomalies",
        source="GEE / TerraLens v2.5",
        temporal_window="2018-2025",
        spatial_scope="Kenya (47 counties)",
        status="baseline_available",
        notes="Align with rainfall_window_fingerprint cache guard.",
    ),
    DatasetSpec(
        dataset_id="landsat_lst",
        title="Landsat Land Surface Temperature",
        source="Google Earth Engine",
        temporal_window="2018-2025",
        spatial_scope="Kenya (47 counties)",
        status="planned",
        notes="Thermal composite harmonization required.",
    ),
    DatasetSpec(
        dataset_id="srtm_terrain",
        title="SRTM Elevation & Terrain Derivatives",
        source="Google Earth Engine",
        temporal_window="static",
        spatial_scope="Kenya (47 counties)",
        status="planned",
        notes="Slope and elevation summaries per unit.",
    ),
    DatasetSpec(
        dataset_id="admin_ke",
        title="Kenya Administrative Boundaries",
        source="TerraLens boundary loader",
        temporal_window="current",
        spatial_scope="47 counties / sub-counties",
        status="baseline_available",
        notes="Verify schema consistency before joins.",
    ),
    DatasetSpec(
        dataset_id="ref_drought_flood",
        title="Historical Drought & Flood Reference Data",
        source="Unattached external reference (pending license & provenance audit)",
        temporal_window="2018-2025",
        spatial_scope="Kenya (47 counties)",
        status="pending_verification",
        notes="Provisional placeholder only; no validated ground-truth labels or redistribution license verified for Spatial AI Challenge 2027.",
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
