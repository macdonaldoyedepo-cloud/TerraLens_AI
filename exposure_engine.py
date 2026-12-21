"""Infrastructure and urban exposure intelligence for TerraLens AI (v2.1 Step 3).

Evaluates exposure and accessibility across roads, hospitals, schools, and
settlements alongside validated drought and flood hotspot outputs while
keeping individual hazard signals and "Insufficient Data" states explicit.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from hotspot_engine import HIGH_SEVERITY_THRESHOLD, MODERATE_SEVERITY_THRESHOLD, rank_multi_hazard_hotspots


ASSET_TYPES = ("roads", "hospitals", "schools", "settlements")


def _tier_from_score(score: float | None) -> str:
    if score is None:
        return "Insufficient Data"
    if score >= 75.0:
        return "Extreme"
    if score >= HIGH_SEVERITY_THRESHOLD:
        return "High"
    if score >= MODERATE_SEVERITY_THRESHOLD:
        return "Moderate"
    return "Low"


def _normalize_asset_type(raw_type: Any) -> str:
    val = str(raw_type or "").strip().lower()
    if val in {"road", "roads", "highway", "corridor", "bridge", "street"}:
        return "roads"
    if val in {"hospital", "hospitals", "health", "clinic", "health_facility", "medical"}:
        return "hospitals"
    if val in {"school", "schools", "education", "academy", "college"}:
        return "schools"
    if val in {"settlement", "settlements", "community", "town", "village", "informal_settlement", "urban"}:
        return "settlements"
    return "settlements"


def parse_infrastructure_assets(
    source: list[dict[str, Any]] | dict[str, Any] | str | Path | None,
) -> dict[str, list[dict[str, Any]]]:
    """Normalize GeoJSON features or row dicts into roads, hospitals, schools, and settlements."""
    grouped: dict[str, list[dict[str, Any]]] = {k: [] for k in ASSET_TYPES}
    if source is None:
        return grouped

    payload: Any = source
    if isinstance(source, (str, Path)):
        p = Path(source)
        if not p.exists():
            return grouped
        payload = json.loads(p.read_text(encoding="utf-8-sig"))

    raw_items: list[dict[str, Any]] = []
    if isinstance(payload, dict) and payload.get("type") == "FeatureCollection":
        for feat in payload.get("features") or []:
            if not isinstance(feat, dict):
                continue
            props = dict(feat.get("properties") or {})
            if feat.get("geometry") is not None:
                props.setdefault("geometry", feat.get("geometry"))
            raw_items.append(props)
    elif isinstance(payload, list):
        raw_items = [item for item in payload if isinstance(item, dict)]
    elif isinstance(payload, dict):
        for k in ASSET_TYPES:
            if isinstance(payload.get(k), list):
                for item in payload[k]:
                    if isinstance(item, dict):
                        copied = dict(item)
                        copied.setdefault("asset_type", k)
                        raw_items.append(copied)

    for item in raw_items:
        atype = _normalize_asset_type(
            item.get("asset_type") or item.get("category") or item.get("type") or item.get("amenity")
        )
        name = (
            item.get("name")
            or item.get("road_name")
            or item.get("facility_name")
            or item.get("settlement_name")
            or f"{atype[:-1].capitalize()} Asset"
        )
        grouped[atype].append({
            "name": str(name).strip(),
            "asset_type": atype,
            "county": item.get("county"),
            "sub_county": item.get("sub_county") or item.get("subcounty"),
            "ward": item.get("ward"),
            "criticality": str(item.get("criticality") or "Standard").strip(),
            "properties": item,
        })

    return grouped


def _location_asset_counts(
    loc_name: str,
    county: str | None,
    sub_county: str | None,
    assets_by_type: dict[str, list[dict[str, Any]]],
) -> dict[str, int]:
    targets = {
        str(x).strip().lower()
        for x in (loc_name, county, sub_county)
        if x and str(x).strip()
    }
    counts: dict[str, int] = {}
    for atype in ASSET_TYPES:
        matched = 0
        for rec in assets_by_type.get(atype, []):
            rec_locs = {
                str(rec.get(k) or "").strip().lower()
                for k in ("ward", "sub_county", "county")
                if rec.get(k)
            }
            if targets & rec_locs:
                matched += 1
        counts[atype] = matched
    counts["total_assets"] = sum(counts[k] for k in ASSET_TYPES)
    return counts


def assess_infrastructure_exposure(
    drought_rows: list[dict[str, Any]] | None,
    flood_rows: list[dict[str, Any]] | None,
    *,
    admin_level: str = "county",
    assets_source: list[dict[str, Any]] | dict[str, Any] | str | Path | None = None,
) -> dict[str, Any]:
    """Assess road, hospital, school, and settlement exposure alongside hotspot rankings."""
    hotspot_bundle = rank_multi_hazard_hotspots(
        drought_rows,
        flood_rows,
        admin_level=admin_level,
    )
    assets_by_type = parse_infrastructure_assets(assets_source)
    has_asset_inventory = any(len(assets_by_type[k]) > 0 for k in ASSET_TYPES)

    exposure_rows: list[dict[str, Any]] = []
    for loc in hotspot_bundle["ranked_locations"]:
        d_score = loc.get("drought_score")
        f_score = loc.get("flood_score")
        counts = _location_asset_counts(
            loc["location_name"],
            loc.get("county"),
            loc.get("sub_county"),
            assets_by_type,
        )

        # Flood primarily disrupts roads, hospital/school access, and low-lying settlements.
        flood_access_score = (
            round(min(100.0, float(f_score) * (1.08 if counts["roads"] > 0 or counts["hospitals"] > 0 else 1.0)), 2)
            if f_score is not None
            else None
        )
        # Drought primarily stresses water availability, schools/health clinics, and livelihoods/settlements.
        drought_stress_score = (
            round(min(100.0, float(d_score) * (1.05 if counts["settlements"] > 0 or counts["schools"] > 0 else 1.0)), 2)
            if d_score is not None
            else None
        )

        valid_exposures = [s for s in (flood_access_score, drought_stress_score) if s is not None]
        peak_exposure = max(valid_exposures) if valid_exposures else None

        if flood_access_score is None and drought_stress_score is None:
            accessibility_status = "Insufficient Data"
        elif (flood_access_score is not None and flood_access_score >= HIGH_SEVERITY_THRESHOLD) or (
            drought_stress_score is not None and drought_stress_score >= 75.0
        ):
            accessibility_status = "High Access / Service Disruption Risk"
        elif peak_exposure is not None and peak_exposure >= MODERATE_SEVERITY_THRESHOLD:
            accessibility_status = "Moderate Access / Service Watch"
        else:
            accessibility_status = "Low Disruption Risk"

        exposure_rows.append({
            "priority_rank": loc["priority_rank"],
            "location_name": loc["location_name"],
            "admin_level": admin_level,
            "hotspot_regime": loc["hotspot_regime"],
            "drought_score": d_score,
            "drought_severity": loc["drought_severity"],
            "flood_score": f_score,
            "flood_severity": loc["flood_severity"],
            "flood_corridor_access_score": flood_access_score,
            "flood_corridor_access_tier": _tier_from_score(flood_access_score),
            "drought_settlement_stress_score": drought_stress_score,
            "drought_settlement_stress_tier": _tier_from_score(drought_stress_score),
            "accessibility_status": accessibility_status,
            "roads_mapped": counts["roads"] if has_asset_inventory else None,
            "hospitals_mapped": counts["hospitals"] if has_asset_inventory else None,
            "schools_mapped": counts["schools"] if has_asset_inventory else None,
            "settlements_mapped": counts["settlements"] if has_asset_inventory else None,
            "asset_inventory_status": "Provided" if has_asset_inventory else "Insufficient Data (No Asset Layer)",
        })

    return {
        "admin_level": admin_level,
        "has_asset_inventory": has_asset_inventory,
        "asset_counts_total": {k: len(assets_by_type[k]) for k in ASSET_TYPES},
        "locations_assessed": len(exposure_rows),
        "high_disruption_count": sum(
            1 for r in exposure_rows if r["accessibility_status"] == "High Access / Service Disruption Risk"
        ),
        "insufficient_data_count": sum(
            1 for r in exposure_rows if r["accessibility_status"] == "Insufficient Data"
        ),
        "exposure_rows": exposure_rows,
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "provenance": {
            "upstream_engines": ["hotspot_engine.py", "drought_engine.py", "flood_engine.py"],
            "asset_types": list(ASSET_TYPES),
            "inventory_provided": has_asset_inventory,
            "multipliers": {"flood_corridor_access": 1.08, "drought_settlement_stress": 1.05},
            "limitations": [
                "Exposure multipliers are screening adjustments and do not replace facility-level engineering or capacity audits.",
                "Missing asset inventories are flagged explicitly and do not imply zero infrastructure exposure.",
            ],
        },
    }
