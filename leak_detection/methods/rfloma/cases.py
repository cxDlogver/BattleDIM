"""Hydraulic inputs and output names for the seven RFLOMA experiments."""

from dataclasses import dataclass

from wdn_ld.datasets.l_town.metadata import leak_2019_data, leak_data
from wdn_ld.leak_detection.methods.paths import network_path, pressure_filename


@dataclass(frozen=True)
class ExperimentCase:
    pressure_file: str
    prefix: str = ""
    real_network: bool = False
    single_year: bool = False
    variant: str = "full"

    @property
    def model_path(self):
        name = "Real" if self.real_network else "Model"
        return network_path(f"L-TOWN_v2_{name}.inp")

    @property
    def events(self):
        return leak_2019_data if self.single_year else leak_data

    @property
    def demand_file(self):
        return "2019_leak_demand.csv" if self.single_year else "leak_demands.csv"

    @property
    def score_file(self):
        return f"{self.prefix}leak_detection_ABC.pickle"

    def handoff_file(self, zone):
        return f"{self.prefix}leak_identification_{zone}.pickle"

    def location_file(self, zone):
        return f"{self.prefix}leak_location_{zone}.pickle"


CASES = {
    "baseline": ExperimentCase(pressure_filename("ideal", None, "corrected")),
    "no-correction": ExperimentCase(pressure_filename("ideal", None, "raw"), "no_cor_"),
    "no-removal": ExperimentCase(pressure_filename("ideal", None, "corrected"), "no_re_", variant="no-removal"),
    "no-fis": ExperimentCase(pressure_filename("ideal", None, "corrected"), "no_fis_", variant="no-fis"),
    "no-state": ExperimentCase(pressure_filename("ideal", None, "corrected"), "no_state_", variant="no-state"),
    "transfer": ExperimentCase(pressure_filename("real", None, "corrected"), "real_", real_network=True),
    "2019": ExperimentCase(
        pressure_filename("ideal", 2019, "corrected"), "2019_", real_network=True, single_year=True
    ),
}
ZONES = ("AB", "C")
