"""Unified command line for the water distribution network experiments."""

import argparse
from importlib import import_module
import sys

from wdn_ld.leak_detection.methods.rfloma.cases import CASES


DELEGATED_STAGES = {
    "report": ("wdn_ld.leak_detection.methods.rfloma.report", "Rebuild RFLOMA scores and comparison tables."),
    "generate-annual": ("wdn_ld.datasets.l_town.scenario_generation.simulation.generate_annual", "Generate annual L-Town hydraulic scenarios."),
    "simulate": ("wdn_ld.datasets.l_town.scenario_generation.simulation.single_leak", "Generate L-Town single-leak scenarios."),
    "simulate-multiple": ("wdn_ld.datasets.l_town.scenario_generation.simulation.multiple_leak", "Generate multiple-leak scenarios."),
    "sarll": ("wdn_ld.leak_localization.methods.sarll.experiment", "Run the SARLL concurrent localization experiment."),
    "sarll-report": ("wdn_ld.leak_localization.methods.sarll.report", "Rebuild the SARLL localization report."),
}


def _assemble(args):
    from wdn_ld.datasets.data_preprocessing.leakage_truth import merge_leakage_demands
    from wdn_ld.leak_detection.methods.dynamic_hydraulic_feature_correction.pressure_correction_workflow import (
        combine_pressure_features,
    )

    combine_pressure_features(export_pressure_csv=args.export_pressure_csv)
    merge_leakage_demands()


def _correct_pressure(args):
    from wdn_ld.datasets.data_preprocessing.leakage_truth import merge_leakage_demands
    from wdn_ld.leak_detection.methods.dynamic_hydraulic_feature_correction.pressure_correction_workflow import run

    run(export_pressure_csv=args.export_pressure_csv)
    merge_leakage_demands()


def _identify(args):
    from wdn_ld.leak_detection.methods.sequential_fuzzy_leakage_identification.monitoring import identify_case

    for name in CASES if args.case == "all" else (args.case,):
        identify_case(name)


def _evaluate(args):
    from wdn_ld.leak_detection.methods.localization_evaluation.workflow import evaluate_case
    from wdn_ld.leak_detection.methods.rfloma.report import write_tables

    if args.case == "all":
        write_tables({name: evaluate_case(name)[-1] for name in CASES})
    else:
        evaluate_case(args.case)


def _run(args):
    from wdn_ld.leak_detection.methods.rfloma.experiment import run_experiments

    run_experiments(args.case)


def main(argv=None):
    arguments = sys.argv[1:] if argv is None else argv
    if arguments and arguments[0] in DELEGATED_STAGES:
        module, _ = DELEGATED_STAGES[arguments[0]]
        import_module(module).main(arguments[1:])
        return

    parser = argparse.ArgumentParser(description=__doc__)
    stages = parser.add_subparsers(dest="stage", required=True)

    for name, help_text, handler in (
        ("prepare", "Assemble benchmark pressure and leakage truth.", _assemble),
        ("dhfc", "Rebuild annual DHFC features and assemble the benchmark inputs.", _correct_pressure),
    ):
        stage = stages.add_parser(name, help=help_text, description=help_text)
        stage.add_argument("--export-pressure-csv", action="store_true",
                           help="Write the four derived pressure tables as CSV.")
        stage.set_defaults(handler=handler)

    for name, help_text, handler in (
        ("sfli", "Identify daily leakage alarms and save both zone handoffs.", _identify),
        ("localization-evaluation", "Evaluate alarms saved under the same run ID.", _evaluate),
        ("run", "Run identification and spatial evaluation end to end.", _run),
    ):
        stage = stages.add_parser(name, help=help_text, description=help_text)
        choices = (*CASES, "all", "ablation") if name == "run" else (*CASES, "all")
        stage.add_argument("case", nargs="?", default="baseline", choices=choices)
        stage.set_defaults(handler=handler)

    ablation = stages.add_parser("ablation", help="Run the four published ablation cases.")
    ablation.set_defaults(case="ablation", handler=_run)

    for name, (_, help_text) in DELEGATED_STAGES.items():
        stages.add_parser(name, help=help_text)

    args = parser.parse_args(arguments)
    args.handler(args)


if __name__ == "__main__":
    main()
