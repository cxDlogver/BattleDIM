"""Generate specified pipes or reproduce the archived single-leak set."""
import argparse

from wdn_ld.datasets.l_town.scenario_generation.simulation.batch_simulation import Case, add_options, historical_cases, run_cases


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--all", action="store_true", help="Replay the single_leak_cases.csv inventory.")
    source.add_argument("--pipe", action="append", help="Pipe ID. Repeat for multiple pipes.")
    parser.add_argument("--full-nodes", action="store_true", help="Export pressure for all junctions.")
    add_options(parser)
    args = parser.parse_args(argv)
    if args.all:
        cases = (case for case in historical_cases("single_leak")
                 if args.type in (None, "both", case.kind))
    else:
        kinds = ("incipient", "abrupt") if args.type == "both" else (args.type or "incipient",)
        cases = (Case((pipe,), kind) for pipe in args.pipe for kind in kinds)
    run_cases("single_leak", cases, args)


if __name__ == "__main__":
    main()
