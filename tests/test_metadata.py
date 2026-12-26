"""Metadata regression checks; no WNTR simulation or historical data required."""
import subprocess
import sys
import unittest

from wdn_ld.datasets.l_town.metadata import (
    DMA_AB_sensors, DMA_C_sensors, annual_events, leak_2018_data,
    leak_2019_data, leak_data, load_annual_config, merge_events,
)


class MetadataTests(unittest.TestCase):
    def test_annual_event_counts_and_order(self):
        self.assertEqual(len(leak_2018_data), 14)
        self.assertEqual(len(leak_2019_data), 23)
        self.assertEqual(len(leak_data), 33)
        self.assertEqual(leak_2018_data, annual_events(load_annual_config(2018)))
        self.assertEqual(leak_2019_data, annual_events(load_annual_config(2019)))
        self.assertEqual([row[0] for row in leak_data],
                         [row[0] for row in leak_2018_data]
                         + [row[0] for row in leak_2019_data[4:]])
        continued = {row[0] for row in leak_data if row[1].startswith("2018")
                     and row[2].startswith("2019")}
        self.assertEqual(continued, {"p257", "p427", "p810", "p654"})
        self.assertEqual(leak_2018_data[0][2], "2018-12-31 23:55")

    def test_nonadjacent_events_stay_separate(self):
        first = [["p1", "2018-12-01 00:00", "2018-12-31 23:55"]]
        second = [["p1", "2019-01-02 00:00", "2019-01-03 00:00"]]
        self.assertEqual(merge_events(first, second), first + second)

    def test_sensor_order_and_membership(self):
        self.assertEqual(len(DMA_AB_sensors), 30)
        self.assertEqual(DMA_AB_sensors[-2:], ["n229", "n215"])
        self.assertEqual(DMA_C_sensors, ["n1", "n4", "n31"])
        for year in (2018, 2019):
            self.assertEqual(set(DMA_AB_sensors + DMA_C_sensors),
                             set(load_annual_config(year)["pressure_sensors"]))

    def test_sensor_access_does_not_load_annual_configs(self):
        code = "\n".join([
            "import importlib",
            "from unittest.mock import patch",
            "from wdn_ld.datasets.l_town import metadata",
            "metadata = importlib.reload(metadata)",
            "with patch.object(metadata, 'load_annual_config',",
            "                  side_effect=AssertionError('YAML read during sensor access')):",
            "    assert len(metadata.DMA_AB_sensors) == 30",
            "    assert metadata.DMA_C_sensors == ['n1', 'n4', 'n31']",
            "    assert metadata.merge_events([], []) == []",
        ])
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
