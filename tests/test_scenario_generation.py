"""Regression checks for replay plans. No historical workbooks required."""
import io
import json
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

from wdn_ld.leak_detection.methods import paths
from wdn_ld.leak_detection.methods.__main__ import main
from wdn_ld.datasets.data_preprocessing.measurements import read_dataset
from wdn_ld.datasets.l_town.scenario_generation.simulation import annual, batch_simulation, multiple_leak


class GenerationTests(unittest.TestCase):
    def test_masking_configuration(self):
        cfg = annual.load_config("strong_weak_leak_masking.yalm")
        self.assertEqual(cfg["Network"]["filename"], "L-TOWN_v2_Model.inp")
        ts = pd.date_range(cfg["times"]["StartTime"], cfg["times"]["EndTime"], freq="5min")
        self.assertEqual(len(ts), 34560)
        self.assertEqual(annual._event_rows(cfg, ts), [
            ("p461", 4032, 34559, 0.020, "incipient", 8927),
            ("p427", 5472, 34559, 0.009, "incipient", 25919),
        ])

    def test_recorded_inventories(self):
        singles = list(batch_simulation.historical_cases("single_leak"))
        multi = list(batch_simulation.historical_cases("multiple_leak"))
        self.assertEqual(Counter(c.kind for c in singles), {"incipient": 905, "abrupt": 609})
        self.assertEqual(Counter((c.profile, c.kind) for c in multi), {
            ("1d", "incipient"): 2005, ("14d", "incipient"): 1000, ("14d", "abrupt"): 1000,
        })
        self.assertEqual(len({c.path() for c in singles + multi}), 5519)
        self.assertEqual(sum(len(c.pipes) for c in singles + multi), 13514)
        sample = next(c for c in multi if c.path() == Path("multiple_leak/3/0"))
        cfg = sample.configuration(annual.load_config("multiple_leak_configuration.yalm"))
        self.assertEqual(sample.pipes, ("p839", "p174", "p850"))
        self.assertEqual(cfg["times"]["EndTime"], "2018-01-14 23:45")
        self.assertIn("2018-01-13 23:55", cfg["leakages"][2])
        self.assertTrue(cfg["leakages"][2].endswith("2018-01-12 23:55"))

    def test_one_day_profile_and_sample_wrap(self):
        case = batch_simulation.Case(("p240", "p778", "p220"), "incipient", 200, "1d")
        cfg = case.configuration(annual.load_config("multiple_leak_configuration.yalm"))
        ts = pd.date_range(cfg["times"]["StartTime"], cfg["times"]["EndTime"], freq="5min")
        self.assertEqual(len(ts), 288)
        self.assertEqual(annual._event_rows(cfg, ts)[-1], ("p220", 0, 286, 0.01, "incipient", 286))
        self.assertEqual(len(annual._sample_pattern(288, 0, 286, 286, 0.01)), 287)
        self.assertEqual(annual._incipient_pattern(288, 0, 286, 286, 0.01)[-1], 0)

    def test_repeatable_random_selection(self):
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "matrix.pickle"
            pd.DataFrame([[2, 2, 0, 0], [0, 0, 2, 2]], index=["n54", "n105"],
                         columns=["p1", "p2", "p3", "p4"]).to_pickle(file)
            with patch.object(multiple_leak, "prepared_input", return_value=file):
                a = list(multiple_leak.random_cases(42, 3, [2], "both"))
                self.assertEqual(a, list(multiple_leak.random_cases(42, 3, [2], "both")))
        self.assertEqual(len(a), 6)
        self.assertEqual(len({frozenset(case.pipes) for case in a}), 3)
        self.assertEqual(a[0].pipes, a[1].pipes)

    def test_dry_run_and_invalid_pipe(self):
        with TemporaryDirectory() as tmp, patch.object(paths, "RUN_ROOT", Path(tmp).resolve()):
            with redirect_stdout(io.StringIO()) as stream:
                main(["simulate-multiple", "--all", "--id", "0", "--count", "3", "--dry-run"])
            self.assertIn("2 selected", stream.getvalue())
            with self.assertRaises(ValueError):
                main(["simulate", "--pipe", "missing", "--dry-run"])
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_short_sample_and_masking_outputs(self):
        # Exercise both layouts with a small real WNTR simulation.
        with TemporaryDirectory() as tmp, patch.object(paths, "RUN_ROOT", Path(tmp).resolve()):
            cfg = annual.load_config("strong_weak_leak_masking.yalm")
            cfg.update(times={"StartTime": "2018-01-01 00:00", "EndTime": "2018-01-01 00:15"},
                       leakages=[
                           "p461, 2018-01-01 00:00, 2018-01-01 00:15, 0.02, incipient, 2018-01-01 00:10",
                           "p427, 2018-01-01 00:05, 2018-01-01 00:15, 0.009, incipient, 2018-01-01 00:15",
                       ])
            folder = annual.run_config(cfg, "short.yalm", "strong_weak_leak_masking")
            self.assertTrue((folder / "Leakages/Leak_p461.xlsx").is_file())
            df = pd.read_excel(folder / "Measurements.xlsx", sheet_name="LeakDemands (L_h)")
            self.assertEqual(list(df.columns), ["Timestamp", "p461_leaknode", "p427_leaknode"])
            self.assertGreater(df.iloc[-1, 1], df.iloc[-1, 2])
            self.assertGreater(df.iloc[-1, 2], 0)
            read_dataset(folder.parent, folder.name)
            cache_path = paths.prepared_input("strong_weak_leak_masking.pickle")
            self.assertTrue(cache_path.is_relative_to(paths.RUN_ROOT))
            pd.testing.assert_frame_equal(pd.read_pickle(cache_path)["LeakDemands (L_h)"], df)
            with self.assertRaises(FileExistsError):
                annual.run_config(cfg, "short.yalm", "strong_weak_leak_masking")
            cfg["format"] = "leak_sample"
            sample = annual.run_config(cfg, "short.yalm", "multiple_leak/2/0")
            manifest = json.loads((sample / "manifest.json").read_text())
            cache = pd.read_pickle(sample / "Measurements.pickle")
            self.assertEqual(list(cache["LeakDemands (L_h)"].columns), ["Timestamp", "p461", "p427"])
            self.assertTrue(batch_simulation._complete(sample, cfg, False, manifest["network_sha256"]))
            self.assertFalse(batch_simulation._complete(sample, cfg, True, manifest["network_sha256"]))
