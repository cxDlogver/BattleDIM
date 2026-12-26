"""Exercise preprocessing in an isolated repository without historical data."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

from wdn_ld.leak_detection.methods import paths
from wdn_ld.leak_detection.methods.assemble import PRESSURE_STEMS, assemble_benchmark_inputs, write_pressure
from wdn_ld.datasets.data_preprocessing.measurements import read_dataset


class PreprocessingTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.output = self.root / "out/datasets/data_preprocessing"
        self.results = self.root / "out/experimental_results/leak_detection"
        env = patch.multiple(paths, REPOSITORY=self.root, RUN_ROOT=self.root / "out",
                             RUN_ID="trial")
        env.start()
        self.addCleanup(env.stop)

    def test_flat_output_and_legacy_read_order(self):
        for filename, group in (
            ("leak_dataset_2019.pickle", "annual_simulation_cache"),
            ("no_leak_dataset_2018.pickle", "hydraulic_baselines"),
            ("PUMP_DMA_AB.pickle", "pump_response_calibration"),
            ("PUMP_DMA_C.pickle", "pump_response_calibration"),
            ("strong_weak_leak_masking.pickle", "hydraulic_validation"),
            ("real_pressure_2018.pickle", "pressure_features"),
            ("fix_pressure.pickle", "pressure_features"),
        ):
            with self.subTest(filename=filename):
                history = self.root / "datasets/data_preprocessing/historical" / group / filename
                history.parent.mkdir(parents=True, exist_ok=True)
                history.touch()
                self.assertEqual(paths.prepared_input(filename), history)
                previous = ("experimental_results" if group == "hydraulic_baselines"
                            else "leak_detection/analysis_inputs")
                old = paths.RUN_ROOT / previous / "runs/trial" / group / filename
                old.parent.mkdir(parents=True, exist_ok=True)
                old.touch()
                self.assertEqual(paths.prepared_input(filename), old)
                output = paths.prepared_output(filename)
                renamed = {
                    "real_pressure_2018.pickle": "real_dataset_2018_pressure_diff.pickle",
                    "fix_pressure.pickle": "leak_dataset_2018_2019_corrected_pressure_diff.pickle",
                }.get(filename, filename)
                folder = self.results if group == "pressure_features" else self.output
                self.assertEqual(output, folder / renamed)
                output.touch()
                self.assertEqual(paths.prepared_input(filename), output)
                self.assertEqual(paths.prepared_input(renamed), output)
                with patch.object(paths, "RUN_ID", "other"):
                    self.assertEqual(paths.prepared_output(renamed), output)
                    self.assertEqual(paths.prepared_input(filename), output)
        self.assertEqual(paths.prepared_output("PUMP_C_model.pickle"),
                         self.results / "PUMP_C_model.pickle")

    def test_flat_project_source_and_external_override(self):
        source = self.root / "datasets/data_preprocessing/real_dataset_2019_pressure_diff.pickle"
        source.parent.mkdir(parents=True)
        source.write_bytes(b"original")
        self.assertEqual(paths.prepared_input("real_pressure_2019.pickle"), source)
        write_pressure("real_pressure", pd.DataFrame({"n1": [1]}), year=2019)
        self.assertEqual(paths.prepared_input(source.name), self.results / source.name)
        self.assertEqual(source.read_bytes(), b"original")
        self.assertFalse(self.output.exists())
        self.assertFalse((self.results / "runs").exists())
        self.assertFalse((self.results / "historical").exists())

    def test_failed_refresh_does_not_damage_previous_pickle(self):
        name = "fix_pressure"
        write_pressure(name, [1, 2], year=2019)
        with patch("pickle.dump", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                write_pressure(name, [3], year=2019)
        self.assertEqual(pd.read_pickle(paths.prepared_input("fix_pressure_2019.pickle")), [1, 2])

    def test_workbook_and_pressure_round_trip(self):
        for scenario in ("PUMP_DMA_C", "custom"):
            with self.subTest(scenario=scenario):
                src = self.root / "workbooks" / scenario
                src.mkdir(parents=True)
                table = pd.DataFrame({"PUMP_1": [10, 20]})
                table.to_excel(src / "Measurements.xlsx", sheet_name="Flows (m3_h)", index=False)
                read_dataset(src.parent, scenario)
                cache = self.output / f"{scenario}.pickle"
                pd.testing.assert_frame_equal(pd.read_pickle(cache)["Flows (m3_h)"], table)
                # The cache remains usable without the source workbook.
                loaded = read_dataset(self.root / "absent", scenario)
                pd.testing.assert_frame_equal(loaded["Flows (m3_h)"], table)

        pressure = pd.DataFrame({"n1": [5, 6]})
        write_pressure("fix_pressure", pressure, year=2019)
        path = self.results / "leak_dataset_2019_corrected_pressure_diff.pickle"
        pd.testing.assert_frame_equal(pd.read_pickle(path), pressure)
        self.assertEqual({f.name for f in self.output.iterdir()}, {"PUMP_DMA_C.pickle", "custom.pickle"})

    def test_existing_pump_models_and_training_destination(self):
        from wdn_ld.leak_detection.methods.dynamic_hydraulic_feature_correction import workflow

        filename = "PUMP_AB_model.pickle"
        previous = self.root / "experimental_results/historical/pump_response_models" / filename
        previous.parent.mkdir(parents=True)
        pd.to_pickle({"n1": "saved"}, previous)
        self.assertEqual(paths.prepared_input(filename), previous)
        with patch.object(workflow, "DMA_C_sensors", ["n2"]), \
                patch.object(workflow, "get_dataset", return_value=(None, None, [1], {"n2": [2]})), \
                patch.object(workflow, "train_pump_model", return_value="fitted") as train:
            expected = {"n1": "saved", "n2": "fitted"}
            self.assertEqual(workflow.load_pump_models(), expected)
            self.assertEqual(workflow.load_pump_models(), expected)
            train.assert_called_once_with([2], [1])
        self.assertEqual(pd.read_pickle(self.results / "PUMP_C_model.pickle"), {"n2": "fitted"})
        self.assertFalse(self.output.exists())

    def test_prepare_keeps_measurements_separate(self):
        observations = self.root / "observations"
        truth = observations / "leakage_ground_truth"
        truth.mkdir(parents=True)
        for year in (2018, 2019):
            table = pd.DataFrame({"n1": [year]})
            table.to_csv(truth / f"{year}_leak_demand.csv", index=False)
            for stem in PRESSURE_STEMS:
                write_pressure(stem, table, year=year)
        with patch.object(paths, "OBSERVATIONS", observations):
            assemble_benchmark_inputs(export_pressure_csv=True)
        self.assertFalse(self.output.exists())
        self.assertEqual(len(list(self.results.glob("*.pickle"))), 12)
        self.assertEqual(len(list(self.results.glob("*.csv"))), 4)
        for stem in PRESSURE_STEMS:
            combined = self.results / paths.pressure_filename(stem)
            self.assertEqual(pd.read_pickle(combined)["n1"].tolist(), [2018, 2019])
            self.assertTrue(combined.with_suffix(".csv").is_file())
        self.assertTrue(paths.prepared_input("leak_demands.csv").is_file())
