"""Exercise the localization layout without project data."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pandas as pd

from wdn_ld.leak_detection.methods import paths
from wdn_ld.leak_detection.methods.localization_evaluation.sensitivity import generate_sensitivity


class LocalizationLayoutTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.out = self.root / "experiment"
        self.data = self.root / "external-data"
        env = patch.multiple(paths, REPOSITORY=self.root, RUN_ROOT=self.out,
                             DATA_ROOT=self.data, RUN_ID="trial")
        env.start()
        self.addCleanup(env.stop)

    def tearDown(self):
        self.assertFalse(list(self.root.rglob("analysis_inputs")))

    def test_shared_localization_files_and_output_root_precedence(self):
        for directory, names in (
            ("experimental_results/leak_localization", (
                "sensor_sort.pickle", "Sensitivity_Matrix.pickle", "sensor_max.pickle",
                "pipe_clusters.csv", "cluster_sensitivity_vectors.csv",
            )),
            ("leak_localization/cache", (
                "pipe_leak_pressures.pickle", "pipe_leak_demands.pickle",
                "multiple_leak_pressures.pickle", "multiple_leak_demands.pickle",
            )),
        ):
            for name in names:
                with self.subTest(name=name):
                    target = self.out / directory / name
                    self.assertEqual(paths.prepared_input(name), target)
                    self.assertFalse(target.exists())
                    original = self.root / directory / name
                    original.parent.mkdir(parents=True, exist_ok=True)
                    original.touch()
                    self.assertEqual(paths.prepared_input(name), original)
                    self.assertEqual(paths.prepared_output(name), target)
                    target.touch()
                    with patch.object(paths, "RUN_ID", "another"):
                        self.assertEqual(paths.prepared_input(name), target)
                        self.assertEqual(paths.prepared_output(name), target)
        self.assertEqual(paths.input_directory(paths.LOCALIZATION, "daily_trials"),
                         self.out / "leak_localization/cache/daily_trials/trial")

    def test_fixed_tables_and_archives_are_read_only(self):
        for name, folder in (
            ("pumps_diff_Q.csv", "hydraulic_validation"),
            ("sensors_diff_P.csv", "hydraulic_validation"),
            ("pump_response_trials/data/res.pickle", "history/leak_detection"),
            ("pipe_values_fix", "history/leak_localization/historical_estimates"),
            ("cluster_sensitivity_vectors_raw.csv", "history/leak_localization/pipe_clustering"),
            ("cluster_sensitivity_vectors_cosine.csv", "history/leak_localization/pipe_clustering"),
        ):
            self.assertEqual(paths.prepared_input(name), self.data / folder / name)
            with self.assertRaises(ValueError):
                paths.prepared_output(name)
        self.assertFalse(self.data.exists())
        for filename in ("../sensor_sort.pickle", "other/sensor_max.pickle", "unknown.pickle"):
            with self.assertRaises(ValueError):
                paths.prepared_output(filename)

    def test_do_not_combine_two_cache_roots(self):
        self.assertIsNone(paths.localization_cache_pair("multiple"))
        paths.prepared_output("multiple_leak_pressures.pickle").touch()
        with self.assertRaises(FileNotFoundError):
            paths.localization_cache_pair("multiple")
        other = self.root / "leak_localization/cache/multiple_leak_demands.pickle"
        other.parent.mkdir(parents=True)
        other.touch()
        with self.assertRaises(FileNotFoundError):
            paths.localization_cache_pair("multiple")

    def test_single_leak_rebuild_writes_matrix_and_reuses_cache(self):
        times = pd.date_range("2018-01-01", periods=2, freq="5min")
        reference = pd.DataFrame({"n54": [10., 10.], "n105": [9., 9.]}, index=times)
        pd.to_pickle({"Pressures (m)": reference}, paths.prepared_output("no_leak_dataset_2018.pickle"))
        for pipe, drop in (("p1", [3., 1.]), ("p2", [1., 4.])):
            sample = paths.simulation_output(f"single_leak/{pipe}_incipient")
            pd.to_pickle({
                "Pressures (m)": (reference - drop).rename_axis("Timestamp").reset_index(),
                "LeakDemands (L_h)": pd.DataFrame({"Timestamp": times, pipe: [1., 2.]}),
            }, sample / "Measurements.pickle")
        matrix, maxima = generate_sensitivity()
        self.assertEqual(matrix.shape, (33, 2))
        self.assertEqual(maxima["n54"], "p1")
        self.assertEqual(maxima["n105"], "p2")
        self.assertEqual(paths.localization_cache_pair("pipe")[0].parent,
                         self.out / "leak_localization/cache")
        with patch("wdn_ld.leak_detection.methods.localization_evaluation.sensitivity.simulation_input",
                   side_effect=AssertionError("Cached pair must be reused")):
            rebuilt, _ = generate_sensitivity()
        pd.testing.assert_frame_equal(rebuilt, matrix)
        pd.testing.assert_frame_equal(pd.read_pickle(paths.prepared_input("Sensitivity_Matrix.pickle")), matrix)
        self.assertFalse(paths.prepared_input("sensor_sort.pickle").exists())
