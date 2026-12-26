"""Verify cache isolation without reading project data."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from wdn_ld.leak_detection.methods import paths


class DetectionCacheTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.out = self.root / "out"
        self.cache = self.out / "leak_detection/cache"
        env = patch.multiple(paths, REPOSITORY=self.root, RUN_ROOT=self.out, RUN_ID="one")
        env.start()
        self.addCleanup(env.stop)

    def test_cached_inputs_and_permanent_results(self):
        for filename in ("MultipleLeak.pickle", "leak_demands.csv"):
            path = paths.prepared_output(filename)
            self.assertEqual(path, self.cache / filename)
            path.touch()
            self.assertEqual(paths.prepared_input(filename), path)
        for filename in ("pump_response_model_AB.pickle", "pressure_diff_ideal_2018_raw.pickle"):
            self.assertEqual(paths.prepared_output(filename),
                             self.out / "experimental_results/leak_detection" / filename)
        self.assertEqual(paths.prepared_output("Sensitivity_Matrix.pickle"),
                         self.out / "experimental_results/leak_localization/Sensitivity_Matrix.pickle")
        self.assertFalse((self.out / "experimental_results/runs").exists())
        self.assertFalse((self.out / "leak_detection/analysis_inputs").exists())

    def test_only_figures_may_reuse_historical_alarms(self):
        file = "leak_identification_AB.pickle"
        archived = self.root / "experimental_results/historical/detection_to_localization" / file
        archived.parent.mkdir(parents=True)
        archived.touch()
        self.assertEqual(paths.handoff_input(file), archived)
        self.assertFalse(paths.handoff_run_input(file).exists())
        output = paths.handoff_output(file)
        self.assertEqual(output, self.cache / "detection_to_localization/one" / file)
        output.touch()
        self.assertEqual(paths.handoff_run_input(file), output)
        self.assertEqual(paths.handoff_input(file), output)
        with patch.object(paths, "RUN_ID", "two"):
            self.assertFalse(paths.handoff_run_input(file).exists())
            self.assertEqual(paths.handoff_input(file), archived)
        self.assertFalse((self.out / "experimental_results/runs").exists())
        with self.assertRaises(ValueError):
            paths.handoff_output("../other.pickle")

    def test_previous_cache_locations_are_read_only_fallbacks(self):
        for filename, previous in (
            ("leak_demands.csv",
             "leak_detection/analysis_inputs/historical/evaluation_inputs/leak_demands.csv"),
            ("MultipleLeak.pickle",
             "experimental_results/historical/scenario_cache/MultipleLeak.pickle"),
            ("Sensitivity_Matrix.pickle",
             "experimental_results/historical/hydraulic_sensitivity/Sensitivity_Matrix.pickle"),
        ):
            source = self.root / previous
            source.parent.mkdir(parents=True, exist_ok=True)
            source.touch()
            self.assertEqual(paths.prepared_input(filename), source)
            destination = paths.prepared_output(filename)
            self.assertNotEqual(source, destination)
            destination.touch()
            self.assertEqual(paths.prepared_input(filename), destination)
