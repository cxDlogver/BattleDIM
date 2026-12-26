"""Validate alarm centroids and score the two monitoring zones."""

import pickle

import pandas as pd
import wntr

from wdn_ld.leak_detection.methods.paths import (
    detection_result_output,
    handoff_run_input,
    localization_result_output,
    prepared_input,
)
from wdn_ld.leak_detection.methods.rfloma.cases import CASES, ZONES

from .centroid import PipeResponseMatcher, compute_leakage_center_single
from .geometry import get_coordinate
from .scoring import calculate_economic_value, generate_detection_correction, get_leakage_center


def evaluation_inputs(inp_file, events, demand_file):
    coords = get_coordinate(wntr.network.WaterNetworkModel(str(inp_file)))
    event_info = pd.DataFrame(events, columns=["linkID", "startTime", "endTime"])
    event_info = event_info.join(coords, on="linkID")
    for col in ("startTime", "endTime"):
        event_info[col] = pd.to_datetime(event_info[col]).dt.normalize()
    return coords, event_info, pd.read_csv(prepared_input(demand_file))


def score_zones(centers_by_zone, event_info, demands):
    # AB claims each event first across the two zone results, as in the paper evaluation.
    tables = []
    total = None
    for centers in centers_by_zone:
        corrections, remaining_events = generate_detection_correction(centers, event_info)
        score = calculate_economic_value(corrections, centers, event_info, demands)
        tables.append(corrections)
        if total is None:
            total = score.copy()
        else:
            for metric in ("S", "cost_w", "cost_r", "tp", "fp"):
                total[metric] += score[metric]
        event_info = remaining_events
    return (*tables, total)


def evaluate_zone(alarm_pressure, evaluation, variant):
    coords, event_info, demands = evaluation
    centroids = pd.DataFrame(index=alarm_pressure.index, columns=["x_center", "y_center", "pipes"])
    pipe_probabilities = pd.DataFrame(columns=alarm_pressure.index)
    matcher = PipeResponseMatcher()
    for day, readings in alarm_pressure.iterrows():
        probabilities, _, _ = matcher.match(readings)
        if variant == "no-fis":
            pipe_probabilities.loc[day] = probabilities
        elif variant != "no-state":
            pipe_probabilities[day] = probabilities
        center, pipes = compute_leakage_center_single(probabilities, coords)
        if center is None:
            centroids.drop(index=day, inplace=True)
            continue
        centroids.loc[day, "x_center"] = center[0]
        centroids.loc[day, "y_center"] = center[1]
        centroids.loc[day, "pipes"] = pipes

    centers = get_leakage_center(centroids, coords, event_info, distance_thresh=300.0)
    corrections, _ = generate_detection_correction(centers, event_info)
    score = calculate_economic_value(corrections, centers, event_info, demands)
    detail = (centroids, centers, corrections, score)
    return detail if variant == "no-state" else (pipe_probabilities, *detail)


def evaluate_case(name):
    case = CASES[name]
    handoffs = [handoff_run_input(case.handoff_file(zone)) for zone in ZONES]
    missing = [path for path in handoffs if not path.is_file()]
    if missing:
        raise FileNotFoundError(
            f"Run 'python -m wdn_ld.leak_detection.methods sfli {name}' with the same WDN_RUN_ID first. "
            f"Missing {', '.join(str(path) for path in missing)}."
        )

    evaluation = evaluation_inputs(case.model_path, case.events, case.demand_file)
    centers = []
    for zone, handoff in zip(ZONES, handoffs):
        with handoff.open("rb") as stream:
            _, _, pressure, _ = pickle.load(stream)
        detail = evaluate_zone(pressure, evaluation, case.variant)
        centers.append(detail[-3])
        with localization_result_output(case.location_file(zone)).open("wb") as stream:
            pickle.dump(detail, stream)

    _, events, demands = evaluation
    result = score_zones(centers, events, demands)
    with detection_result_output(case.score_file).open("wb") as stream:
        pickle.dump(result, stream)
        print(f"{name}: {result[-1]} -> {stream.name}", flush=True)
    return result
