import math
import hashlib
import json
import os
import time
from datetime import date, datetime, timezone
from pathlib import Path
import ee

from gee_engine import (
    get_latest_chirps_date,
    get_kenya_admin_areas,
    get_study_area_geometry,
    mask_sentinel2_clouds,
    mask_landsat_clouds,
    calculate_landsat_temperature,
)

# Working experimental weights (sum to 1.0 across available indicators)
EXPERIMENTAL_WEIGHTS = {
    "rainfall": 0.45,
    "ndvi": 0.35,
    "lst": 0.20,
}

# Experimental severity thresholds on a 0-100 drought stress scale
SEVERITY_THRESHOLDS = [
    (75.0, "Extreme"),
    (55.0, "High"),
    (30.0, "Moderate"),
    (0.0, "Low"),
]

_CACHE_DIR = Path(".cache")
_DISK_CACHE_FILE = _CACHE_DIR / "drought_window_cache.json"
_MEM_CACHE = {}
_MEM_TTL_SECONDS = 3600
_ENGINE_CACHE_VERSION = "v1_chirps_s2_l89"


def _load_disk_cache():
    if not _DISK_CACHE_FILE.exists():
        return {}
    try:
        with open(_DISK_CACHE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_disk_cache(cache_dict):
    try:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp_path = _DISK_CACHE_FILE.with_suffix(".tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(cache_dict, f)
        os.replace(tmp_path, _DISK_CACHE_FILE)
    except Exception:
        pass


_DISK_CACHE = _load_disk_cache()


def _make_window_cache_key(scope_label, start_iso, end_iso):
    raw = f"{_ENGINE_CACHE_VERSION}|{scope_label}|{start_iso}|{end_iso}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _is_historical_window(end_iso):
    try:
        return date.fromisoformat(str(end_iso)[:10]) < date.today()
    except Exception:
        return False


def _assess_drought_confidence(sub_scores, s2_scenes, landsat_scenes, chirps_obs):
    opt_scenes = (s2_scenes or 0) + (landsat_scenes or 0)
    if len(sub_scores) == 3 and opt_scenes >= 2 and (chirps_obs or 0) >= 5:
        return "High"
    if len(sub_scores) >= 2:
        return "Medium"
    return "Low"


def _clamp(value, low=0.0, high=100.0):
    return max(low, min(high, float(value)))


def _shift_year_safe(target_date, year):
    """Shift a date to a target year, clamping Feb 29 to Feb 28 if needed."""
    try:
        return target_date.replace(year=year)
    except ValueError:
        return target_date.replace(year=year, day=28)


def _build_baseline_windows(start_day, end_day, baseline_years=5):
    """
    Build matching calendar-date windows for the preceding `baseline_years`
    so each county is compared against its own seasonal norm.
    """
    windows = []
    for offset in range(1, baseline_years + 1):
        b_start = _shift_year_safe(start_day, start_day.year - offset)
        b_end = _shift_year_safe(end_day, end_day.year - offset)
        if b_start < b_end:
            windows.append((b_start.isoformat(), b_end.isoformat()))
    return windows


def _safe_mean_from_reducer(image, band_name, geometry, scale, tile_scale=1):
    """Run a single mean reducer and return float or None."""
    stats = (
        image.select(band_name)
        .reduceRegion(
            reducer=ee.Reducer.mean(),
            geometry=geometry,
            scale=scale,
            maxPixels=1e13,
            tileScale=tile_scale,
            bestEffort=True,
        )
        .getInfo()
    )
    if isinstance(stats, dict) and stats.get(band_name) is not None:
        return float(stats[band_name])
    return None


def _compute_window_indicators(geometry, start_iso, end_iso, scope_label="geom"):
    """
    Compute rainfall (CHIRPS v3), vegetation greenness (Sentinel-2 NDVI),
    and satellite-observed land surface temperature (Landsat 8/9 LST)
    for a single geometry and date window. Uses disk cache for historical
    windows and short-lived memory cache for current/recent windows.
    """
    key = _make_window_cache_key(scope_label, start_iso, end_iso)
    is_hist = _is_historical_window(end_iso)

    if is_hist and key in _DISK_CACHE:
        return dict(_DISK_CACHE[key])

    mem_entry = _MEM_CACHE.get(key)
    if mem_entry and (time.time() - mem_entry["ts"]) < _MEM_TTL_SECONDS:
        return dict(mem_entry["value"])

    # 1. CHIRPS v3 Accumulated Rainfall (mm)
    chirps = (
        ee.ImageCollection("UCSB-CHC/CHIRPS/V3/DAILY_SAT")
        .filterBounds(geometry)
        .filterDate(start_iso, end_iso)
        .select("precipitation")
    )
    chirps_count = int(chirps.size().getInfo())
    rainfall_mm = None
    if chirps_count > 0:
        rainfall_mm = _safe_mean_from_reducer(
            chirps.sum().rename("rainfall_mm"),
            "rainfall_mm",
            geometry,
            scale=5566,
            tile_scale=1,
        )

    # 2. Sentinel-2 Cloud-Masked NDVI
    s2 = (
        ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
        .filterBounds(geometry)
        .filterDate(start_iso, end_iso)
        .filter(ee.Filter.lte("CLOUDY_PIXEL_PERCENTAGE", 25))
        .map(mask_sentinel2_clouds)
    )
    s2_count = int(s2.size().getInfo())
    ndvi_mean = None
    if s2_count > 0:
        ndvi_img = s2.median().normalizedDifference(["B8", "B4"]).rename("NDVI")
        ndvi_mean = _safe_mean_from_reducer(
            ndvi_img,
            "NDVI",
            geometry,
            scale=100,
            tile_scale=2,
        )

    # 3. Landsat 8/9 Satellite-Observed Land Surface Temperature (C)
    l8 = (
        ee.ImageCollection("LANDSAT/LC08/C02/T1_L2")
        .filterBounds(geometry)
        .filterDate(start_iso, end_iso)
        .filter(ee.Filter.lt("CLOUD_COVER", 35))
        .map(mask_landsat_clouds)
        .map(calculate_landsat_temperature)
    )
    l9 = (
        ee.ImageCollection("LANDSAT/LC09/C02/T1_L2")
        .filterBounds(geometry)
        .filterDate(start_iso, end_iso)
        .filter(ee.Filter.lt("CLOUD_COVER", 35))
        .map(mask_landsat_clouds)
        .map(calculate_landsat_temperature)
    )
    landsat = l8.merge(l9)
    landsat_count = int(landsat.size().getInfo())
    lst_celsius = None
    if landsat_count > 0:
        lst_img = landsat.mean().rename("LST_Celsius")
        lst_celsius = _safe_mean_from_reducer(
            lst_img,
            "LST_Celsius",
            geometry,
            scale=100,
            tile_scale=2,
        )

    result = {
        "rainfall_mm": rainfall_mm,
        "chirps_observations": chirps_count,
        "ndvi": ndvi_mean,
        "s2_scenes": s2_count,
        "lst_celsius": lst_celsius,
        "landsat_scenes": landsat_count,
    }

    if is_hist:
        _DISK_CACHE[key] = dict(result)
        _save_disk_cache(_DISK_CACHE)
    else:
        _MEM_CACHE[key] = {"ts": time.time(), "value": dict(result)}

    return result


def _classify_severity(score):
    for threshold, label in SEVERITY_THRESHOLDS:
        if score >= threshold:
            return label
    return "Low"


def _build_alerts_and_actions(status, severity, anomalies, current_obs, baseline_obs):
    """
    Generate transparent threshold-crossing alerts and evidence-grounded
    recommended actions based strictly on observed anomalies.
    """
    if status != "Assessed":
        return (
            [
                "Insufficient valid satellite or rainfall observations to verify drought threshold crossings."
            ],
            [
                "Expand the analysis date range or inspect individual CHIRPS, Sentinel-2, and Landsat scenes before making operational decisions."
            ],
        )

    alerts = []
    actions = []

    rain_anom = anomalies.get("rainfall_pct_anomaly")
    ndvi_anom = anomalies.get("ndvi_anomaly")
    lst_anom = anomalies.get("lst_anomaly_celsius")

    if rain_anom is not None and rain_anom <= -20.0:
        alerts.append(
            f"Rainfall deficit threshold crossed: {rain_anom:+.1f}% vs. historical seasonal norm "
            f"({current_obs.get('rainfall_mm')} mm vs. {baseline_obs.get('rainfall_mm')} mm)."
        )
        actions.append(
            "Prioritize water-harvesting storage, borehole servicing, and early dry-spell advisories for rain-fed farmers and pastoral corridors."
        )

    if ndvi_anom is not None and ndvi_anom <= -0.05:
        alerts.append(
            f"Vegetation stress threshold crossed: NDVI anomaly {ndvi_anom:+.4f} below seasonal baseline "
            f"({current_obs.get('ndvi')} vs. {baseline_obs.get('ndvi')})."
        )
        actions.append(
            "Conduct targeted rangeland/crop-condition field verification in affected sub-counties and monitor livestock forage availability."
        )

    if lst_anom is not None and lst_anom >= 1.5:
        alerts.append(
            f"Surface thermal threshold crossed: satellite-observed land surface temperature is "
            f"{lst_anom:+.2f} C above historical baseline (LST is not air temperature)."
        )
        actions.append(
            "Factor elevated soil/surface evaporative demand into irrigation scheduling and heat-stress advisories."
        )

    if not alerts:
        alerts.append(
            "No adverse drought anomaly thresholds crossed; rainfall, NDVI, and satellite-observed LST are near or more favorable than seasonal norms."
        )
        actions.append(
            "Maintain routine seasonal monitoring and update county assessments at the next dekadal or monthly checkpoint."
        )
    elif severity in ("High", "Extreme"):
        actions.append(
            "Flag county for priority multi-agency review (NDMA / county agriculture and water departments) and drill down to sub-county/ward level."
        )

    return alerts, actions


def _batch_chirps_all_counties(start_iso, end_iso):
    """
    Compute CHIRPS accumulated rainfall across all Kenya counties in a single
    reduceRegions call. Returns dict {county_name: rainfall_mm} or None on error.
    """
    try:
        admin_fc = get_kenya_admin_areas()
        chirps = (
            ee.ImageCollection("UCSB-CHC/CHIRPS/V3/DAILY_SAT")
            .filterDate(start_iso, end_iso)
            .select("precipitation")
        )
        count = int(chirps.size().getInfo())
        if count <= 0:
            return {}
        rain_sum = chirps.sum().rename("rainfall_mm")
        fc = rain_sum.reduceRegions(
            collection=admin_fc,
            reducer=ee.Reducer.mean(),
            scale=5566,
            tileScale=2,
        ).getInfo()
        out = {}
        for feat in (fc or {}).get("features", []):
            props = feat.get("properties") or {}
            cname = props.get("GAUL1_NAME") or props.get("name")
            val = props.get("mean") if "mean" in props else props.get("rainfall_mm")
            if cname and val is not None:
                out[str(cname)] = float(val)
        return out
    except Exception:
        return None


def _batch_window_indicators_all_counties(start_iso, end_iso):
    """
    Compute rainfall_mm, ndvi, and lst_celsius across all Kenya counties for a
    date window using reduceRegions without extra .size().getInfo() calls.
    """
    out = {}
    is_hist = _is_historical_window(end_iso)
    now = time.time()

    try:
        admin_fc = get_kenya_admin_areas()
        domain_geom = admin_fc.geometry()

        rain_map = {}
        try:
            chirps = (
                ee.ImageCollection("UCSB-CHC/CHIRPS/V3/DAILY_SAT")
                .filterBounds(domain_geom)
                .filterDate(start_iso, end_iso)
                .select("precipitation")
            )
            rain_fc = (
                chirps.sum()
                .rename("rainfall_mm")
                .reduceRegions(
                    collection=admin_fc,
                    reducer=ee.Reducer.mean(),
                    scale=5566,
                    tileScale=2,
                )
                .map(lambda f: f.setGeometry(None))
                .limit(100)
                .getInfo()
            )
            for feat in (rain_fc or {}).get("features", []):
                props = feat.get("properties") or {}
                cname = props.get("GAUL1_NAME") or props.get("name")
                val = props.get("mean") if "mean" in props else props.get("rainfall_mm")
                if cname and val is not None:
                    rain_map[str(cname)] = float(val)
        except Exception:
            rain_map = {}

        ndvi_map = {}
        try:
            s2 = (
                ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
                .filterBounds(domain_geom)
                .filterDate(start_iso, end_iso)
                .filter(ee.Filter.lte("CLOUDY_PIXEL_PERCENTAGE", 25))
                .map(mask_sentinel2_clouds)
            )
            ndvi_fc = (
                s2.median()
                .normalizedDifference(["B8", "B4"])
                .rename("NDVI")
                .reduceRegions(
                    collection=admin_fc,
                    reducer=ee.Reducer.mean(),
                    scale=500,
                    tileScale=4,
                )
                .map(lambda f: f.setGeometry(None))
                .limit(100)
                .getInfo()
            )
            for feat in (ndvi_fc or {}).get("features", []):
                props = feat.get("properties") or {}
                cname = props.get("GAUL1_NAME") or props.get("name")
                val = props.get("mean") if "mean" in props else props.get("NDVI")
                if cname and val is not None:
                    ndvi_map[str(cname)] = float(val)
        except Exception:
            ndvi_map = {}

        lst_map = {}
        try:
            l8 = (
                ee.ImageCollection("LANDSAT/LC08/C02/T1_L2")
                .filterBounds(domain_geom)
                .filterDate(start_iso, end_iso)
                .filter(ee.Filter.lt("CLOUD_COVER", 35))
                .map(mask_landsat_clouds)
                .map(calculate_landsat_temperature)
            )
            l9 = (
                ee.ImageCollection("LANDSAT/LC09/C02/T1_L2")
                .filterBounds(domain_geom)
                .filterDate(start_iso, end_iso)
                .filter(ee.Filter.lt("CLOUD_COVER", 35))
                .map(mask_landsat_clouds)
                .map(calculate_landsat_temperature)
            )
            lst_fc = (
                l8.merge(l9)
                .mean()
                .rename("LST_Celsius")
                .reduceRegions(
                    collection=admin_fc,
                    reducer=ee.Reducer.mean(),
                    scale=500,
                    tileScale=4,
                )
                .map(lambda f: f.setGeometry(None))
                .limit(100)
                .getInfo()
            )
            for feat in (lst_fc or {}).get("features", []):
                props = feat.get("properties") or {}
                cname = props.get("GAUL1_NAME") or props.get("name")
                val = props.get("mean") if "mean" in props else props.get("LST_Celsius")
                if cname and val is not None:
                    lst_map[str(cname)] = float(val)
        except Exception:
            lst_map = {}

        all_names = set(rain_map) | set(ndvi_map) | set(lst_map)
        disk_dirty = False
        for cname in all_names:
            obs = {
                "rainfall_mm": rain_map.get(cname),
                "chirps_observations": 1 if cname in rain_map else 0,
                "ndvi": ndvi_map.get(cname),
                "s2_scenes": 1 if cname in ndvi_map else 0,
                "lst_celsius": lst_map.get(cname),
                "landsat_scenes": 1 if cname in lst_map else 0,
            }
            out[cname] = obs
            w_key = _make_window_cache_key(f"county:{cname}", start_iso, end_iso)
            if is_hist:
                _DISK_CACHE[w_key] = dict(obs)
                disk_dirty = True
            else:
                _MEM_CACHE[w_key] = {"ts": now, "value": dict(obs)}
        if disk_dirty:
            _save_disk_cache(_DISK_CACHE)
    except Exception:
        return {}

    return out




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

def assess_county_drought(
    county,
    start_date,
    end_date,
    baseline_years=5,
    min_baseline_years=3,
    _prefetched_current_rain=None,
    _prefetched_baseline_rain=None,
    _prefetched_current_obs=None,
    _prefetched_baseline_obs=None,
):
    """
    Assess drought conditions for a single Kenyan county relative to its own
    historical baseline over matching calendar dates.
    """
    start_day = date.fromisoformat(str(start_date)[:10])
    end_day = date.fromisoformat(str(end_date)[:10])
    if start_day >= end_day:
        raise ValueError("end_date must be later than start_date.")
    end_day, chirps_clamped_to = _clamp_end_to_latest_chirps(start_day, end_day)

    geometry = get_study_area_geometry(county=county)
    scope_label = f"county:{county}"

    if isinstance(_prefetched_current_obs, dict) and _prefetched_current_obs:
        current = dict(_prefetched_current_obs)
    else:
        current = _compute_window_indicators(
            geometry, start_day.isoformat(), end_day.isoformat(), scope_label=scope_label
        )
    if _prefetched_current_rain is not None and current["rainfall_mm"] is None:
        current["rainfall_mm"] = float(_prefetched_current_rain)

    baseline_windows = _build_baseline_windows(
        start_day, end_day, baseline_years=baseline_years
    )
    baseline_start = baseline_windows[-1][0] if baseline_windows else None
    baseline_end = baseline_windows[0][1] if baseline_windows else None
    expected_chirps_days = max(1, (end_day - start_day).days)
    chirps_coverage_pct = round(
        min(100.0, ((current.get("chirps_observations") or 0) / expected_chirps_days) * 100.0), 1
    )
    hist_rain, hist_ndvi, hist_lst = [], [], []

    prefetched_map = _prefetched_baseline_rain or {}
    prefetched_obs_map = _prefetched_baseline_obs or {}
    for b_start, b_end in baseline_windows:
        if (b_start, b_end) in prefetched_obs_map and isinstance(prefetched_obs_map[(b_start, b_end)], dict):
            obs = dict(prefetched_obs_map[(b_start, b_end)])
        else:
            obs = _compute_window_indicators(geometry, b_start, b_end, scope_label=scope_label)
        rain_val = obs["rainfall_mm"]
        if rain_val is None and (b_start, b_end) in prefetched_map:
            rain_val = prefetched_map[(b_start, b_end)]
        if rain_val is not None:
            hist_rain.append(rain_val)
        if obs["ndvi"] is not None:
            hist_ndvi.append(obs["ndvi"])
        if obs["lst_celsius"] is not None:
            hist_lst.append(obs["lst_celsius"])

    baseline_rain = (
        sum(hist_rain) / len(hist_rain)
        if len(hist_rain) >= min_baseline_years
        else None
    )
    baseline_ndvi = (
        sum(hist_ndvi) / len(hist_ndvi)
        if len(hist_ndvi) >= min_baseline_years
        else None
    )
    baseline_lst = (
        sum(hist_lst) / len(hist_lst)
        if len(hist_lst) >= min_baseline_years
        else None
    )

    sub_scores = {}
    anomalies = {
        "rainfall_pct_anomaly": None,
        "rainfall_spi_z": None,
        "ndvi_anomaly": None,
        "lst_anomaly_celsius": None,
    }

    if current["rainfall_mm"] is not None and baseline_rain and baseline_rain > 0:
        rain_pct = ((current["rainfall_mm"] - baseline_rain) / baseline_rain) * 100.0
        anomalies["rainfall_pct_anomaly"] = round(rain_pct, 2)
        sub_scores["rainfall"] = _clamp((-rain_pct / 60.0) * 100.0)
        if len(hist_rain) >= 3:
            mean_r = sum(hist_rain) / len(hist_rain)
            var_r = sum((x - mean_r) ** 2 for x in hist_rain) / (len(hist_rain) - 1)
            std_r = math.sqrt(var_r) if var_r > 0 else 0.0
            if std_r > 0:
                anomalies["rainfall_spi_z"] = round((current["rainfall_mm"] - mean_r) / std_r, 3)

    if current["ndvi"] is not None and baseline_ndvi is not None:
        ndvi_diff = current["ndvi"] - baseline_ndvi
        anomalies["ndvi_anomaly"] = round(ndvi_diff, 4)
        abs_ndvi_score = _clamp((-ndvi_diff / 0.20) * 100.0)
        if isinstance(baseline_ndvi, (int, float)) and baseline_ndvi > 0.05:
            rel_drop_pct = (-ndvi_diff / float(baseline_ndvi)) * 100.0
            rel_ndvi_score = _clamp((rel_drop_pct / 35.0) * 100.0)
            sub_scores["ndvi"] = round(0.5 * abs_ndvi_score + 0.5 * rel_ndvi_score, 2)
        else:
            sub_scores["ndvi"] = abs_ndvi_score

    if current["lst_celsius"] is not None and baseline_lst is not None:
        lst_diff = current["lst_celsius"] - baseline_lst
        anomalies["lst_anomaly_celsius"] = round(lst_diff, 2)
        sub_scores["lst"] = _clamp((lst_diff / 5.0) * 100.0)

    has_sufficient_data = (
        "rainfall" in sub_scores and len(sub_scores) >= 2
    )

    baseline_summary = {
        "baseline_years_requested": baseline_years,
        "baseline_start": baseline_start,
        "baseline_end": baseline_end,
        "rainfall_mm": round(baseline_rain, 2) if baseline_rain is not None else None,
        "rainfall_valid_years": len(hist_rain),
        "ndvi": round(baseline_ndvi, 4) if baseline_ndvi is not None else None,
        "ndvi_valid_years": len(hist_ndvi),
        "lst_celsius": round(baseline_lst, 2) if baseline_lst is not None else None,
        "lst_valid_years": len(hist_lst),
    }

    current_summary = {
        "rainfall_mm": round(current["rainfall_mm"], 2) if current["rainfall_mm"] is not None else None,
        "chirps_observations": current["chirps_observations"],
        "expected_chirps_days": expected_chirps_days,
        "chirps_coverage_pct": chirps_coverage_pct,
        "ndvi": round(current["ndvi"], 4) if current["ndvi"] is not None else None,
        "s2_scenes": current["s2_scenes"],
        "lst_celsius": round(current["lst_celsius"], 2) if current["lst_celsius"] is not None else None,
        "landsat_scenes": current["landsat_scenes"],
    }

    if not has_sufficient_data:
        alerts, actions = _build_alerts_and_actions(
            "Insufficient Data", "Insufficient Data", anomalies, current_summary, baseline_summary
        )
        return {
            "county": county,
            "start_date": start_day.isoformat(),
            "end_date": end_day.isoformat(),
            "status": "Insufficient Data",
            "drought_score": None,
            "severity": "Insufficient Data",
            "primary_driver": "Insufficient valid observations",
            "current_observations": current_summary,
            "historical_baseline": baseline_summary,
            "anomalies": anomalies,
            "sub_scores": {k: round(v, 2) for k, v in sub_scores.items()},
            "alerts": alerts,
            "recommended_actions": actions,
            "methodology_note": (
                "Experimental working scoring model. Insufficient valid current "
                "or historical baseline observations to assign a drought score."
            ),
            "missing_indicators": [k for k in ("rainfall", "ndvi", "lst") if k not in sub_scores],
            "data_transparency": {
                "datasets": {
                    "rainfall": "UCSB-CHC/CHIRPS/V3/DAILY_SAT",
                    "ndvi": "COPERNICUS/S2_SR_HARMONIZED",
                    "lst": ["LANDSAT/LC08/C02/T1_L2", "LANDSAT/LC09/C02/T1_L2"],
                },
                "scales_meters": {"rainfall": 5566, "ndvi": 100, "lst": 100},
                "baseline_years_requested": baseline_years,
                "baseline_start": baseline_start,
                "baseline_end": baseline_end,
                "min_baseline_years_required": min_baseline_years,
                "coverage": {
                    "chirps_observations": current["chirps_observations"],
                    "expected_chirps_days": expected_chirps_days,
                    "chirps_coverage_pct": chirps_coverage_pct,
                    "s2_scenes": current["s2_scenes"],
                    "landsat_scenes": current["landsat_scenes"],
                },
                "validation_status": "insufficient_data",
                "limitations": [
                    "Satellite LST measures surface skin temperature, not near-surface air temperature.",
                    "Missing or cloud-filtered observations are excluded rather than imputed as zero risk.",
                ],
                "provenance": {
                    "sources": {
                        "rainfall": "UCSB-CHC/CHIRPS/V3/DAILY_SAT",
                        "ndvi": "COPERNICUS/S2_SR_HARMONIZED",
                        "lst": ["LANDSAT/LC08/C02/T1_L2", "LANDSAT/LC09/C02/T1_L2"],
                    },
                    "window": {"start_date": start_day.isoformat(), "end_date": end_day.isoformat(), "clamped_to": chirps_clamped_to},
                    "resolutions_m": {"rainfall": 5566, "ndvi": 100, "lst": 100},
                    "observations": {
                        "chirps": current["chirps_observations"],
                        "s2_scenes": current["s2_scenes"],
                        "landsat_scenes": current["landsat_scenes"],
                    },
                    "coverage": {"chirps_pct": chirps_coverage_pct, "expected_chirps_days": expected_chirps_days},
                    "limitations": [
                        "Satellite LST measures surface skin temperature, not near-surface air temperature.",
                        "Missing or cloud-filtered observations are excluded rather than imputed as zero risk.",
                    ],
                },
            },
            "chirps_clamped_to": chirps_clamped_to,
            "assessed_at_utc": datetime.now(timezone.utc).isoformat(),
        }

    active_weight_sum = sum(EXPERIMENTAL_WEIGHTS[k] for k in sub_scores)
    weighted_score = sum(
        sub_scores[k] * (EXPERIMENTAL_WEIGHTS[k] / active_weight_sum)
        for k in sub_scores
    )
    final_score = round(_clamp(weighted_score), 2)
    severity = _classify_severity(final_score)

    driver_labels = {
        "rainfall": "Seasonal rainfall deficit (CHIRPS v3)",
        "ndvi": "Vegetation greenness stress (Sentinel-2 NDVI)",
        "lst": "Elevated satellite-observed land surface temperature (Landsat 8/9)",
    }
    max_sub_score = max(sub_scores.values()) if sub_scores else 0.0
    if max_sub_score <= 0.0:
        primary_driver = "None (conditions near or more favorable than seasonal baseline)"
    else:
        primary_driver_key = max(sub_scores, key=lambda k: sub_scores[k])
        primary_driver = driver_labels[primary_driver_key]

    alerts, actions = _build_alerts_and_actions(
        "Assessed", severity, anomalies, current_summary, baseline_summary
    )

    return {
        "county": county,
        "start_date": start_day.isoformat(),
        "end_date": end_day.isoformat(),
        "status": "Assessed",
        "drought_score": final_score,
        "severity": severity,
        "primary_driver": primary_driver,
        "current_observations": current_summary,
        "historical_baseline": baseline_summary,
        "anomalies": anomalies,
        "sub_scores": {k: round(v, 2) for k, v in sub_scores.items()},
        "data_confidence": _assess_drought_confidence(
            sub_scores,
            current_summary.get("s2_scenes"),
            current_summary.get("landsat_scenes"),
            current_summary.get("chirps_observations"),
        ),
        "working_weights_used": {
            k: round(EXPERIMENTAL_WEIGHTS[k] / active_weight_sum, 3)
            for k in sub_scores
        },
        "alerts": alerts,
        "recommended_actions": actions,
        "missing_indicators": [k for k in ("rainfall", "ndvi", "lst") if k not in sub_scores],
        "data_transparency": {
            "datasets": {
                "rainfall": "UCSB-CHC/CHIRPS/V3/DAILY_SAT",
                "ndvi": "COPERNICUS/S2_SR_HARMONIZED",
                "lst": ["LANDSAT/LC08/C02/T1_L2", "LANDSAT/LC09/C02/T1_L2"],
            },
            "scales_meters": {"rainfall": 5566, "ndvi": 100, "lst": 100},
            "baseline_years_requested": baseline_years,
            "baseline_start": baseline_start,
            "baseline_end": baseline_end,
            "min_baseline_years_required": min_baseline_years,
            "coverage": {
                "chirps_observations": current["chirps_observations"],
                "expected_chirps_days": expected_chirps_days,
                "chirps_coverage_pct": chirps_coverage_pct,
                "s2_scenes": current["s2_scenes"],
                "landsat_scenes": current["landsat_scenes"],
            },
            "validation_status": "screening_baseline_comparison",
            "limitations": [
                "Satellite LST measures surface skin temperature, not near-surface air temperature.",
                "Standardized rainfall anomaly (rainfall_spi_z) requires at least 3 historical baseline years with non-zero variance.",
            ],
            "provenance": {
                "sources": {
                    "rainfall": "UCSB-CHC/CHIRPS/V3/DAILY_SAT",
                    "ndvi": "COPERNICUS/S2_SR_HARMONIZED",
                    "lst": ["LANDSAT/LC08/C02/T1_L2", "LANDSAT/LC09/C02/T1_L2"],
                },
                "window": {"start_date": start_day.isoformat(), "end_date": end_day.isoformat(), "clamped_to": chirps_clamped_to},
                "resolutions_m": {"rainfall": 5566, "ndvi": 100, "lst": 100},
                "observations": {
                    "chirps": current["chirps_observations"],
                    "s2_scenes": current["s2_scenes"],
                    "landsat_scenes": current["landsat_scenes"],
                },
                "coverage": {"chirps_pct": chirps_coverage_pct, "expected_chirps_days": expected_chirps_days},
                "limitations": [
                    "Satellite LST measures surface skin temperature, not near-surface air temperature.",
                    "Standardized rainfall anomaly (rainfall_spi_z) requires at least 3 historical baseline years with non-zero variance.",
                ],
            },
        },
        "methodology_note": (
            "Experimental working model comparing current observations against "
            "county-specific historical seasonal baselines. Land surface temperature "
            "is satellite-observed and not air temperature."
        ),
        "chirps_clamped_to": chirps_clamped_to,
            "assessed_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def assess_multiple_counties_drought(
    counties,
    start_date,
    end_date,
    baseline_years=5,
    min_baseline_years=3,
    progress_callback=None,
):
    """
    Assess drought conditions across a list of Kenyan counties and summarize
    severity distribution and priority counties.
    """
    results = []
    total = len(counties)

    start_day = date.fromisoformat(str(start_date)[:10])
    end_day = date.fromisoformat(str(end_date)[:10])
    baseline_windows = _build_baseline_windows(
        start_day, end_day, baseline_years=baseline_years
    )

    batch_cur_obs = {}
    batch_base_obs = {}
    if total >= 2:
        batch_cur_obs = _batch_window_indicators_all_counties(
            start_day.isoformat(), end_day.isoformat()
        )
        for b_start, b_end in baseline_windows:
            b_obs_map = _batch_window_indicators_all_counties(b_start, b_end)
            if b_obs_map:
                batch_base_obs[(b_start, b_end)] = b_obs_map

    for idx, county in enumerate(counties, start=1):
        if progress_callback:
            progress_callback(idx, total, county)
        try:
            cur_obs = batch_cur_obs.get(county) if isinstance(batch_cur_obs, dict) else None
            base_obs = {
                win: cmap[county]
                for win, cmap in batch_base_obs.items()
                if isinstance(cmap, dict) and county in cmap
            }
            res = assess_county_drought(
                county=county,
                start_date=start_date,
                end_date=end_date,
                baseline_years=baseline_years,
                min_baseline_years=min_baseline_years,
                _prefetched_current_obs=cur_obs,
                _prefetched_baseline_obs=base_obs,
            )
        except Exception as err:
            res = {
                "county": county,
                "start_date": str(start_date)[:10],
                "end_date": str(end_date)[:10],
                "status": "Insufficient Data",
                "drought_score": None,
                "severity": "Insufficient Data",
                "primary_driver": f"Assessment unavailable: {err}",
                "current_observations": {},
                "historical_baseline": {},
                "anomalies": {},
                "sub_scores": {},
                "alerts": [f"County assessment could not be completed: {err}"],
                "recommended_actions": ["Retry assessment or inspect county observations individually."],
                "methodology_note": "Experimental working model.",
                "assessed_at_utc": datetime.now(timezone.utc).isoformat(),
            }
        results.append(res)

    distribution = {
        "Low": 0,
        "Moderate": 0,
        "High": 0,
        "Extreme": 0,
        "Insufficient Data": 0,
    }
    valid_scores = []

    for item in results:
        sev = item.get("severity", "Insufficient Data")
        distribution[sev] = distribution.get(sev, 0) + 1
        if item.get("status") == "Assessed" and item.get("drought_score") is not None:
            valid_scores.append(item["drought_score"])

    assessed_sorted = sorted(
        [r for r in results if r.get("status") == "Assessed" and r.get("drought_score") is not None],
        key=lambda r: r["drought_score"],
        reverse=True,
    )

    mean_score = round(sum(valid_scores) / len(valid_scores), 2) if valid_scores else None
    overall_severity = _classify_severity(mean_score) if mean_score is not None else "Insufficient Data"

    top_clamped = next(
        (r.get("chirps_clamped_to") for r in results if isinstance(r, dict) and r.get("chirps_clamped_to")),
        None,
    )
    return {
        "start_date": str(start_date)[:10],
        "end_date": top_clamped or str(end_date)[:10],
        "chirps_clamped_to": top_clamped,
        "baseline_years": baseline_years,
        "counties_requested": total,
        "counties_assessed": len(valid_scores),
        "counties_insufficient": distribution["Insufficient Data"],
        "overall_mean_score": mean_score,
        "overall_severity": overall_severity,
        "severity_distribution": distribution,
        "priority_counties": assessed_sorted[:5],
        "county_results": results,
    }


# === SUBCOUNTY_DROUGHT_DRILLDOWN ===
def assess_subcounty_drought(
    county,
    sub_county,
    start_date,
    end_date,
    baseline_years=5,
    min_baseline_years=3,
):
    """
    Assess drought conditions for a single sub-county (GAUL2) within a Kenyan
    county relative to that sub-county's own historical seasonal baseline.
    """
    start_day = date.fromisoformat(str(start_date)[:10])
    end_day = date.fromisoformat(str(end_date)[:10])
    if start_day >= end_day:
        raise ValueError("end_date must be later than start_date.")

    geometry = get_study_area_geometry(county=county, sub_county=sub_county)
    scope_tag = f"{county}__{sub_county}"
    current = _compute_window_indicators(
        geometry, start_day.isoformat(), end_day.isoformat(), scope_label=scope_tag
    )

    baseline_windows = _build_baseline_windows(
        start_day, end_day, baseline_years=baseline_years
    )
    hist_rain, hist_ndvi, hist_lst = [], [], []

    for b_start, b_end in baseline_windows:
        obs = _compute_window_indicators(geometry, b_start, b_end, scope_label=scope_tag)
        if obs["rainfall_mm"] is not None:
            hist_rain.append(obs["rainfall_mm"])
        if obs["ndvi"] is not None:
            hist_ndvi.append(obs["ndvi"])
        if obs["lst_celsius"] is not None:
            hist_lst.append(obs["lst_celsius"])

    baseline_rain = (
        sum(hist_rain) / len(hist_rain)
        if len(hist_rain) >= min_baseline_years
        else None
    )
    baseline_ndvi = (
        sum(hist_ndvi) / len(hist_ndvi)
        if len(hist_ndvi) >= min_baseline_years
        else None
    )
    baseline_lst = (
        sum(hist_lst) / len(hist_lst)
        if len(hist_lst) >= min_baseline_years
        else None
    )

    sub_scores = {}
    anomalies = {
        "rainfall_pct_anomaly": None,
        "ndvi_anomaly": None,
        "lst_anomaly_celsius": None,
    }

    if current["rainfall_mm"] is not None and baseline_rain and baseline_rain > 0:
        rain_pct = ((current["rainfall_mm"] - baseline_rain) / baseline_rain) * 100.0
        anomalies["rainfall_pct_anomaly"] = round(rain_pct, 2)
        sub_scores["rainfall"] = _clamp((-rain_pct / 60.0) * 100.0)

    if current["ndvi"] is not None and baseline_ndvi is not None:
        ndvi_diff = current["ndvi"] - baseline_ndvi
        anomalies["ndvi_anomaly"] = round(ndvi_diff, 4)
        sub_scores["ndvi"] = _clamp((-ndvi_diff / 0.20) * 100.0)

    if current["lst_celsius"] is not None and baseline_lst is not None:
        lst_diff = current["lst_celsius"] - baseline_lst
        anomalies["lst_anomaly_celsius"] = round(lst_diff, 2)
        sub_scores["lst"] = _clamp((lst_diff / 5.0) * 100.0)

    has_sufficient_data = (
        "rainfall" in sub_scores and len(sub_scores) >= 2
    )

    baseline_summary = {
        "baseline_years_requested": baseline_years,
        "rainfall_mm": round(baseline_rain, 2) if baseline_rain is not None else None,
        "rainfall_valid_years": len(hist_rain),
        "ndvi": round(baseline_ndvi, 4) if baseline_ndvi is not None else None,
        "ndvi_valid_years": len(hist_ndvi),
        "lst_celsius": round(baseline_lst, 2) if baseline_lst is not None else None,
        "lst_valid_years": len(hist_lst),
    }

    current_summary = {
        "rainfall_mm": round(current["rainfall_mm"], 2) if current["rainfall_mm"] is not None else None,
        "chirps_observations": current["chirps_observations"],
        "ndvi": round(current["ndvi"], 4) if current["ndvi"] is not None else None,
        "s2_scenes": current["s2_scenes"],
        "lst_celsius": round(current["lst_celsius"], 2) if current["lst_celsius"] is not None else None,
        "landsat_scenes": current["landsat_scenes"],
    }

    if not has_sufficient_data:
        alerts, actions = _build_alerts_and_actions(
            "Insufficient Data", "Insufficient Data", anomalies, current_summary, baseline_summary
        )
        return {
            "county": county,
            "sub_county": sub_county,
            "start_date": start_day.isoformat(),
            "end_date": end_day.isoformat(),
            "status": "Insufficient Data",
            "drought_score": None,
            "severity": "Insufficient Data",
            "primary_driver": "Insufficient valid observations",
            "current_observations": current_summary,
            "historical_baseline": baseline_summary,
            "anomalies": anomalies,
            "sub_scores": {k: round(v, 2) for k, v in sub_scores.items()},
            "alerts": alerts,
            "recommended_actions": actions,
            "methodology_note": (
                "Experimental working sub-county model. Missing observations are never "
                "zero-padded; LST is satellite-observed surface temperature, not air temperature."
            ),
            "assessed_at_utc": datetime.now(timezone.utc).isoformat(),
        }

    active_weight_sum = sum(EXPERIMENTAL_WEIGHTS[k] for k in sub_scores)
    weighted_score = sum(
        sub_scores[k] * (EXPERIMENTAL_WEIGHTS[k] / active_weight_sum)
        for k in sub_scores
    )
    final_score = round(_clamp(weighted_score), 2)
    severity = _classify_severity(final_score)

    driver_labels = {
        "rainfall": "Seasonal rainfall deficit (CHIRPS v3)",
        "ndvi": "Vegetation greenness stress (Sentinel-2 NDVI)",
        "lst": "Elevated satellite-observed land surface temperature (Landsat 8/9)",
    }
    max_sub_score = max(sub_scores.values()) if sub_scores else 0.0
    if max_sub_score <= 0.0:
        primary_driver = "None (conditions near or more favorable than seasonal baseline)"
    else:
        primary_driver_key = max(sub_scores, key=lambda k: sub_scores[k])
        primary_driver = driver_labels[primary_driver_key]

    alerts, actions = _build_alerts_and_actions(
        "Assessed", severity, anomalies, current_summary, baseline_summary
    )

    return {
        "county": county,
        "sub_county": sub_county,
        "start_date": start_day.isoformat(),
        "end_date": end_day.isoformat(),
        "status": "Assessed",
        "drought_score": final_score,
        "severity": severity,
        "primary_driver": primary_driver,
        "current_observations": current_summary,
        "historical_baseline": baseline_summary,
        "anomalies": anomalies,
        "sub_scores": {k: round(v, 2) for k, v in sub_scores.items()},
        "working_weights_used": {
            k: round(EXPERIMENTAL_WEIGHTS[k] / active_weight_sum, 3)
            for k in sub_scores
        },
        "alerts": alerts,
        "recommended_actions": actions,
        "methodology_note": (
            "Experimental working sub-county model comparing current observations against "
            "sub-county historical seasonal baselines. Land surface temperature is "
            "satellite-observed and not air temperature."
        ),
        "assessed_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def assess_county_subcounties_drought(
    county,
    sub_counties,
    start_date,
    end_date,
    baseline_years=5,
    min_baseline_years=3,
    progress_callback=None,
    exclude_waterbodies=True,
):
    """
    Scan all (or selected) sub-counties within a Kenyan county to pinpoint
    localized drought hotspots. Accepts a list of names, an ee.FeatureCollection,
    or None (fetches ADM2 sub-counties for the county).
    """
    results = []
    if sub_counties is None:
        from gee_engine import get_kenya_subcounties
        names = (
            get_kenya_subcounties(county)
            .aggregate_array("GAUL2_NAME")
            .distinct()
            .getInfo()
        ) or []
    elif hasattr(sub_counties, "aggregate_array"):
        names = (
            sub_counties.aggregate_array("GAUL2_NAME")
            .distinct()
            .getInfo()
        ) or []
    else:
        names = list(sub_counties)

    if exclude_waterbodies:
        names = [n for n in names if str(n).strip().lower() != "waterbody"]

    total = len(names)
    for idx, sc in enumerate(names, start=1):
        if progress_callback:
            progress_callback(idx, total, sc)
        try:
            res = assess_subcounty_drought(
                county=county,
                sub_county=sc,
                start_date=start_date,
                end_date=end_date,
                baseline_years=baseline_years,
                min_baseline_years=min_baseline_years,
            )
        except Exception as err:
            res = {
                "county": county,
                "sub_county": sc,
                "start_date": str(start_date)[:10],
                "end_date": str(end_date)[:10],
                "status": "Insufficient Data",
                "drought_score": None,
                "severity": "Insufficient Data",
                "primary_driver": f"Assessment unavailable: {err}",
                "current_observations": {},
                "historical_baseline": {},
                "anomalies": {},
                "sub_scores": {},
                "alerts": [f"Sub-county assessment could not be completed: {err}"],
                "recommended_actions": ["Retry sub-county assessment or check boundary coverage."],
                "methodology_note": "Experimental working sub-county model.",
                "assessed_at_utc": datetime.now(timezone.utc).isoformat(),
            }
        results.append(res)

    assessed_sorted = sorted(
        [r for r in results if r.get("status") == "Assessed" and r.get("drought_score") is not None],
        key=lambda r: r["drought_score"],
        reverse=True,
    )
    return {
        "county": county,
        "start_date": str(start_date)[:10],
        "end_date": str(end_date)[:10],
        "baseline_years": baseline_years,
        "subcounties_requested": total,
        "subcounties_assessed": len(assessed_sorted),
        "subcounties_insufficient": total - len(assessed_sorted),
        "hotspot_subcounties": assessed_sorted[:5],
        "subcounty_results": results,
    }

