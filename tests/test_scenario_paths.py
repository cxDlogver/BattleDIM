"""Scenario and cache lookups without project data or a simulation."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from wdn_ld import paths


class ScenarioPathTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.scenarios = root / "datasets/l_town/simulated_scenarios"
        self.inputs = root / "leak_detection/analysis_inputs/historical/hydraulic_validation"
        env = patch.multiple(paths, REPOSITORY=root, RUN_ROOT=root, SIMULATED=self.scenarios)
        env.start()
        self.addCleanup(env.stop)

    def test_run_then_current_then_archive(self):
        name = "full_node_incipient/no"
        archived = self.scenarios / "history" / name
        archived.mkdir(parents=True)
        self.assertEqual(paths.simulation_input(name), archived)
        current = self.scenarios / name
        current.mkdir(parents=True)
        self.assertEqual(paths.simulation_input(name), current)
        run = paths.simulation_output(name)
        self.assertNotEqual(run, current)
        self.assertNotEqual(run, archived)
        self.assertEqual(paths.simulation_input(name), run)

    def test_masking_scenario_accepts_both_names(self):
        name = "strong_weak_leak_masking"
        old = self.scenarios / "pressure_reset"
        old.mkdir(parents=True)
        self.assertEqual(paths.simulation_input(name), old)
        current = self.scenarios / name
        current.mkdir()
        self.assertEqual(paths.simulation_input("pressure_reset"), current)
        self.assertEqual(paths.simulation_input(name), current)

    def test_masking_cache_prefers_this_run_and_writes_new_name(self):
        name = "strong_weak_leak_masking.pickle"
        old = "pressure_reset.pickle"
        self.inputs.mkdir(parents=True)
        (self.inputs / name).touch()
        self.assertEqual(paths.prepared_input(old), self.inputs / name)
        output = paths.prepared_output(old)
        self.assertEqual(output.name, name)
        self.assertEqual(output, paths.prepared_output(name))
        legacy = output.with_name(old)
        legacy.touch()
        self.assertEqual(paths.prepared_input(name), legacy)
        output.touch()
        self.assertEqual(paths.prepared_input(old), output)
