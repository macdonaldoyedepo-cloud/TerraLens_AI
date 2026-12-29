"""Extract 47-county x 2018-2025 environmental panel via Google Earth Engine."""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import ee

import gee_engine
from research.feature_engineering import REQUIRED_PANEL_KEYS, validate_panel_records

DEFAULT_START_YEAR = 2018
DEFAULT_END_YEAR = 2025
EXPECTED_COUNTIES = 47
COUNTY_PROP = "GAUL1_NAME"

CHIRPS_CANDIDATES: tuple[str, ...] = (
    "UCSB-CHC/CHIRPS/V3/DAILY_SAT",
    "UCSB-CHG/CHIRPS/DAILY",
)
CHIRPS_V3_COLLECTION = CHIRPS_CANDIDATES[0]
S2_COLLECTION = gee_engine.SENTINEL2_DATASET
L8_COLLECTION = gee_engine.LANDSAT8_DATASET
L9_COLLECTION = gee_engine.LANDSAT9_DATASET
SRTM_IMAGE = "USGS/SRTMGL1_003"


@dataclass(frozen=True)
class ExtractionAudit:
    output_csv: str
    meta_json: str
    years: list[int]
    expected_rows: int
    actual_rows: int
    unique_counties: int
    duplicate_county_years: int
    missing_counties: list[str]
    null_counts: dict[str, int]
    is_valid: bool


def _init_gee() -> None:
    for fn_name in ("initialize_earth_engine", "initialize_ee", "init_ee"):
        fn = getattr(gee_engine, fn_name, None)
        if callable(fn):
            fn()
            return
    ee.Initialize()


def _mask_s2(img: ee.Image) -> ee.Image:
    scl = img.select("SCL")
    mask = (
        scl.neq(3)        # cloud shadow
        .And(scl.neq(8))   # cloud medium prob
        .And(scl.neq(9))   # cloud high prob
        .And(scl.neq(10))  # thin cirrus
        .And(scl.neq(11))  # snow/ice
    )
    ndvi = img.normalizedDifference(["B8", "B4"]).rename("ndvi")
    return ndvi.updateMask(mask)


def _mask_landsat_lst_c(img: ee.Image) -> ee.Image:
    qa = img.select("QA_PIXEL")
    # Bits 3 (cloud shadow), 4 (snow), 5 (cloud)
    mask = (
        qa.bitwiseAnd(1 << 3).eq(0)
        .And(qa.bitwiseAnd(1 << 4).eq(0))
        .And(qa.bitwiseAnd(1 << 5).eq(0))
    )
    lst_c = (
        img.select("ST_B10")
        .multiply(0.00341802)
        .add(149.0)
        .subtract(273.15)
        .rename("lst_c")
    )
    return lst_c.updateMask(mask)


def _reduce_county_mean(
    image: ee.Image,
    counties_fc: ee.FeatureCollection,
    scale_m: int,
    tile_scale: int = 8,
) -> dict[str, float | None]:
    fc = image.reduceRegions(
        collection=counties_fc,
        reducer=ee.Reducer.mean(),
        scale=scale_m,
        tileScale=tile_scale,
    )
    features = fc.getInfo().get("features", [])
    out: dict[str, float | None] = {}
    for feat in features:
        props = feat.get("properties", {})
        county = props.get(COUNTY_PROP)
        if not county:
            continue
        val = props.get("mean")
        out[str(county)] = round(float(val), 4) if isinstance(val, (int, float)) else None
    return out


def _reduce_county_sum(
    image: ee.Image,
    counties_fc: ee.FeatureCollection,
    scale_m: int,
) -> dict[str, float | None]:
    fc = image.reduceRegions(
        collection=counties_fc,
        reducer=ee.Reducer.sum(),
        scale=scale_m,
        tileScale=4,
    )
    features = fc.getInfo().get("features", [])
    out: dict[str, float | None] = {}
    for feat in features:
        props = feat.get("properties", {})
        county = props.get(COUNTY_PROP)
        if not county:
            continue
        val = props.get("sum")
        out[str(county)] = round(float(val), 2) if isinstance(val, (int, float)) else None
    return out



def _resolve_chirps_collection() -> str:
    for asset_id in CHIRPS_CANDIDATES:
        try:
            size = ee.ImageCollection(asset_id).limit(1).size().getInfo()
            if isinstance(size, int) and size > 0:
                print(f"Using CHIRPS collection: {asset_id}")
                return asset_id
        except Exception as exc:
            print(f"CHIRPS candidate unavailable ({asset_id}): {exc}")
    raise RuntimeError(f"No CHIRPS collection accessible from: {CHIRPS_CANDIDATES}")


def extract_panel(
    start_year: int = DEFAULT_START_YEAR,
    end_year: int = DEFAULT_END_YEAR,
    output_csv: Path = Path("research/data/kenya_county_panel_2018_2025.csv"),
    meta_json: Path = Path("research/data/kenya_county_panel_2018_2025_meta.json"),
) -> ExtractionAudit:
    _init_gee()
    counties_fc = gee_engine.get_kenya_counties()
    chirps_asset = _resolve_chirps_collection()

    # Static SRTM terrain extracted once (not per year)
    dem = ee.Image(SRTM_IMAGE).select("elevation")
    slope = ee.Terrain.slope(dem).rename("slope_deg")
    elev_by_county = _reduce_county_mean(dem, counties_fc, scale_m=250)
    slope_by_county = _reduce_county_mean(slope, counties_fc, scale_m=250)

    county_names = sorted(set(elev_by_county.keys()) | set(slope_by_county.keys()))
    years = list(range(start_year, end_year + 1))
    rows: list[dict[str, Any]] = []

    for year in years:
        start_date = f"{year}-01-01"
        end_date = f"{year + 1}-01-01"

        chirps_annual = (
            ee.ImageCollection(chirps_asset)
            .filterDate(start_date, end_date)
            .sum()
        )
        rain_by_county = _reduce_county_mean(chirps_annual, counties_fc, scale_m=5000, tile_scale=4)

        s2_annual = (
            ee.ImageCollection(S2_COLLECTION)
            .filterDate(start_date, end_date)
            .filterBounds(counties_fc)
            .filter(ee.Filter.lte("CLOUDY_PIXEL_PERCENTAGE", 60))
            .map(_mask_s2)
            .median()
        )
        ndvi_by_county = _reduce_county_mean(s2_annual, counties_fc, scale_m=500, tile_scale=12)

        l8 = ee.ImageCollection(L8_COLLECTION).filterDate(start_date, end_date).filterBounds(counties_fc)
        l9 = ee.ImageCollection(L9_COLLECTION).filterDate(start_date, end_date).filterBounds(counties_fc)
        lst_annual = l8.merge(l9).map(_mask_landsat_lst_c).median()
        lst_by_county = _reduce_county_mean(lst_annual, counties_fc, scale_m=500, tile_scale=12)

        for county in county_names:
            rain = rain_by_county.get(county)
            ndvi = ndvi_by_county.get(county)
            lst = lst_by_county.get(county)
            elev = elev_by_county.get(county)
            slope_val = slope_by_county.get(county)

            missing_fields = [
                name
                for name, val in (
                    ("rainfall_mm", rain),
                    ("ndvi_mean", ndvi),
                    ("lst_c", lst),
                    ("elevation_m", elev),
                    ("slope_deg", slope_val),
                )
                if val is None
            ]

            rows.append(
                {
                    "county": county,
                    "year": year,
                    "rainfall_mm": rain,
                    "ndvi_mean": ndvi,
                    "lst_c": lst,
                    "elevation_m": elev,
                    "slope_deg": slope_val,
                    "missing_fields": "|".join(missing_fields),
                    "source_chirps": chirps_asset,
                    "source_s2": S2_COLLECTION,
                    "source_landsat": f"{L8_COLLECTION}+{L9_COLLECTION}",
                    "source_srtm": SRTM_IMAGE,
                    "boundary_asset": gee_engine.ADMIN_AREAS_DATASET,
                }
            )

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        *REQUIRED_PANEL_KEYS,
        "slope_deg",
        "missing_fields",
        "source_chirps",
        "source_s2",
        "source_landsat",
        "source_srtm",
        "boundary_asset",
    ]
    with output_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    seen_keys: set[tuple[str, int]] = set()
    duplicates = 0
    for r in rows:
        key = (str(r["county"]), int(r["year"]))
        if key in seen_keys:
            duplicates += 1
        seen_keys.add(key)

    report = validate_panel_records(rows)
    null_counts = dict(report.null_counts)
    null_counts["slope_deg"] = sum(1 for r in rows if r.get("slope_deg") is None)

    expected_rows = len(county_names) * len(years)
    missing_counties = [c for c in county_names if sum(1 for r in rows if r["county"] == c) != len(years)]
    is_valid = (
        report.is_valid
        and null_counts["slope_deg"] == 0
        and len(county_names) == EXPECTED_COUNTIES
        and len(rows) == expected_rows
        and duplicates == 0
        and len(missing_counties) == 0
    )

    audit = ExtractionAudit(
        output_csv=str(output_csv),
        meta_json=str(meta_json),
        years=years,
        expected_rows=expected_rows,
        actual_rows=len(rows),
        unique_counties=len(county_names),
        duplicate_county_years=duplicates,
        missing_counties=missing_counties,
        null_counts=null_counts,
        is_valid=is_valid,
    )

    meta_payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "spatial_scope": "Kenya (47 counties)",
        "boundary_property": COUNTY_PROP,
        "temporal_window": f"{start_year}-{end_year}",
        "notes": {
            "srtm": "Static terrain extracted once and joined across all years.",
            "temporal_aggregation": "Annual CHIRPS county-mean total (mm); annual S2 NDVI median; annual Landsat 8/9 LST median (deg C).",
        },
        "audit": audit.__dict__,
    }
    meta_json.write_text(json.dumps(meta_payload, indent=2), encoding="utf-8")
    return audit


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract TerraLens AI 47-county panel via GEE.")
    parser.add_argument("--start-year", type=int, default=DEFAULT_START_YEAR)
    parser.add_argument("--end-year", type=int, default=DEFAULT_END_YEAR)
    parser.add_argument("--out", type=Path, default=Path("research/data/kenya_county_panel_2018_2025.csv"))
    parser.add_argument("--meta", type=Path, default=Path("research/data/kenya_county_panel_2018_2025_meta.json"))
    args = parser.parse_args()

    audit = extract_panel(
        start_year=args.start_year,
        end_year=args.end_year,
        output_csv=args.out,
        meta_json=args.meta,
    )
    print(json.dumps(audit.__dict__, indent=2))
    if not audit.is_valid:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
