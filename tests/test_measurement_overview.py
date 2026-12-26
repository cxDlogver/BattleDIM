"""Exercise the RFLOMA notebook's source and cache recovery on short scenarios."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pandas as pd

from wdn_ld.leak_detection.methods import paths
from wdn_ld.leak_detection.methods.dynamic_hydraulic_feature_correction.pump_response_model import _difference_inputs
from wdn_ld.leak_detection.methods.rfloma import measurement_overview as overview
from wdn_ld.datasets.l_town.scenario_generation.simulation import annual


class MeasurementOverviewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.root = root
        self.scenes = root / "datasets/l_town/simulated_scenarios"
        overrides = patch.multiple(paths, REPOSITORY=root, DATA_ROOT=root / "datasets",
                                   RUN_ROOT=root, RUN_ID="recovery", SIMULATED=self.scenes)
        overrides.start()
        self.addCleanup(overrides.stop)
        self.plan = overview.scenario_plan()
        self.cfg = annual.load_config("strong_weak_leak_masking.yalm")
        self.cfg.update(times={"StartTime": "2018-01-01 00:00", "EndTime": "2018-01-01 00:15"},
                        leakages=["p461, 2018-01-01 00:00, 2018-01-01 00:15, 0.02, incipient, 2018-01-01 00:10",
                                  "p427, 2018-01-01 00:05, 2018-01-01 00:15, 0.009, incipient, 2018-01-01 00:15"])

    def test_plan_and_recovery_from_scenarios_and_workbooks(self):
        self.assertEqual(len(self.plan), 11)
        self.assertEqual(self.plan["real_no_dataset_2019"][1:], ("L-TOWN_v2_Real.inp", False))
        self.assertEqual(self.plan["pump_calibration_C"], ("pump_calibration_C.yalm", None, None))
        self.assertFalse(overview.inventory(self.plan)[["工作簿", "Pickle"]].to_numpy().any())
        name = paths.MASKING_SCENARIO
        plan = {name: self.plan[name]}
        with patch.object(annual, "load_config", return_value=self.cfg):
            first, series, _ = overview.summarize(plan)
            self.assertEqual(first.loc[name, "处理"], "仿真并转换")
            self.assertGreater(series[name].iloc[0]["p461"], series[name].iloc[0]["p427"])
            cache = first.loc[name, "缓存文件"]
            self.assertEqual(cache, self.root / paths.PREPROCESSING / f"{name}.pickle")
            self.assertTrue(overview.inventory(plan)[["工作簿", "Pickle"]].to_numpy().all())
            with patch.object(annual, "run", side_effect=AssertionError("unexpected simulation")):
                stamp = cache.stat().st_mtime_ns
                self.assertEqual(overview.load_scenario(name, self.plan[name])[1], "复用")
                self.assertEqual(stamp, cache.stat().st_mtime_ns)
                cache.unlink()
                self.assertEqual(overview.load_scenario(name, self.plan[name])[1], "转换工作簿")
                cache.write_bytes(b"damaged")
                self.assertEqual(overview.load_scenario(name, self.plan[name])[1], "修复缓存")
                self.assertIn("Timestamp", pd.read_pickle(cache)["Pressures (m)"])

    def test_no_leak_has_no_leak_columns_and_mixed_time_layouts_align(self):
        name = "no_leak_dataset_2018"
        with patch.object(annual, "load_config", return_value=self.cfg):
            tables, _, _, cache = overview.load_scenario(name, self.plan[name])
        self.assertEqual(tables["LeakDemands (L_h)"].shape, (4, 0))
        other = self.root / "indexed.pickle"
        pd.to_pickle(tables, other)
        inputs = _difference_inputs(pd.read_pickle(cache), pd.read_pickle(other))
        self.assertEqual(inputs["pressure_diff"].shape, (2, 33))
        self.assertTrue(inputs["pump_flow_diff"].eq(0).all())
        self.assertTrue(inputs["pressure_diff"].eq(0).all().all())

    def test_legacy_workbook_uses_canonical_cache_name(self):
        name = paths.MASKING_SCENARIO
        with patch.object(annual, "load_config", return_value=self.cfg):
            folder = annual.run(self.plan[name][0], scenario="pressure_reset")
            with patch.object(annual, "run", side_effect=AssertionError("unexpected simulation")):
                _, action, source, cache = overview.load_scenario(name, self.plan[name])
        self.assertEqual(action, "转换工作簿")
        self.assertEqual(source, folder / "Measurements.xlsx")
        self.assertEqual(cache, self.root / paths.PREPROCESSING / f"{name}.pickle")
        self.assertTrue(cache.is_file())
        self.assertFalse(cache.with_name("pressure_reset.pickle").exists())

    def test_bad_workbook_does_not_replace_cache(self):
        name = "pump_calibration_AB"
        folder = self.scenes / name
        folder.mkdir(parents=True)
        pd.DataFrame({"x": [1]}).to_excel(folder / "Measurements.xlsx")
        cache = paths.prepared_output(f"{name}.pickle")
        cache.write_bytes(b"keep")
        with self.assertRaises(KeyError):
            overview.load_scenario(name, self.plan[name])
        self.assertEqual(cache.read_bytes(), b"keep")
