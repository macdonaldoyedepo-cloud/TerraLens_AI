"""
flood_engine.py
Standalone flood susceptibility and water-signal assessment helpers for TerraLens AI.

Combines:
- CHIRPS v3 accumulated rainfall over the selected window (UCSB-CHC/CHIRPS/V3/DAILY_SAT)
- SRTM terrain elevation & slope susceptibility (USGS/SRTMGL1_003)
- Sentinel-1 SAR (COPERNICUS/S1_GRD, IW, VV) low-backscatter water signal outside
  permanent water bodies (JRC/GSW1_4/GlobalSurfaceWater occurrence < 50%)

All thresholds and weights are experimental working parameters. Missing observations
are explicitly reported as "Insufficient Data" rather than zero-padded.
"""

from datetime import date, datetime, timezone
from pathlib import Path

import hashlib
import json
import time

_FLOOD_CACHE_DIR = Path(".cache")
_FLOOD_DISK_CACHE_FILE = _FLOOD_CACHE_DIR / "flood_window_cache.json"
_FLOOD_MEM_CACHE = {}
_FLOOD_MEM_TTL_SECONDS = 3600
_FLOOD_CACHE_VERSION = "v1_chirps_srtm_s1_jrc"


def _load_flood_disk_cache():
    if not _FLOOD_DISK_CACHE_FILE.exists():
        return {}
    try:
        data = json.loads(_FLOOD_DISK_CACHE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_flood_disk_cache(cache_dict):
    try:
        _FLOOD_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        _FLOOD_DISK_CACHE_FILE.write_text(json.dumps(cache_dict), encoding="utf-8")
    except Exception:
        pass


def _make_flood_cache_key(scope_label, start_iso, end_iso, heavy_rain_threshold_mm, sar_water_db_threshold):
    raw = (
        f"{_FLOOD_CACHE_VERSION}|{scope_label}|{start_iso}|{end_iso}|"
        f"{heavy_rain_threshold_mm}|{sar_water_db_threshold}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _get_cached_flood(key):
    now = time.time()
    mem_entry = _FLOOD_MEM_CACHE.get(key)
    if mem_entry and (now - mem_entry["ts"]) < _FLOOD_MEM_TTL_SECONDS:
        return mem_entry["payload"]

    disk_cache = _load_flood_disk_cache()
    disk_entry = disk_cache.get(key)
    if isinstance(disk_entry, dict) and "payload" in disk_entry:
        _FLOOD_MEM_CACHE[key] = {"ts": now, "payload": disk_entry["payload"]}
        return disk_entry["payload"]
    return None


def _store_cached_flood(key, payload):
    now = time.time()
    _FLOOD_MEM_CACHE[key] = {"ts": now, "payload": payload}
    disk_cache = _load_flood_disk_cache()
    disk_cache[key] = {"ts": now, "payload": payload}
    if len(disk_cache) > 250:
        oldest_keys = sorted(
            disk_cache.keys(),
            key=lambda k: disk_cache[k].get("ts", 0) if isinstance(disk_cache[k], dict) else 0,
        )[: len(disk_cache) - 250]
        for k in oldest_keys:
            disk_cache.pop(k, None)
    _save_flood_disk_cache(disk_cache)
import ee

from gee_engine import (
    get_latest_chirps_date,
    get_kenya_counties,
    get_kenya_county_names,
    get_study_area_geometry,
)

RAINFALL_DATASET = "UCSB-CHC/CHIRPS/V3/DAILY_SAT"

DEM_DATASET = "USGS/SRTMGL1_003"
SENTINEL1_DATASET = "COPERNICUS/S1_GRD"
GSW_DATASET = "JRC/GSW1_4/GlobalSurfaceWater"

EXPERIMENTAL_FLOOD_WEIGHTS = {
    "rainfall": 0.45,
    "terrain": 0.25,
    "sar_water": 0.30,
}

FLOOD_SEVERITY_THRESHOLDS = [
    (75.0, "Extreme"),
    (55.0, "High"),
    (30.0, "Moderate"),
    (0.0, "Low"),
]


def _assess_flood_confidence(sub_scores, s1_scenes, chirps_obs):
    if len(sub_scores) == 3 and (s1_scenes or 0) >= 3 and (chirps_obs or 0) >= 5:
        return "High"
    if len(sub_scores) >= 2:
        return "Medium"
    return "Low"


def _clamp(value, low=0.0, high=100.0):
    return max(low, min(high, float(value)))


def _classify_flood_severity(score):
    for threshold, label in FLOOD_SEVERITY_THRESHOLDS:
        if score >= threshold:
            return label
    return "Low"


def _safe_stat(image, band_name, geometry, scale, reducer="mean"):
    if reducer == "min":
        red = ee.Reducer.min()
    elif reducer == "max":
        red = ee.Reducer.max()
    else:
        red = ee.Reducer.mean()

    stats = (
        image.select(band_name)
        .reduceRegion(
            reducer=red,
            geometry=geometry,
            scale=scale,
            bestEffort=True,
            maxPixels=1e8,
        )
        .getInfo()
    )
    if not isinstance(stats, dict):
        return None
    val = stats.get(band_name)
    if val is None:
        return None
    try:
        num = float(val)
        return num if num == num and abs(num) != float("inf") else None
    except (TypeError, ValueError):
        return None




def _clamp_end_to_latest_chirps(start_day, end_day):
    """Clamp end_day to the latest available CHIRPS v3 date if needed."""
    from datetime import date as _date, timedelta
    from gee_engine import get_latest_chirps_date

    def _to_date(val):
        if isinstance(val, _date):
            return val
        return _date.fromisoformat(str(val)[:10])

    s_day = _to_date(start_day)
    e_day = _to_date(end_day)
    clamped_to = None
    try:
        latest_str = get_latest_chirps_date()
        latest_day = _date.fromisoformat(str(latest_str)[:10])
        if e_day > latest_day:
            candidate = max(latest_day, s_day + timedelta(days=1))
            if candidate < e_day:
                e_day = candidate
                clamped_to = e_day.isoformat()
    except Exception:
        pass
    return e_day, clamped_to

def assess_area_flood(
    county=None,
    sub_county=None,
    start_date="2026-03-01",
    end_date="2026-06-01",
    heavy_rain_threshold_mm=250.0,
    sar_water_db_threshold=-16.5,
):
    """
    Assess flood hazard signals for Kenya, a county, or a sub-county.
    Returns explicit "Insufficient Data" when key inputs cannot be evaluated.
    """
    start_day = date.fromisoformat(str(start_date)[:10])
    end_day = date.fromisoformat(str(end_date)[:10])
    if start_day >= end_day:
        raise ValueError("end_date must be later than start_date.")
    end_day, chirps_clamped_to = _clamp_end_to_latest_chirps(start_day, end_day)

    start_iso = start_day.isoformat()
    end_iso = end_day.isoformat()
    geometry = get_study_area_geometry(county=county, sub_county=sub_county)

    scope_label = (
        "All Kenya"
        if not county or county == "All Kenya"
        else (f"{sub_county}, {county}" if sub_county else county)
    )
    cache_key = _make_flood_cache_key(
        scope_label, start_iso, end_iso, heavy_rain_threshold_mm, sar_water_db_threshold
    )
    cached_result = _get_cached_flood(cache_key)
    if isinstance(cached_result, dict):
        cached_copy = dict(cached_result)
        cached_copy["cache_hit"] = True
        return cached_copy

    # 1. CHIRPS v3 accumulated rainfall
    rain_raw = (
        ee.ImageCollection(RAINFALL_DATASET)
        .filterDate(start_iso, end_iso)
        .filterBounds(geometry)
    )
    chirps_obs = int(rain_raw.size().getInfo() or 0)
    rain_mm = None
    if chirps_obs > 0:
        bnames = rain_raw.first().bandNames().getInfo() or []
        rain_band = "precipitation" if "precipitation" in bnames else bnames[0]
        rain_total_img = rain_raw.select(rain_band).sum().rename("rainfall_total_mm")
        rain_mm = _safe_stat(rain_total_img, "rainfall_total_mm", geometry, scale=5566, reducer="mean")

    # 2. SRTM elevation & slope terrain susceptibility (low elevation + gentle slope = pooling prone)
    dem_img = ee.Image(DEM_DATASET).select("elevation")
    slope_img = ee.Terrain.slope(dem_img).rename("slope_deg")
    mean_elev_m = _safe_stat(dem_img, "elevation", geometry, scale=90, reducer="mean")
    mean_slope_deg = _safe_stat(slope_img, "slope_deg", geometry, scale=90, reducer="mean")

    terrain_score = None
    if mean_elev_m is not None and mean_slope_deg is not None:
        elev_factor = _clamp(((1500.0 - mean_elev_m) / 1500.0) * 100.0)
        slope_factor = _clamp(((8.0 - mean_slope_deg) / 8.0) * 100.0)
        terrain_score = _clamp(0.5 * elev_factor + 0.5 * slope_factor)

    # 3. Sentinel-1 SAR (VV) low-backscatter surface-water fraction outside permanent water
    s1_col = (
        ee.ImageCollection(SENTINEL1_DATASET)
        .filterBounds(geometry)
        .filterDate(start_iso, end_iso)
        .filter(ee.Filter.eq("instrumentMode", "IW"))
        .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VV"))
        .select("VV")
    )
    s1_scenes = int(s1_col.size().getInfo() or 0)
    sar_water_pct = None
    sar_score = None

    if s1_scenes > 0:
        gsw_perm = ee.Image(GSW_DATASET).select("occurrence").unmask(0).gte(50)
        flat_terrain_mask = slope_img.lt(5.0)
        vv_mean = s1_col.mean()
        flood_candidate_mask = (
            vv_mean.lt(sar_water_db_threshold)
            .And(gsw_perm.Not())
            .And(flat_terrain_mask)
        )
        water_frac = _safe_stat(
            flood_candidate_mask.multiply(100.0).rename("flood_water_pct"),
            "flood_water_pct",
            geometry,
            scale=30,
            reducer="mean",
        )
        if water_frac is not None:
            sar_water_pct = round(_clamp(water_frac), 2)
            raw_sar_score = _clamp((sar_water_pct / 15.0) * 100.0)
            if rain_mm is not None and rain_mm < 50.0:
                sar_score = round(raw_sar_score * 0.25, 2)
            else:
                sar_score = raw_sar_score

    sub_scores = {}
    if rain_mm is not None:
        sub_scores["rainfall"] = _clamp((rain_mm / max(1.0, float(heavy_rain_threshold_mm))) * 100.0)
    if terrain_score is not None:
        sub_scores["terrain"] = terrain_score
    if sar_score is not None:
        sub_scores["sar_water"] = sar_score

    sufficient = ("rainfall" in sub_scores) and (len(sub_scores) >= 2)

    if not sufficient:
        _insuff_payload = {
            "study_area": scope_label,
            "county": county,
            "sub_county": sub_county,
            "start_date": start_iso,
            "end_date": end_iso,
            "status": "Insufficient Data",
            "flood_score": None,
            "severity": "Insufficient Data",
            "primary_driver": "Insufficient valid satellite/terrain observations",
            "indicators": {
                "rainfall_mm": round(rain_mm, 2) if rain_mm is not None else None,
                "chirps_observations": chirps_obs,
                "expected_chirps_days": max(1, (end_day - start_day).days),
                "chirps_coverage_pct": round(min(100.0, (chirps_obs / max(1, (end_day - start_day).days)) * 100.0), 1),
                "mean_elevation_m": round(mean_elev_m, 1) if mean_elev_m is not None else None,
                "mean_slope_deg": round(mean_slope_deg, 2) if mean_slope_deg is not None else None,
                "low_slope_pooling_prone": bool(mean_slope_deg is not None and mean_slope_deg < 5.0),
                "sar_water_pct": sar_water_pct,
                "s1_scenes": s1_scenes,
            },
            "sub_scores": {k: round(v, 2) for k, v in sub_scores.items()},
            "alerts": [
                "Insufficient valid observations to compute a defensible flood hazard score; missing data is not zero-padded."
            ],
            "recommended_actions": [
                "Expand the date range or verify Sentinel-1/CHIRPS availability for the selected area before acting on flood alerts."
            ],
            "missing_indicators": [k for k in ("rainfall", "terrain", "sar_water") if k not in sub_scores],
            "data_transparency": {
                "datasets": {
                    "rainfall": RAINFALL_DATASET,
                    "terrain": DEM_DATASET,
                    "sar": SENTINEL1_DATASET,
                    "permanent_water_mask": GSW_DATASET,
                },
                "scales_meters": {"rainfall": 5566, "terrain": 90, "sar_water": 30},
                "sar_low_rainfall_dampening_mm": 50.0,
                "limitations": [
                    "Low SAR backscatter in arid terrain (bare sand, salt flats, radar shadow) can mimic water without heavy rainfall.",
                    "Requires ground truth, flood extents, or river gauge records for formal validation.",
                ],
                "thresholds": {
                    "heavy_rain_mm": heavy_rain_threshold_mm,
                    "sar_water_db": sar_water_db_threshold,
                    "permanent_water_occurrence_pct": 50,
                },
                "validation_status": "insufficient_data",
            },
            "methodology_note": (
                "Experimental working flood model combining CHIRPS v3 rainfall, SRTM terrain, "
                "and Sentinel-1 SAR outside JRC >=50% permanent water. Requires validation against "
                "historical flood footprints and river gauge/exposure layers."
            ),
            "chirps_clamped_to": chirps_clamped_to,
            "assessed_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        _store_cached_flood(cache_key, _insuff_payload)
        return _insuff_payload

    expected_chirps_days = max(1, (end_day - start_day).days)
    chirps_coverage_pct = round(min(100.0, (chirps_obs / expected_chirps_days) * 100.0), 1)
    low_slope_pooling_prone = bool(mean_slope_deg is not None and mean_slope_deg < 5.0)
    flood_limitations = [
        "Low SAR backscatter in arid terrain (bare sand, salt flats, radar shadow) can mimic water without heavy rainfall.",
        "Requires ground truth, flood extents, or river gauge records for formal validation.",
    ]

    weight_sum = sum(EXPERIMENTAL_FLOOD_WEIGHTS[k] for k in sub_scores)
    weighted = sum(
        sub_scores[k] * (EXPERIMENTAL_FLOOD_WEIGHTS[k] / weight_sum)
        for k in sub_scores
    )
    final_score = round(_clamp(weighted), 2)
    severity = _classify_flood_severity(final_score)

    driver_map = {
        "rainfall": "Heavy accumulated rainfall (CHIRPS v3)",
        "terrain": "Low-lying / gentle-slope terrain susceptibility (SRTM)",
        "sar_water": "Sentinel-1 SAR low-backscatter water signal outside permanent water",
    }
    top_key = max(sub_scores, key=lambda k: sub_scores[k])
    primary_driver = (
        driver_map[top_key]
        if sub_scores[top_key] >= 25.0
        else "Low combined flood signal across rainfall, terrain, and SAR indicators"
    )

    alerts = []
    actions = ["Monitor local meteorological advisories and river basin water levels."]
    if severity in {"High", "Extreme"}:
        alerts.append(
            f"{severity} flood signal ({final_score}/100) in {scope_label}: {primary_driver}."
        )
        actions = [
            "Prioritize low-lying settlements, drainage channels, and road crossings for field verification.",
            "Cross-check Sentinel-1 SAR candidate water extent against local river gauges and settlement footprints.",
        ]
    elif severity == "Moderate":
        alerts.append(
            f"Moderate flood susceptibility ({final_score}/100) in {scope_label}: {primary_driver}."
        )
        actions = [
            "Track ongoing CHIRPS v3 rainfall accumulation and inspect low-slope floodplains.",
        ]

    _assessed_payload = {
        "study_area": scope_label,
        "county": county,
        "sub_county": sub_county,
        "start_date": start_iso,
        "end_date": end_iso,
        "status": "Assessed",
        "flood_score": final_score,
        "severity": severity,
        "primary_driver": primary_driver,
        "indicators": {
            "rainfall_mm": round(rain_mm, 2) if rain_mm is not None else None,
            "chirps_observations": chirps_obs,
            "expected_chirps_days": expected_chirps_days,
            "chirps_coverage_pct": chirps_coverage_pct,
            "mean_elevation_m": round(mean_elev_m, 1) if mean_elev_m is not None else None,
            "mean_slope_deg": round(mean_slope_deg, 2) if mean_slope_deg is not None else None,
            "low_slope_pooling_prone": low_slope_pooling_prone,
            "sar_water_pct": sar_water_pct,
            "s1_scenes": s1_scenes,
        },
        "sub_scores": {k: round(v, 2) for k, v in sub_scores.items()},
        "data_confidence": _assess_flood_confidence(sub_scores, s1_scenes, chirps_obs),
        "working_weights_used": {
            k: round(EXPERIMENTAL_FLOOD_WEIGHTS[k] / weight_sum, 3)
            for k in sub_scores
        },
        "alerts": alerts,
        "recommended_actions": actions,
        "missing_indicators": [k for k in ("rainfall", "terrain", "sar_water") if k not in sub_scores],
        "data_transparency": {
            "datasets": {
                "rainfall": RAINFALL_DATASET,
                "terrain": DEM_DATASET,
                "sar": SENTINEL1_DATASET,
                "permanent_water_mask": GSW_DATASET,
            },
            "scales_meters": {"rainfall": 5566, "terrain": 90, "sar_water": 30},
            "thresholds": {
                "heavy_rain_mm": heavy_rain_threshold_mm,
                "sar_water_db": sar_water_db_threshold,
                "permanent_water_occurrence_pct": 50,
            },
            "coverage": {
                "chirps_observations": chirps_obs,
                "expected_chirps_days": expected_chirps_days,
                "chirps_coverage_pct": chirps_coverage_pct,
                "s1_scenes": s1_scenes,
            },
            "limitations": flood_limitations,
            "validation": {
                "status": "unvalidated_screening",
                "precision": None,
                "recall": None,
                "f1_score": None,
                "confusion_matrix": None,
                "spatial_agreement": None,
            },
            "provenance": {
                "sources": {
                    "rainfall": RAINFALL_DATASET,
                    "terrain": DEM_DATASET,
                    "sar": SENTINEL1_DATASET,
                    "permanent_water_mask": GSW_DATASET,
                },
                "window": {"start_date": start_iso, "end_date": end_iso, "clamped_to": chirps_clamped_to},
                "resolutions_m": {"rainfall": 5566, "terrain": 90, "sar_water": 30},
                "observations": {"chirps": chirps_obs, "s1_scenes": s1_scenes},
                "coverage": {"chirps_pct": chirps_coverage_pct, "expected_chirps_days": expected_chirps_days},
                "limitations": flood_limitations,
            },
        },
        "methodology_note": (
            "Experimental working flood model combining CHIRPS v3 rainfall, SRTM terrain, "
            "and Sentinel-1 SAR outside JRC >=50% permanent water. Requires validation against "
            "historical flood footprints and river gauge/exposure layers."
        ),
        "chirps_clamped_to": chirps_clamped_to,
            "assessed_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    _store_cached_flood(cache_key, _assessed_payload)
    return _assessed_payload




def _batch_flood_all_counties(
    county_names,
    start_iso,
    end_iso,
    heavy_rain_threshold_mm=250.0,
    sar_water_db_threshold=-16.5,
):
    """Compute flood indicators across multiple counties in batched reduceRegions calls."""
    names = [str(c) for c in (county_names or []) if c]
    if not names:
        return {}

    fc = get_kenya_counties().filter(ee.Filter.inList("GAUL1_NAME", names))
    domain_geom = fc.geometry()

    rain_col = (
        ee.ImageCollection(RAINFALL_DATASET)
        .filterBounds(domain_geom)
        .filterDate(start_iso, end_iso)
    )
    chirps_obs = int(rain_col.size().getInfo() or 0)
    rain_img = rain_col.sum().rename("rainfall_mm") if chirps_obs > 0 else ee.Image.constant(0).updateMask(ee.Image(0)).rename("rainfall_mm")

    dem_img = ee.Image(DEM_DATASET).select("elevation").rename("elevation")
    slope_img = ee.Terrain.slope(dem_img).rename("slope_deg")

    s1_col = (
        ee.ImageCollection(SENTINEL1_DATASET)
        .filterBounds(domain_geom)
        .filterDate(start_iso, end_iso)
        .filter(ee.Filter.eq("instrumentMode", "IW"))
        .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VV"))
        .select("VV")
    )
    s1_scenes = int(s1_col.size().getInfo() or 0)
    if s1_scenes > 0:
        gsw_perm = ee.Image(GSW_DATASET).select("occurrence").unmask(0).gte(50)
        flat_terrain_mask = slope_img.lt(5.0)
        vv_mean = s1_col.mean()
        sar_pct_img = (
            vv_mean.lt(sar_water_db_threshold)
            .And(gsw_perm.Not())
            .And(flat_terrain_mask)
            .multiply(100.0)
            .rename("flood_water_pct")
        )
    else:
        sar_pct_img = ee.Image.constant(0).updateMask(ee.Image(0)).rename("flood_water_pct")

    terrain_stack = (
        dem_img.addBands(slope_img)
        .reduceRegions(
            collection=fc,
            reducer=ee.Reducer.mean(),
            scale=90,
            tileScale=2,
        )
        .map(lambda f: f.setGeometry(None))
        .limit(100)
        .getInfo()
    )

    terrain_by_county = {}
    for feat in (terrain_stack or {}).get("features", []):
        props = feat.get("properties") or {}
        cname = props.get("GAUL1_NAME")
        if cname:
            terrain_by_county[cname] = {
                "mean_elevation_m": props.get("elevation"),
                "mean_slope_deg": props.get("slope_deg"),
                "chirps_observations": chirps_obs,
                "s1_scenes": s1_scenes,
            }

    if chirps_obs > 0:
        rain_fc = (
            rain_img.reduceRegions(
                collection=fc,
                reducer=ee.Reducer.mean(),
                scale=5000,
                tileScale=2,
            )
            .map(lambda f: f.setGeometry(None))
            .limit(100)
            .getInfo()
        )
        for feat in (rain_fc or {}).get("features", []):
            props = feat.get("properties") or {}
            cname = props.get("GAUL1_NAME")
            if cname in terrain_by_county:
                terrain_by_county[cname]["rainfall_mm"] = props.get("mean", props.get("rainfall_mm"))
    else:
        for cname in terrain_by_county:
            terrain_by_county[cname]["rainfall_mm"] = None

    if s1_scenes > 0:
        sar_fc = (
            sar_pct_img.reduceRegions(
                collection=fc,
                reducer=ee.Reducer.mean(),
                scale=90,
                tileScale=4,
            )
            .map(lambda f: f.setGeometry(None))
            .limit(100)
            .getInfo()
        )
        for feat in (sar_fc or {}).get("features", []):
            props = feat.get("properties") or {}
            cname = props.get("GAUL1_NAME")
            if cname in terrain_by_county:
                terrain_by_county[cname]["sar_water_pct"] = props.get("mean", props.get("flood_water_pct"))
    else:
        for cname in terrain_by_county:
            terrain_by_county[cname]["sar_water_pct"] = None

    return terrain_by_county


def assess_multiple_counties_flood(
    counties,
    start_date,
    end_date,
    progress_callback=None,
    heavy_rain_threshold_mm=250.0,
    sar_water_db_threshold=-16.5,
):
    """Run flood hazard screening across a list of Kenyan counties."""
    county_list = list(counties) if counties else get_kenya_county_names()
    total = len(county_list)
    start_iso = str(start_date)[:10]
    raw_end_iso = str(end_date)[:10]
    end_iso, chirps_clamped_to = _clamp_end_to_latest_chirps(start_iso, raw_end_iso)
    results = []

    batched_stats = {}
    if total >= 2:
        try:
            batched_stats = _batch_flood_all_counties(
                county_list,
                start_iso=start_iso,
                end_iso=end_iso,
                heavy_rain_threshold_mm=heavy_rain_threshold_mm,
                sar_water_db_threshold=sar_water_db_threshold,
            )
        except Exception:
            batched_stats = {}

    for idx, cname in enumerate(county_list, start=1):
        if progress_callback:
            progress_callback(idx, total, cname)
        try:
            b = batched_stats.get(cname)
            if b:
                rain_mm = b.get("rainfall_mm")
                chirps_obs = int(b.get("chirps_observations") or 0)
                mean_elev_m = b.get("mean_elevation_m")
                mean_slope_deg = b.get("mean_slope_deg")
                sar_water_pct = b.get("sar_water_pct")
                s1_scenes = int(b.get("s1_scenes") or 0)

                terrain_score = None
                if mean_elev_m is not None and mean_slope_deg is not None:
                    elev_factor = _clamp(((1500.0 - float(mean_elev_m)) / 1500.0) * 100.0)
                    slope_factor = _clamp(((8.0 - float(mean_slope_deg)) / 8.0) * 100.0)
                    terrain_score = _clamp(0.5 * elev_factor + 0.5 * slope_factor)

                sar_score = None
                if sar_water_pct is not None:
                    sar_water_pct = round(_clamp(float(sar_water_pct)), 2)
                    sar_score = _clamp((sar_water_pct / 15.0) * 100.0)

                sub_scores = {}
                if rain_mm is not None:
                    sub_scores["rainfall"] = _clamp((float(rain_mm) / max(1.0, float(heavy_rain_threshold_mm))) * 100.0)
                if terrain_score is not None:
                    sub_scores["terrain"] = terrain_score
                if sar_score is not None:
                    sub_scores["sar_water"] = sar_score

                sufficient = ("rainfall" in sub_scores) and (len(sub_scores) >= 2)
                if not sufficient:
                    res = {
                        "study_area": cname,
                        "county": cname,
                        "sub_county": None,
                        "start_date": start_iso,
                        "end_date": end_iso,
                        "status": "Insufficient Data",
                        "flood_score": None,
                        "severity": "Insufficient Data",
                        "primary_driver": "Insufficient valid satellite/terrain observations",
                        "indicators": {
                            "rainfall_mm": round(float(rain_mm), 2) if rain_mm is not None else None,
                            "chirps_observations": chirps_obs,
                            "mean_elevation_m": round(float(mean_elev_m), 1) if mean_elev_m is not None else None,
                            "mean_slope_deg": round(float(mean_slope_deg), 2) if mean_slope_deg is not None else None,
                            "sar_water_pct": sar_water_pct,
                            "s1_scenes": s1_scenes,
                        },
                        "sub_scores": {k: round(v, 2) for k, v in sub_scores.items()},
                        "alerts": [
                            "Insufficient valid observations to compute a defensible flood hazard score; missing data is not zero-padded."
                        ],
                        "recommended_actions": [
                            "Expand the date range or verify Sentinel-1/CHIRPS availability for the selected area before acting on flood alerts."
                        ],
                        "methodology_note": (
                            "Experimental working flood model combining CHIRPS v3 rainfall, SRTM terrain, "
                            "and Sentinel-1 SAR outside JRC >=50% permanent water."
                        ),
                        "chirps_clamped_to": chirps_clamped_to,
                        "assessed_at_utc": datetime.now(timezone.utc).isoformat(),
                    }
                else:
                    weight_sum = sum(EXPERIMENTAL_FLOOD_WEIGHTS[k] for k in sub_scores)
                    weighted = sum(
                        sub_scores[k] * (EXPERIMENTAL_FLOOD_WEIGHTS[k] / weight_sum)
                        for k in sub_scores
                    )
                    final_score = round(_clamp(weighted), 2)
                    severity = _classify_flood_severity(final_score)
                    driver_map = {
                        "rainfall": "Heavy accumulated rainfall (CHIRPS v3)",
                        "terrain": "Low-lying / gentle-slope terrain susceptibility (SRTM)",
                        "sar_water": "Sentinel-1 SAR low-backscatter water signal outside permanent water",
                    }
                    top_key = max(sub_scores, key=lambda k: sub_scores[k])
                    primary_driver = (
                        driver_map[top_key]
                        if sub_scores[top_key] >= 25.0
                        else "Low combined flood signal across rainfall, terrain, and SAR indicators"
                    )
                    res = {
                        "study_area": cname,
                        "county": cname,
                        "sub_county": None,
                        "start_date": start_iso,
                        "end_date": end_iso,
                        "status": "Assessed",
                        "flood_score": final_score,
                        "severity": severity,
                        "primary_driver": primary_driver,
                        "indicators": {
                            "rainfall_mm": round(float(rain_mm), 2) if rain_mm is not None else None,
                            "chirps_observations": chirps_obs,
                            "mean_elevation_m": round(float(mean_elev_m), 1) if mean_elev_m is not None else None,
                            "mean_slope_deg": round(float(mean_slope_deg), 2) if mean_slope_deg is not None else None,
                            "sar_water_pct": sar_water_pct,
                            "s1_scenes": s1_scenes,
                        },
                        "sub_scores": {k: round(v, 2) for k, v in sub_scores.items()},
                        "data_confidence": _assess_flood_confidence(sub_scores, s1_scenes, chirps_obs),
                        "working_weights_used": {
                            k: round(EXPERIMENTAL_FLOOD_WEIGHTS[k] / weight_sum, 3)
                            for k in sub_scores
                        },
                        "methodology_note": (
                            "Experimental working flood model combining CHIRPS v3 rainfall, SRTM terrain, "
                            "and Sentinel-1 SAR outside JRC >=50% permanent water."
                        ),
                        "chirps_clamped_to": chirps_clamped_to,
                        "assessed_at_utc": datetime.now(timezone.utc).isoformat(),
                    }
            else:
                res = assess_area_flood(county=cname, start_date=start_date, end_date=end_date)
        except Exception as err:
            res = {
                "study_area": cname,
                "county": cname,
                "sub_county": None,
                "start_date": str(start_date)[:10],
                "end_date": str(end_date)[:10],
                "status": "Insufficient Data",
                "flood_score": None,
                "severity": "Insufficient Data",
                "primary_driver": f"Assessment unavailable: {err}",
                "indicators": {},
                "sub_scores": {},
                "alerts": [f"Flood assessment failed for {cname}: {err}"],
                "recommended_actions": ["Retry after checking Earth Engine connectivity and date range."],
                "methodology_note": "Experimental working flood model.",
                "chirps_clamped_to": chirps_clamped_to,
                "assessed_at_utc": datetime.now(timezone.utc).isoformat(),
            }
        results.append(res)

    assessed = [r for r in results if r.get("status") == "Assessed" and r.get("flood_score") is not None]
    priorities = sorted(assessed, key=lambda r: r["flood_score"], reverse=True)
    mean_score = (
        round(sum(r["flood_score"] for r in assessed) / len(assessed), 2)
        if assessed
        else None
    )
    return {
        "start_date": start_iso,
        "end_date": end_iso,
        "chirps_clamped_to": chirps_clamped_to,
        "counties_requested": total,
        "counties_assessed": len(assessed),
        "counties_insufficient": total - len(assessed),
        "overall_mean_score": mean_score,
        "priority_counties": priorities[:10],
        "county_results": results,
    }
