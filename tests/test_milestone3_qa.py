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

    def test_exposure_empty_inventory_flags_missing_without_zero_risk(self):
        exp = ee.assess_infrastructure_exposure(None, None, admin_level="county")
        self.assertFalse(exp["has_asset_inventory"])
        self.assertEqual(sum(exp["asset_counts_total"].values()), 0)
        self.assertFalse(exp["provenance"]["inventory_provided"])
        self.assertTrue(any("zero" in note.lower() for note in exp["provenance"]["limitations"]))


if __name__ == "__main__":
    unittest.main()
