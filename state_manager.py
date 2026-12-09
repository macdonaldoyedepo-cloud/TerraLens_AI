"""Centralized session state schema for TerraLens AI."""

from __future__ import annotations

import streamlit as st

DEFAULT_SESSION_STATE: dict[str, object] = {
    "selected_project_id": None,
    "terralens_projects": [],
    "rain_contrast_comparison_rows": [],
    "county_rainfall_results": None,
    "drought_results": None,
    "flood_results": None,
    "subcounty_drought_results": None,
    "subcounty_flood_results": None,
    "environmental_results": None,
    "infrastructure_assets": None,
    "exposure_results": None,
    "hotspot_results": None,
}


def init_session_state() -> None:
    """Initialize missing session state keys in one predictable place."""
    for key, default_val in DEFAULT_SESSION_STATE.items():
        if key not in st.session_state:
            st.session_state[key] = list(default_val) if isinstance(default_val, list) else default_val
