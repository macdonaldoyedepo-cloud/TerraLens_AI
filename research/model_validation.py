"""Spatial and temporal split helpers for TerraLens AI hazard models."""

from dataclasses import dataclass
from typing import Iterable, Sequence


@dataclass(frozen=True)
class TemporalFold:
    fold_name: str
    train_years: tuple[int, ...]
    val_year: int


def build_rolling_year_folds(years: Sequence[int], min_train_years: int = 3) -> list[TemporalFold]:
    ordered = sorted({int(y) for y in years})
    folds: list[TemporalFold] = []
    for idx in range(min_train_years, len(ordered)):
        train_yrs = tuple(ordered[:idx])
        val_yr = ordered[idx]
        folds.append(
            TemporalFold(
                fold_name=f"val_{val_yr}",
                train_years=train_yrs,
                val_year=val_yr,
            )
        )
    return folds


def leave_one_county_out_splits(counties: Iterable[str]) -> list[tuple[str, list[str]]]:
    unique_counties = sorted({c.strip() for c in counties if c and c.strip()})
    splits: list[tuple[str, list[str]]] = []
    for held_out in unique_counties:
        train_counties = [c for c in unique_counties if c != held_out]
        splits.append((held_out, train_counties))
    return splits
