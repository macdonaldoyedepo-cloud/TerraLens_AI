"""Read-only status helpers for the TerraLens AI Research Intelligence Centre."""

from pathlib import Path
import json
from research.research_data import DEFAULT_REGISTRY, write_manifest


def load_manifest_summary(manifest_path: str | Path = "research/dataset_manifest.json") -> dict:
    path = Path(manifest_path)
    if not path.exists():
        write_manifest(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    datasets = data.get("datasets", [])
    status_counts: dict[str, int] = {}
    for item in datasets:
        status = str(item.get("status", "unknown"))
        status_counts[status] = status_counts.get(status, 0) + 1
    return {
        "project": data.get("project", "TerraLens AI"),
        "coverage": data.get("coverage", "All 47 Kenya counties"),
        "period": data.get("period", "2018-2025"),
        "dataset_count": len(datasets),
        "status_counts": status_counts,
        "registry_size": len(DEFAULT_REGISTRY),
    }


def load_panel_audit_summary(
    meta_path: str | Path = "research/data/kenya_county_panel_2018_2025_meta.json",
) -> dict:
    """Read-only summary of the latest GEE county panel audit sidecar."""
    path = Path(meta_path)
    if not path.exists():
        return {"available": False, "path": str(path)}
    payload = json.loads(path.read_text(encoding="utf-8"))
    audit = payload.get("audit", payload)
    return {
        "available": True,
        "path": str(path),
        "generated_at_utc": payload.get("generated_at_utc"),
        "temporal_window": payload.get("temporal_window"),
        "actual_rows": audit.get("actual_rows"),
        "unique_counties": audit.get("unique_counties"),
        "duplicate_county_years": audit.get("duplicate_county_years"),
        "is_valid": bool(audit.get("is_valid", False)),
    }



def render_research_status_card(
    manifest_path: str | Path = "research/dataset_manifest.json",
    meta_path: str | Path = "research/data/kenya_county_panel_2018_2025_meta.json",
    csv_path: str | Path = "research/data/kenya_county_panel_2018_2025.csv",
) -> None:
    """Compact, read-only Spatial AI 2027 research status card (no v2.5 mutations)."""
    import streamlit as st

    manifest = load_manifest_summary(manifest_path)
    audit = load_panel_audit_summary(meta_path)
    csv_present = Path(csv_path).exists()

    with st.expander("Research Status ? Spatial AI 2027", expanded=False):
        c1, c2 = st.columns(2)
        c1.metric("Panel Rows", str(audit.get("actual_rows", "?")) if audit.get("available") else "Missing")
        c2.metric("Counties", str(audit.get("unique_counties", "?")) if audit.get("available") else "47 (target)")

        c3, c4 = st.columns(2)
        c3.metric("Window", str(audit.get("temporal_window") or manifest.get("period", "2018-2025")))
        c4.metric("Audit", "PASS" if audit.get("is_valid") else "PENDING")

        if audit.get("available") and csv_present:
            st.caption(
                f"CSV + sidecar ready ? Dupes: {audit.get('duplicate_county_years', 0)} ? "
                f"{audit.get('generated_at_utc', 'unknown')}"
            )
        elif audit.get("available") and not csv_present:
            st.info("Sidecar found; local CSV missing.")
        else:
            st.info("Local panel files not present (expected on fresh clone).")

        counts = manifest.get("status_counts", {})
        st.caption(
            f"Datasets: {manifest.get('dataset_count', 0)} "
            f"(ready={counts.get('baseline_available', 0)}, "
            f"planned={counts.get('planned', 0)}, "
            f"pending={counts.get('pending_verification', 0)}) ? "
            "Provisional 2018-2025 baseline; ref_drought_flood unverified."
        )
