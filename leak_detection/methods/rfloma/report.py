"""Rebuild RFLOMA result tables from one coherent set of saved experiment artifacts."""

import argparse
import pickle

import pandas as pd

from wdn_ld.leak_detection.methods.ablation_studies.design import ABLATION_LABELS
from wdn_ld.leak_detection.methods.localization_evaluation.workflow import evaluation_inputs, score_zones
from wdn_ld.leak_detection.methods.paths import (
    DETECTION,
    LOCALIZATION,
    detection_result_output,
    historical_outputs,
    output_directory,
)
from wdn_ld.leak_detection.methods.rfloma.cases import CASES, ZONES


TRANSFER_LABELS = {"baseline": "Ideal Model", "transfer": "Real Model"}


def write_tables(scores):
    for filename, labels in (("ablation.csv", ABLATION_LABELS), ("transform.csv", TRANSFER_LABELS)):
        if labels.keys() <= scores.keys():
            columns = {}
            for name, label in labels.items():
                score = scores[name]
                columns[label] = [score["S"], score["tp"] / score["total"], score["fp"]]
            pd.DataFrame(columns).to_csv(detection_result_output(filename), index=False)

    rows = [
        {
            "case": name,
            "tp": score["tp"],
            "total": score["total"],
            "tpr": score["tp"] / score["total"],
            "fp": score["fp"],
            "billable_alarms": int(score["cost_r"] / 500),
            "economic_score_eur": score["S"],
        }
        for name, score in scores.items()
    ]
    path = detection_result_output("experiment_summary.csv")
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def read_pickle(path):
    with path.open("rb") as f:
        return pickle.load(f)


def read_location_table(path):
    centers = read_pickle(path)[-3]
    if "time" not in centers:
        centers = centers.rename_axis("time").reset_index()
    return centers


def add_arguments(parser):
    parser.add_argument("--run", action="store_true", help="Read only the current WDN_RUN_ID.")
    parser.add_argument("--from-localization", action="store_true", help="Rescore saved AB/C centroids.")
    parser.add_argument("--case", nargs="+", choices=CASES, help="Select cases. By default read all seven.")


def generate_report(args):
    stage = LOCALIZATION if args.from_localization else DETECTION
    source = (
        output_directory(stage, "rfloma", create=False)
        if args.run
        else historical_outputs(stage, "rfloma")
    )
    names = args.case or CASES
    scores = {}
    for name in names:
        case = CASES[name]
        if args.from_localization:
            centers = [
                read_location_table(source / case.location_file(zone))
                for zone in ZONES
            ]
            _, events, demands = evaluation_inputs(case.model_path, case.events, case.demand_file)
            result = score_zones(centers, events, demands)
            with detection_result_output(case.score_file).open("wb") as f:
                pickle.dump(result, f)
        else:
            result = read_pickle(source / case.score_file)
        scores[name] = result[-1]
    print(write_tables(scores))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    generate_report(parser.parse_args(argv))


if __name__ == "__main__":
    main()
