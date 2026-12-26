"""Generate the eight RFLOMA annual hydraulic scenarios or a custom baseline."""
import argparse
import os
from pathlib import Path

from wdn_ld.leak_detection.methods.benchmark import ANNUAL_CONFIGS
from wdn_ld.leak_detection.methods.paths import network_path, simulation_run_path
from wdn_ld.datasets.l_town.scenario_generation.simulation.annual import configured_events, load_config, run

CONFIGS = ANNUAL_CONFIGS
NETWORKS = {"Model": "L-TOWN_v2_Model.inp", "Real": "L-TOWN_v2_Real.inp"}


def scenario_name(year, network, leakage):
    if year not in CONFIGS or network not in NETWORKS:
        raise ValueError("Unsupported year or network.")
    if network == "Model":
        stem = "leak_dataset" if leakage else "no_leak_dataset"
    else:
        stem = "real_dataset" if leakage else "real_no_dataset"
    return f"{stem}_{year}"


def annual_plan(years=(2018, 2019), networks=("Model", "Real"), leakages=(True, False)):
    return [
        (CONFIGS[year], scenario_name(year, network, leakage), NETWORKS[network], leakage)
        for year in years for network in networks for leakage in leakages
    ]


def generate_annual(year, network, leakage):
    return run(CONFIGS[year], scenario=scenario_name(year, network, leakage),
               network=NETWORKS[network], leakage=leakage)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="Generate all eight annual scenarios.")
    parser.add_argument("--year", type=int, choices=tuple(CONFIGS), action="append")
    parser.add_argument("--network", choices=tuple(NETWORKS), action="append")
    parser.add_argument("--condition", choices=("leak", "no-leak", "both"))
    parser.add_argument("--config", help="Custom YAML configuration (including short baselines).")
    parser.add_argument("--scenario", help="Output scenario name for a custom configuration.")
    parser.add_argument("--full-nodes", action="store_true", help="Export all junction pressures in custom mode.")
    parser.add_argument("--dry-run", action="store_true", help="List expected scenarios without running WNTR.")
    args = parser.parse_args(argv)

    custom = args.config or os.environ.get("WDN_BASELINE_CONFIG")
    custom_scenario = args.scenario or os.environ.get("WDN_BASELINE_SCENARIO")
    annual_selected = args.all or args.year or args.network or args.condition
    if args.config or (not annual_selected and (custom or custom_scenario)):
        if annual_selected:
            parser.error("Custom configuration cannot be combined with annual selectors.")
        custom = custom or "dataset_configuration.yalm"
        plan = [(custom, custom_scenario or Path(custom).stem, None, None)]
    else:
        if args.scenario or args.full_nodes:
            parser.error("--scenario and --full-nodes require custom mode.")
        if not annual_selected:
            parser.error("Choose --all, annual selectors, or --config.")
        if args.all and (args.year or args.network or args.condition):
            parser.error("--all cannot be combined with annual selectors.")
        conditions = {"leak": (True,), "no-leak": (False,), "both": (True, False)}
        plan = annual_plan(
            tuple(dict.fromkeys(args.year or CONFIGS)),
            tuple(dict.fromkeys(args.network or NETWORKS)),
            conditions[args.condition or "both"],
        )

    # Preflight all targets before running the first expensive scenario.
    problems = []
    for filename, scenario, network, leakage in plan:
        config = load_config(filename)
        inp = network_path(network or config["Network"]["filename"])
        output = simulation_run_path(scenario)
        count = 0 if leakage is False else len(configured_events(config))
        print(f"{scenario}: {inp.name}, {config['times']['StartTime']} -> "
              f"{config['times']['EndTime']}, {count} events -> {output}")
        if not inp.is_file():
            problems.append(f"Missing network model: {inp}")
        if output.exists():
            problems.append(f"Scenario already exists: {output}")
    if problems:
        print("\n".join(problems))
    if args.dry_run:
        return
    if problems:
        parser.error("Resolve the preflight issues (use a fresh WDN_RUN_ID for new outputs).")

    for filename, scenario, network, leakage in plan:
        run(filename, scenario=scenario, network=network,
            leakage=leakage, full_nodes=args.full_nodes)


if __name__ == "__main__":
    main()
