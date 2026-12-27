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
