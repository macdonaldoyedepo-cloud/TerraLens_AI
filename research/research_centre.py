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
