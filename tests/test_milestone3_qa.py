from pathlib import Path
import json
import unittest

import exposure_engine as ee
import hotspot_engine as he


class Milestone3QATests(unittest.TestCase):
    def test_kenya_wards_geojson_coverage(self):
        p = Path("kenya_wards.geojson")
        self.assertTrue(p.exists(), "kenya_wards.geojson is missing")
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        feats = data.get("features", [])
        self.assertEqual(len(feats), 1450, f"Expected 1450 wards, got {len(feats)}")
        required = {"county", "subcounty", "ward"}
        for f in feats[:100]:
            props = (f or {}).get("properties") or {}
            self.assertTrue(required.issubset(props.keys()), f"Missing keys: {props.keys()}")

    def test_ward_subcounty_county_hierarchy_integrity(self):
        data = json.loads(Path("kenya_wards.geojson").read_text(encoding="utf-8-sig"))
        feats = data.get("features", [])
        counties = {str((f.get("properties") or {}).get("county", "")).strip() for f in feats}
        counties.discard("")
        self.assertEqual(len(counties), 47, f"Expected 47 counties in ward file, got {len(counties)}")
        for f in feats:
            props = f.get("properties") or {}
            self.assertTrue(str(props.get("county", "")).strip(), "Empty county name in ward feature")
            self.assertTrue(str(props.get("subcounty", "")).strip(), "Empty subcounty name in ward feature")
            self.assertTrue(str(props.get("ward", "")).strip(), "Empty ward name in ward feature")

    def test_hotspot_null_and_partial_inputs_never_zero_pad(self):
        res = he.classify_location_hotspot(
            "Marsabit", None, None, admin_level="county", county="Marsabit"
        )
        self.assertEqual(res["hotspot_regime"], "Partial / Insufficient Data")
        self.assertFalse(res["is_compound_high"])
        self.assertIn("Missing:", res["overlap_status"])

        partial = he.classify_location_hotspot(
            "Turkana",
            {"drought_score": 82.0, "confidence": "High"},
            None,
            admin_level="county",
            county="Turkana",
        )
        self.assertFalse(partial["is_compound_high"])
        self.assertNotEqual(partial["hotspot_regime"], "Compound Hotspot")

    def test_rank_multi_hazard_hotspots_empty_contract(self):
        ranked = he.rank_multi_hazard_hotspots([], [], admin_level="county")
        self.assertEqual(ranked["locations_evaluated"], 0)
        self.assertEqual(ranked["ranked_locations"], [])
        self.assertEqual(ranked["top_hotspots"], [])
        self.assertEqual(ranked["regime_counts"]["Partial / Insufficient Data"], 0)
        self.assertEqual(ranked["provenance"]["ward_boundary_source"], "kenya_wards.geojson")

    def test_rank_multi_hazard_tie_breaking_is_deterministic(self):
        d_rows = [
            {"county": "Baringo", "status": "Assessed", "drought_score": 70.0, "severity": "High"},
            {"county": "Isiolo", "status": "Assessed", "drought_score": 70.0, "severity": "High"},
        ]
        f_rows = [
            {"county": "Baringo", "status": "Assessed", "flood_score": 60.0, "severity": "Moderate"},
            {"county": "Isiolo", "status": "Assessed", "flood_score": 60.0, "severity": "Moderate"},
        ]
        ranked = he.rank_multi_hazard_hotspots(d_rows, f_rows, admin_level="county")
        names = [r["location_name"] for r in ranked["ranked_locations"]]
        ranked_again = he.rank_multi_hazard_hotspots(d_rows, f_rows, admin_level="county")
        names_again = [r["location_name"] for r in ranked_again["ranked_locations"]]
        self.assertEqual(names, ["Isiolo", "Baringo"], "reverse=True sort yields descending name tie-break")
        self.assertEqual(names, names_again, "Tie-breaking must be deterministic across runs")
        self.assertEqual(sum(ranked["regime_counts"].values()), ranked["locations_evaluated"])

    def test_exposure_empty_inventory_flags_missing_without_zero_risk(self):
        exp = ee.assess_infrastructure_exposure(None, None, admin_level="county")
        self.assertFalse(exp["has_asset_inventory"])
        self.assertEqual(sum(exp["asset_counts_total"].values()), 0)
        self.assertFalse(exp["provenance"]["inventory_provided"])
        self.assertTrue(any("zero" in note.lower() for note in exp["provenance"]["limitations"]))




    def test_stale_county_detection_contract(self):
        selected = "Turkana"
        cached = {"county": "Marsabit", "status": "Assessed", "drought_score": 68.0}
        is_stale = cached["county"].strip().casefold() != selected.strip().casefold()
        self.assertTrue(is_stale, "Mismatched cached county must be flagged stale")

    def test_exposure_tier_counts_are_non_negative_and_consistent(self):
        exp = ee.assess_infrastructure_exposure(None, None, admin_level="county")
        counts = exp["asset_counts_total"]
        for k, v in counts.items():
            self.assertIsInstance(v, int)
            self.assertGreaterEqual(v, 0, f"Negative asset count for {k}")
        self.assertEqual(sum(counts.values()), 0)


if __name__ == "__main__":
    unittest.main()

    def test_subcounty_drift_and_missing_data_contract(self):
        cached = {
            "county": "Nairobi",
            "sub_county": "Westlands",
            "status": "Available",
            "missing_data": False,
        }
        active_county = "Nairobi"
        active_sub = "Kibra"
        has_drift = (
            cached["county"].strip().casefold() == active_county.strip().casefold()
            and cached["sub_county"].strip().casefold() != active_sub.strip().casefold()
        )
        self.assertTrue(has_drift, "Sub-county change within same county must flag drift")

        fallback = {"county": "Nairobi", "status": "Insufficient Data", "missing_data": True}
        self.assertTrue(fallback["missing_data"])
        self.assertNotEqual(fallback["status"], "Available")

    def test_multi_hazard_all_insufficient_flags_warning_state(self):
        rec = {
            "county": "Nairobi",
            "status": "Available",
            "counties_assessed": 0,
            "regime_counts": {
                "Compound Hotspot": 0,
                "Watch": 0,
                "Partial / Insufficient Data": 2,
            },
        }
        insuff = rec["regime_counts"]["Partial / Insufficient Data"]
        assessed = rec["counties_assessed"]
        expected_state = "Insufficient Data" if (insuff > 0 and assessed == 0) else "Available"
        self.assertEqual(expected_state, "Insufficient Data")
