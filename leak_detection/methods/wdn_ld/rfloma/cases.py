"""Hydraulic inputs and output names for the seven RFLOMA experiments."""

from dataclasses import dataclass

from wdn_ld.data_preprocessing.benchmark import leak_2019_data, leak_data
from wdn_ld.paths import network_path


@dataclass(frozen=True)
class ExperimentCase:
    pressure_file: str
    prefix: str = ""
    real_network: bool = False
    single_year: bool = False
    variant: str = "full"

    @property
    def model_path(self):
        name = "Real" if self.real_network else "Model_PumpAuto"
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
    "baseline": ExperimentCase("fix_pressure.pickle"),
    "no-correction": ExperimentCase("pressure.pickle", "no_cor_"),
    "no-removal": ExperimentCase("fix_pressure.pickle", "no_re_", variant="no-removal"),
    "no-fis": ExperimentCase("fix_pressure.pickle", "no_fis_", variant="no-fis"),
    "no-state": ExperimentCase("fix_pressure.pickle", "no_state_", variant="no-state"),
    "transfer": ExperimentCase("real_fix_pressure.pickle", "real_", real_network=True),
    "2019": ExperimentCase(
        "fix_pressure_2019.pickle", "2019_", real_network=True, single_year=True
    ),
}
ZONES = ("AB", "C")
