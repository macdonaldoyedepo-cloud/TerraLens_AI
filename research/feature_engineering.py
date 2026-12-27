"""Schema validation and anomaly/terrain feature helpers for TerraLens AI."""

from dataclasses import dataclass
from typing import Iterable, Mapping, Any
import math


REQUIRED_PANEL_KEYS: tuple[str, ...] = (
    "county",
    "year",
    "rainfall_mm",
    "ndvi_mean",
    "lst_c",
    "elevation_m",
)


@dataclass(frozen=True)
class FeatureValidationReport:
    row_count: int
    missing_keys: tuple[str, ...]
    null_counts: dict[str, int]
    is_valid: bool


def validate_panel_records(rows: Iterable[Mapping[str, Any]]) -> FeatureValidationReport:
    records = list(rows)
    if not records:
        return FeatureValidationReport(
            row_count=0,
            missing_keys=REQUIRED_PANEL_KEYS,
            null_counts={k: 0 for k in REQUIRED_PANEL_KEYS},
            is_valid=False,
        )

    present_keys = set().union(*(r.keys() for r in records if isinstance(r, Mapping)))
    missing_keys = tuple(k for k in REQUIRED_PANEL_KEYS if k not in present_keys)
    null_counts = {
        k: sum(1 for r in records if r.get(k) is None)
        for k in REQUIRED_PANEL_KEYS
    }
    is_valid = len(missing_keys) == 0
    return FeatureValidationReport(
        row_count=len(records),
        missing_keys=missing_keys,
        null_counts=null_counts,
        is_valid=is_valid,
    )


def compute_rainfall_anomaly_pct(value_mm: float | None, baseline_mm: float | None) -> float | None:
    if value_mm is None or baseline_mm is None:
        return None
    if math.isnan(value_mm) or math.isnan(baseline_mm) or baseline_mm <= 0:
        return None
    return round(((value_mm - baseline_mm) / baseline_mm) * 100.0, 2)


def compute_terrain_moisture_proxy(elevation_m: float | None, slope_deg: float | None) -> float | None:
    if elevation_m is None or slope_deg is None:
        return None
    if math.isnan(elevation_m) or math.isnan(slope_deg):
        return None
    slope_rad = math.radians(max(0.0, slope_deg))
    return round(math.log1p(max(0.0, elevation_m)) / (1.0 + math.tan(slope_rad)), 4)
