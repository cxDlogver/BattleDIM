"""Reproduce recorded multi-leak cases or sample new combinations with a seed."""
import argparse
import pickle
import random

from wdn_ld.leak_detection.methods.benchmark import DMA_AB_sensors
from wdn_ld.leak_detection.methods.paths import prepared_input
from wdn_ld.datasets.l_town.scenario_generation.simulation.batch_simulation import Case, add_options, historical_cases, run_cases


def random_cases(seed, samples, counts, kind):
    # The matrix has sensors as rows. sensor_max.pickle instead records the
    # strongest pipe per sensor, which cannot assign every pipe to a group.
    with prepared_input("Sensitivity_Matrix.pickle").open("rb") as stream:
        matrix = pickle.load(stream)
    best_sensor = matrix.idxmax(axis="index")
    groups = [sorted(best_sensor[best_sensor == sensor].index) for sensor in sorted(DMA_AB_sensors)]
    groups = [pipes for pipes in groups if pipes]
    for count in counts:
        if count > len(groups):
            raise ValueError("Too few distinct sensor groups.")
        rng = random.Random(f"{seed}/{count}")
        seen = set()
        for _ in range(max(1000, 100 * samples)):
            pipes = tuple(rng.choice(group) for group in rng.sample(groups, count))
            key = frozenset(pipes)
            if len(key) != count or key in seen:
                continue
            seen.add(key)
            kinds = ("incipient", "abrupt") if kind == "both" else (kind,)
            for current in kinds:
                yield Case(pipes, current, len(seen) - 1)
            if len(seen) == samples:
                break
        else:
            raise ValueError(f"Cannot draw {samples} different {count}-pipe cases. Reduce --samples.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--all", action="store_true", help="Replay the multiple_leak_cases.csv inventory.")
    source.add_argument("--seed", type=int, help="Sample new combinations with a reproducible seed.")
    parser.add_argument("--samples", type=int, help="New combinations per count with --seed (default 200).")
    parser.add_argument("--count", type=int, choices=range(1, 6), help="Only use this many simultaneous leaks.")
    parser.add_argument("--id", type=int, action="append", help="Select an archived sample ID. Repeatable.")
    add_options(parser)
    args = parser.parse_args(argv)
    if args.all:
        if args.samples is not None:
            parser.error("--samples requires --seed")
        cases = (case for case in historical_cases("multiple_leak")
                 if args.type in (None, "both", case.kind)
                 and (args.count is None or len(case.pipes) == args.count)
                 and (args.id is None or case.index in args.id))
    else:
        if args.id is not None or (args.samples is not None and args.samples < 1):
            parser.error("--seed takes a positive --samples and cannot be combined with --id")
        counts = [args.count] if args.count else range(1, 6)
        cases = random_cases(args.seed, args.samples or 200, counts, args.type or "abrupt")
    run_cases("multiple_leak", cases, args)


if __name__ == "__main__":
    main()
