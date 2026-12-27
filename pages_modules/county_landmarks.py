"""Reference landmarks and optional cached OSM lookup for TerraLens AI."""

from __future__ import annotations

from typing import Any

# Curated reference landmarks: (name, category, lat, lon)
REFERENCE_LANDMARKS_BY_COUNTY: dict[str, list[tuple[str, str, float, float]]] = {
    "Nairobi": [
        ("KICC / CBD", "Major Buildings", -1.2884, 36.8233),
        ("Harambee House", "Admin Offices", -1.2921, 36.8219),
        ("Central Police Station", "Police Stations", -1.2833, 36.8219),
        ("Uhuru Highway", "Major Roads", -1.2906, 36.8172),
    ],
    "Mombasa": [
        ("Fort Jesus", "Major Buildings", -4.0619, 39.6768),
        ("Mombasa County Headquarters", "Admin Offices", -4.0547, 39.6636),
        ("Urban Police Station", "Police Stations", -4.0585, 39.6692),
        ("Moi Avenue / Nyali Bridge Corridor", "Major Roads", -4.0480, 39.6720),
    ],
    "Kisumu": [
        ("Kisumu Impala / CBD Hub", "Major Buildings", -0.0917, 34.7680),
        ("Prosperity House (County HQ)", "Admin Offices", -0.1022, 34.7617),
        ("Kisumu Central Police Station", "Police Stations", -0.0958, 34.7565),
        ("Achieng Oneko / Busia Road", "Major Roads", -0.0880, 34.7490),
    ],
    "Nakuru": [
        ("Nyayo Gardens / CBD", "Major Buildings", -0.3031, 36.0800),
        ("Nakuru County Headquarters", "Admin Offices", -0.2827, 36.0660),
        ("Nakuru Central Police Station", "Police Stations", -0.2852, 36.0715),
        ("A104 Northern Bypass Corridor", "Major Roads", -0.2750, 36.0780),
    ],
    "Kiambu": [
        ("Thika Road Mall / Town Hub", "Major Buildings", -1.1714, 36.8356),
        ("Kiambu County Headquarters", "Admin Offices", -1.1748, 36.8304),
        ("Kiambu Police Station", "Police Stations", -1.1719, 36.8289),
        ("Kiambu–Ruaka Link Road", "Major Roads", -1.2050, 36.7850),
    ],
    "Uasin Gishu": [
        ("Eldoret CBD / Zion Mall Area", "Major Buildings", 0.5143, 35.2698),
        ("Uasin Gishu County Offices", "Admin Offices", 0.5204, 35.2690),
        ("Eldoret Central Police Station", "Police Stations", 0.5180, 35.2745),
        ("Uganda Road (A104) Corridor", "Major Roads", 0.5165, 35.2640),
    ],
}


def get_county_landmarks(county: str | None) -> list[dict[str, Any]]:
    """Return normalized landmark records for a county, or [] if unmapped."""
    if not county or county == "All Kenya":
        return []
    rows = REFERENCE_LANDMARKS_BY_COUNTY.get(county, [])
    return [
        {
            "county": county,
            "name": name,
            "category": category,
            "lat": lat,
            "lon": lon,
            "source": "curated",
        }
        for name, category, lat, lon in rows
    ]


def fetch_osm_landmarks_cached(
    county: str,
    south: float,
    west: float,
    north: float,
    east: float,
    timeout_s: int = 12,
) -> list[dict[str, Any]]:
    """Optional cached Overpass lookup; falls back to curated landmarks on error."""
    import json
    import urllib.parse
    import urllib.request
    import streamlit as st

    @st.cache_data(ttl=86400, show_spinner=False)
    def _query(bbox_key: str, s: float, w: float, n: float, e: float, tout: int) -> list[dict[str, Any]]:
        query = f"""
        [out:json][timeout:{tout}];
        (
          node["amenity"="police"]({s},{w},{n},{e});
          node["office"="government"]({s},{w},{n},{e});
          node["building"="civic"]({s},{w},{n},{e});
        );
        out center 40;
        """
        req = urllib.request.Request(
            "https://overpass-api.de/api/interpreter",
            data=urllib.parse.urlencode({"data": query}).encode("utf-8"),
            headers={"User-Agent": "TerraLens-AI/2.4"},
        )
        try:
            with urllib.request.urlopen(req, timeout=tout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except Exception:
            return []

        results: list[dict[str, Any]] = []
        for el in payload.get("elements", []):
            tags = el.get("tags", {})
            name = tags.get("name")
            lat = el.get("lat") or el.get("center", {}).get("lat")
            lon = el.get("lon") or el.get("center", {}).get("lon")
            if not (name and lat is not None and lon is not None):
                continue
            if tags.get("amenity") == "police":
                category = "Police Stations"
            elif tags.get("office") == "government":
                category = "Admin Offices"
            else:
                category = "Major Buildings"
            results.append(
                {
                    "county": county,
                    "name": name,
                    "category": category,
                    "lat": float(lat),
                    "lon": float(lon),
                    "source": "osm_overpass",
                }
            )
        return results

    bbox_key = f"{south:.3f},{west:.3f},{north:.3f},{east:.3f}"
    osm_rows = _query(bbox_key, south, west, north, east, timeout_s)
    return osm_rows if osm_rows else get_county_landmarks(county)
