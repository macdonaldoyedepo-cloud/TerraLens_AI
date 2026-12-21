"""Multi-hazard hotspot intelligence for TerraLens AI (v2.1 Step 2).

Combines drought and flood assessments across counties, sub-counties, and wards
while keeping individual hazard scores, severities, and "Insufficient Data"
states explicit so single-hazard risks are never averaged away.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any


HIGH_SEVERITY_THRESHOLD = 55.0
MODERATE_SEVERITY_THRESHOLD = 30.0


def _clean_score(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if num != num or num in (float("inf"), float("-inf")):
        return None
    return round(max(0.0, min(100.0, num)), 2)


def _extract_hazard_side(record: dict[str, Any], prefix: str) -> dict[str, Any]:
    """Extract normalized drought or flood fields from a location dictionary."""
    raw_score = record.get(f"{prefix}_score")
    if raw_score is None and isinstance(record.get(prefix), dict):
        raw_score = record[prefix].get(f"{prefix}_score") or record[prefix].get("score")

    score = _clean_score(raw_score)
    raw_status = record.get(f"{prefix}_status")
    if raw_status is None and isinstance(record.get(prefix), dict):
        raw_status = record[prefix].get("status")

    raw_sev = record.get(f"{prefix}_severity")
    if raw_sev is None and isinstance(record.get(prefix), dict):
        raw_sev = record[prefix].get("severity")

    if score is None or str(raw_status or "").strip() == "Insufficient Data":
        return {
            "score": None,
            "severity": "Insufficient Data",
            "status": "Insufficient Data",
            "driver": record.get(f"{prefix}_primary_driver") or "Insufficient valid observations",
        }

    severity = str(raw_sev).strip() if raw_sev else (
        "Extreme" if score >= 75.0
        else "High" if score >= HIGH_SEVERITY_THRESHOLD
        else "Moderate" if score >= MODERATE_SEVERITY_THRESHOLD
        else "Low"
    )
    driver = (
        record.get(f"{prefix}_primary_driver")
        or record.get("primary_driver")
        or f"{prefix.capitalize()} indicator signal ({score}/100)"
    )
    return {
        "score": score,
        "severity": severity,
        "status": "Assessed",
        "driver": driver,
    }


def classify_location_hotspot(
    location_name: str,
    drought_record: dict[str, Any] | None = None,
    flood_record: dict[str, Any] | None = None,
    *,
    admin_level: str = "county",
    county: str | None = None,
    sub_county: str | None = None,
    ward: str | None = None,
) -> dict[str, Any]:
    """Evaluate a single location across drought and flood without collapsing scores."""
    d_src = drought_record or {}
    f_src = flood_record or {}

    d = _extract_hazard_side(d_src, "drought")
    f = _extract_hazard_side(f_src, "flood")

    d_score = d["score"]
    f_score = f["score"]
    both_assessed = (d_score is not None) and (f_score is not None)

    missing_hazards: list[str] = []
    if d_score is None:
        missing_hazards.append("Drought")
    if f_score is None:
        missing_hazards.append("Flood")

    d_high = d_score is not None and d_score >= HIGH_SEVERITY_THRESHOLD
    f_high = f_score is not None and f_score >= HIGH_SEVERITY_THRESHOLD
    d_mod = d_score is not None and d_score >= MODERATE_SEVERITY_THRESHOLD
    f_mod = f_score is not None and f_score >= MODERATE_SEVERITY_THRESHOLD

    if both_assessed and d_high and f_high:
        regime = "Compound Hotspot"
        overlap_status = "High/Extreme Overlap"
        is_compound_high = True
        min_overlap_score = round(min(d_score, f_score), 2)
    elif both_assessed and d_mod and f_mod:
        regime = "Compound Watch"
        overlap_status = "Moderate+ Overlap"
        is_compound_high = False
        min_overlap_score = round(min(d_score, f_score), 2)
    elif d_high and (not f_high):
        regime = "Drought-Dominant"
        overlap_status = "Single-Hazard (Drought)"
        is_compound_high = False
        min_overlap_score = round(min(d_score, f_score or 0.0), 2)
    elif f_high and (not d_high):
        regime = "Flood-Dominant"
        overlap_status = "Single-Hazard (Flood)"
        is_compound_high = False
        min_overlap_score = round(min(d_score or 0.0, f_score), 2)
    elif both_assessed and (d_score >= f_score) and d_mod:
        regime = "Drought-Dominant"
        overlap_status = "Drought Leading"
        is_compound_high = False
        min_overlap_score = round(min(d_score, f_score), 2)
    elif both_assessed and (f_score > d_score) and f_mod:
        regime = "Flood-Dominant"
        overlap_status = "Flood Leading"
        is_compound_high = False
        min_overlap_score = round(min(d_score, f_score), 2)
    elif both_assessed:
        regime = "Low / Baseline"
        overlap_status = "No Elevated Overlap"
        is_compound_high = False
        min_overlap_score = round(min(d_score, f_score), 2)
    else:
        regime = "Partial / Insufficient Data"
        overlap_status = f"Missing: {', '.join(missing_hazards)}"
        is_compound_high = False
        min_overlap_score = 0.0

    assessed_scores = [s for s in (d_score, f_score) if s is not None]
    peak_score = round(max(assessed_scores), 2) if assessed_scores else None
    score_spread = round(abs(d_score - f_score), 2) if both_assessed else None

    if both_assessed:
        if d_high and f_high:
            primary_signal = f"Dual high stress ? Drought {d_score}/100 & Flood {f_score}/100"
        elif d_score >= f_score:
            primary_signal = f"Drought {d_score}/100 ({d['severity']}) vs Flood {f_score}/100 ({f['severity']})"
        else:
            primary_signal = f"Flood {f_score}/100 ({f['severity']}) vs Drought {d_score}/100 ({d['severity']})"
    elif d_score is not None:
        primary_signal = f"Drought {d_score}/100 ({d['severity']}); Flood Insufficient Data"
    elif f_score is not None:
        primary_signal = f"Flood {f_score}/100 ({f['severity']}); Drought Insufficient Data"
    else:
        primary_signal = "Insufficient Data for both Drought and Flood"

    return {
        "location_name": location_name,
        "admin_level": admin_level,
        "county": county or d_src.get("county") or f_src.get("county"),
        "sub_county": sub_county or d_src.get("sub_county") or f_src.get("sub_county"),
        "ward": ward or d_src.get("ward") or f_src.get("ward"),
        "hotspot_regime": regime,
        "overlap_status": overlap_status,
        "is_compound_high": is_compound_high,
        "drought_score": d_score,
        "drought_severity": d["severity"],
        "drought_status": d["status"],
        "drought_driver": d["driver"],
        "flood_score": f_score,
        "flood_severity": f["severity"],
        "flood_status": f["status"],
        "flood_driver": f["driver"],
        "peak_hazard_score": peak_score,
        "overlap_floor_score": min_overlap_score,
        "hazard_spread": score_spread,
        "missing_hazards": missing_hazards,
        "primary_signal": primary_signal,
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def _priority_sort_key(item: dict[str, Any]) -> tuple[Any, ...]:
    """Rank compound high hotspots first, then peak severity and overlap floor."""
    has_any = item.get("peak_hazard_score") is not None
    return (
        1 if has_any else 0,
        1 if item.get("is_compound_high") else 0,
        item.get("peak_hazard_score") if item.get("peak_hazard_score") is not None else -1.0,
        item.get("overlap_floor_score") if item.get("overlap_floor_score") is not None else -1.0,
        item.get("location_name") or "",
    )


def rank_multi_hazard_hotspots(
    drought_rows: list[dict[str, Any]] | None,
    flood_rows: list[dict[str, Any]] | None,
    *,
    admin_level: str = "county",
    name_keys: tuple[str, ...] = ("ward", "sub_county", "county", "study_area", "name"),
) -> dict[str, Any]:
    """Align drought and flood rows by location and rank multi-hazard hotspots."""
    d_list = drought_rows or []
    f_list = flood_rows or []

    def _loc_name(row: dict[str, Any]) -> str:
        for k in name_keys:
            val = row.get(k)
            if val:
                return str(val).strip()
        return "Unknown Location"

    d_map: dict[str, dict[str, Any]] = {}
    for row in d_list:
        if isinstance(row, dict):
            key = _loc_name(row).lower()
            d_map[key] = row

    f_map: dict[str, dict[str, Any]] = {}
    for row in f_list:
        if isinstance(row, dict):
            key = _loc_name(row).lower()
            f_map[key] = row

    all_keys: list[str] = []
    seen: set[str] = set()
    for k in list(d_map.keys()) + list(f_map.keys()):
        if k not in seen:
            seen.add(k)
            all_keys.append(k)

    hotspots: list[dict[str, Any]] = []
    for k in all_keys:
        d_row = d_map.get(k)
        f_row = f_map.get(k)
        display_name = (
            _loc_name(d_row) if isinstance(d_row, dict)
            else _loc_name(f_row) if isinstance(f_row, dict)
            else k
        )
        county_val = (
            (d_row or {}).get("county")
            or (f_row or {}).get("county")
            or (display_name if admin_level == "county" else None)
        )
        sub_val = (
            (d_row or {}).get("sub_county")
            or (f_row or {}).get("sub_county")
            or (display_name if admin_level == "sub_county" else None)
        )
        ward_val = (
            (d_row or {}).get("ward")
            or (f_row or {}).get("ward")
            or (display_name if admin_level == "ward" else None)
        )
        hotspots.append(
            classify_location_hotspot(
                display_name,
                d_row,
                f_row,
                admin_level=admin_level,
                county=county_val,
                sub_county=sub_val,
                ward=ward_val,
            )
        )

    ranked = sorted(hotspots, key=_priority_sort_key, reverse=True)
    for rank_idx, entry in enumerate(ranked, start=1):
        entry["priority_rank"] = rank_idx

    regime_counts: dict[str, int] = {
        "Compound Hotspot": 0,
        "Compound Watch": 0,
        "Drought-Dominant": 0,
        "Flood-Dominant": 0,
        "Low / Baseline": 0,
        "Partial / Insufficient Data": 0,
    }
    for entry in ranked:
        reg = entry.get("hotspot_regime", "Partial / Insufficient Data")
        regime_counts[reg] = regime_counts.get(reg, 0) + 1

    return {
        "admin_level": admin_level,
        "locations_evaluated": len(ranked),
        "compound_hotspots_count": regime_counts["Compound Hotspot"],
        "compound_watch_count": regime_counts["Compound Watch"],
        "drought_dominant_count": regime_counts["Drought-Dominant"],
        "flood_dominant_count": regime_counts["Flood-Dominant"],
        "insufficient_data_count": regime_counts["Partial / Insufficient Data"],
        "regime_counts": regime_counts,
        "top_hotspots": ranked[:10],
        "ranked_locations": ranked,
        "provenance": {
            "upstream_engines": ["drought_engine.py", "flood_engine.py"],
            "ward_boundary_source": "kenya_wards.geojson",
            "ranking_order": ["is_compound_high", "peak_hazard_score", "overlap_floor_score", "location_name"],
            "limitations": [
                "Composite hotspot regimes reflect relative screening scores, not calibrated multi-hazard return periods.",
                "Partial or missing hazard inputs are preserved as Insufficient Data rather than zero-padded.",
            ],
        },
    }


def load_wards_geojson(geojson_path: str | Path = "kenya_wards.geojson") -> list[dict[str, Any]]:
    """Extract ward feature metadata (ward, sub-county, county) from kenya_wards.geojson."""
    p = Path(geojson_path)
    if not p.exists():
        return []
    payload = json.loads(p.read_text(encoding="utf-8-sig"))
    features = payload.get("features") if isinstance(payload, dict) else []
    records: list[dict[str, Any]] = []
    for feat in features or []:
        if not isinstance(feat, dict):
            continue
        props = feat.get("properties") or {}
        ward = (
            props.get("ward")
            or props.get("WARD")
            or props.get("adm3_en")
            or props.get("name")
        )
        sub_county = (
            props.get("sub_county")
            or props.get("subcounty")
            or props.get("SUB_COUNTY")
            or props.get("adm2_en")
        )
        county = (
            props.get("county")
            or props.get("COUNTY")
            or props.get("adm1_en")
        )
        if ward:
            records.append({
                "ward": str(ward).strip().title(),
                "sub_county": str(sub_county).strip().title() if sub_county else None,
                "county": "-".join(part.title() for part in str(county).strip().split("-")) if county else None,
            })
    return records
