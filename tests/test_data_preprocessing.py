"""Exercise preprocessing, pressure features and leakage truth without historical data."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

from wdn_ld.datasets.data_preprocessing.leakage_truth import merge_leakage_demands
from wdn_ld.datasets.data_preprocessing.measurements import read_dataset
from wdn_ld.datasets.l_town.metadata import DMA_AB_sensors, DMA_C_sensors
from wdn_ld.leak_detection.methods import paths
from wdn_ld.leak_detection.methods.dynamic_hydraulic_feature_correction import pressure_correction_workflow as workflow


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
            ("pump_calibration_AB.pickle", "pump_response_calibration"),
            ("pump_calibration_C.pickle", "pump_response_calibration"),
            ("strong_weak_leak_masking.pickle", "hydraulic_validation"),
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
                self.assertEqual(output, self.output / filename)
                output.touch()
                self.assertEqual(paths.prepared_input(filename), output)

    def test_workbook_round_trip_and_cache(self):
        for scenario in ("pump_calibration_AB", "custom"):
            with self.subTest(scenario=scenario):
                src = self.root / "workbooks" / scenario
                src.mkdir(parents=True)
                table = pd.DataFrame({"PUMP_1": [10, 20]})
                table.to_excel(src / "Measurements.xlsx", sheet_name="Flows (m3_h)", index=False)
                read_dataset(src.parent, scenario)
                cache = self.output / f"{scenario}.pickle"
                pd.testing.assert_frame_equal(pd.read_pickle(cache)["Flows (m3_h)"], table)
                loaded = read_dataset(self.root / "absent", scenario)
                pd.testing.assert_frame_equal(loaded["Flows (m3_h)"], table)

    def test_pressure_artifact_names_and_no_legacy_aliases(self):
        for network in ("ideal", "real"):
            for year in (2018, 2019, None):
                for status in ("raw", "corrected"):
                    name = paths.pressure_filename(network, year, status)
                    self.assertTrue(name.startswith(f"pressure_diff_{network}_"))
                    self.assertEqual(paths.prepared_output(name), self.results / name)
        with self.assertRaises(ValueError):
            paths.pressure_filename("model", 2018, "raw")
        with self.assertRaises(ValueError):
            paths.pressure_filename("ideal", 2018, "smoothed")
        with self.assertRaises(ValueError):
            paths.prepared_input("leak_dataset_2018_pressure_diff.pickle")

    def test_combine_pressure_features_and_truth_merge(self):
        for network in ("ideal", "real"):
            for year in (2018, 2019):
                for status in ("raw", "corrected"):
                    pd.to_pickle(
                        pd.DataFrame({"n1": [year]}),
                        paths.prepared_output(paths.pressure_filename(network, year, status)),
                    )
        outputs = workflow.combine_pressure_features(export_pressure_csv=True)
        self.assertEqual(len(outputs), 4)
        self.assertEqual(len(list(self.results.glob("*.pickle"))), 12)
        self.assertEqual(len(list(self.results.glob("*.csv"))), 4)
        for network in ("ideal", "real"):
            for status in ("raw", "corrected"):
                combined = paths.prepared_input(paths.pressure_filename(network, None, status))
                self.assertEqual(pd.read_pickle(combined)["n1"].tolist(), [2018, 2019])
                self.assertTrue(combined.with_suffix(".csv").is_file())

        observations = self.root / "observations"
        truth = observations / "leakage_ground_truth"
        truth.mkdir(parents=True)
        for year in (2018, 2019):
            pd.DataFrame({"n1": [year]}).to_csv(truth / f"{year}_leak_demand.csv", index=False)
        with patch.object(paths, "OBSERVATIONS", observations):
            merge_leakage_demands()
        demands = pd.read_csv(paths.prepared_input("leak_demands.csv"))
        self.assertEqual(demands["n1"].tolist(), [2018, 2019])
        self.assertFalse((self.output / "leak_demands.csv").exists())

    def test_existing_pump_model_is_reused(self):
        filename = "pump_response_model_AB.pickle"
        previous = self.root / "experimental_results/historical/pump_response_models" / filename
        previous.parent.mkdir(parents=True)
        pd.to_pickle({"n1": "saved"}, previous)
        self.assertEqual(paths.prepared_input(filename), previous)
        with patch.object(workflow, "_read_measurements",
                          side_effect=AssertionError("reused model should not read data")):
            self.assertEqual(workflow.prepare_pump_models("AB"), {"n1": "saved"})

    def test_pump_model_training_uses_cross_zone_cache(self):
        for zone, sensors, calibration in (
            ("AB", DMA_AB_sensors, "pump_calibration_AB"),
            ("C", DMA_C_sensors, "pump_calibration_C"),
        ):
            with self.subTest(zone=zone):
                read_names = []

                def fake_read(name):
                    read_names.append(name)
                    return {"name": name}

                recorded = {}

                def fake_train(reference, calibration_data, target_sensors):
                    recorded.update(
                        reference=reference["name"],
                        calibration=calibration_data["name"],
                        sensors=list(target_sensors),
                    )
                    return {"fitted": zone}, {}

                with patch.object(workflow, "_read_measurements", side_effect=fake_read), \
                        patch.object(workflow, "train_pump_models", side_effect=fake_train):
                    models = workflow.prepare_pump_models(zone)
                self.assertEqual(models, {"fitted": zone})
                self.assertEqual(read_names, ["no_leak_dataset_2018", calibration])
                self.assertEqual(recorded["reference"], "no_leak_dataset_2018")
                self.assertEqual(recorded["calibration"], calibration)
                self.assertEqual(recorded["sensors"], list(sensors))
                target = self.results / f"pump_response_model_{zone}.pickle"
                self.assertEqual(pd.read_pickle(target), {"fitted": zone})
