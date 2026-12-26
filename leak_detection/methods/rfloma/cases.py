"""Hydraulic inputs and output names for the seven RFLOMA experiments."""

from dataclasses import dataclass

from wdn_ld.leak_detection.methods.benchmark import leak_2019_data, leak_data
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
    "baseline": ExperimentCase(pressure_filename("fix_pressure")),
    "no-correction": ExperimentCase(pressure_filename("pressure"), "no_cor_"),
    "no-removal": ExperimentCase(pressure_filename("fix_pressure"), "no_re_", variant="no-removal"),
    "no-fis": ExperimentCase(pressure_filename("fix_pressure"), "no_fis_", variant="no-fis"),
    "no-state": ExperimentCase(pressure_filename("fix_pressure"), "no_state_", variant="no-state"),
    "transfer": ExperimentCase(pressure_filename("real_fix_pressure"), "real_", real_network=True),
    "2019": ExperimentCase(
        pressure_filename("fix_pressure", 2019), "2019_", real_network=True, single_year=True
    ),
}
ZONES = ("AB", "C")
