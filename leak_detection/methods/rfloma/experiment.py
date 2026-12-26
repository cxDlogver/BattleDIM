"""Coordinate the RFLOMA identification and localization evaluation stages."""

import argparse
import pickle

from wdn_ld.leak_detection.methods.ablation_studies.design import ABLATION_LABELS
from wdn_ld.leak_detection.methods.localization_evaluation.workflow import evaluate_case, evaluate_zone, evaluation_inputs
from wdn_ld.leak_detection.methods.paths import handoff_output, localization_result_output
from wdn_ld.leak_detection.methods.sequential_fuzzy_leakage_identification.monitoring import identify_case, identify_zone

from .cases import CASES
from .report import write_tables


def run_scenario(
    DMA, fix_pressure, inp_file, leak_data,
    leak_identification_file="leak_identification", leak_location_file="leak_location",
    *, variant="full",
):
    """Run a custom single-zone scenario, such as the DHFC figure notebook case."""
    handoff = identify_zone(DMA, fix_pressure, variant)
    with handoff_output(f"{leak_identification_file}_{DMA}.pickle").open("wb") as stream:
        pickle.dump(handoff, stream)
    evaluation = evaluation_inputs(inp_file, leak_data, "leak_demands.csv")
    detail = evaluate_zone(handoff[2], evaluation, variant)
    with localization_result_output(f"{leak_location_file}_{DMA}.pickle").open("wb") as stream:
        pickle.dump(detail, stream)


def run_case(name):
    identify_case(name)
    return evaluate_case(name)


def run_experiments(selection):
    if selection in CASES:
        run_case(selection)
        return
    names = ABLATION_LABELS if selection == "ablation" else CASES
    write_tables({name: run_case(name)[-1] for name in names})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=(*CASES, "ablation", "all"), nargs="?", default="2019")
    run_experiments(parser.parse_args(argv).case)


if __name__ == "__main__":
    main()
