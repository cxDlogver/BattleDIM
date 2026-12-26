"""Plan and replay L-Town leak samples without reading historical measurements."""
import csv
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
import json
from pathlib import Path

import wntr

from wdn_ld.leak_detection.methods.paths import CONFIG_ROOT, network_path, simulation_run_path
from wdn_ld.datasets.l_town.scenario_generation.simulation import annual


@dataclass(frozen=True)
class Case:
    pipes: tuple
    kind: str
    index: int = None
    profile: str = None

    def path(self, full_nodes=False):
        if self.index is None:
            folder = f"full_node_{self.kind}" if full_nodes else "single_leak"
            return Path(folder, f"{self.pipes[0]}_{self.kind}")
        suffix = "_abrupt" if self.kind == "abrupt" else ""
        return Path("multiple_leak", f"{len(self.pipes)}{suffix}", str(self.index))

    def configuration(self, base):
        times = base["times"].copy()
        if self.profile:
            times.update(base["profiles"][self.profile])
        start = times["LeakStartTime"]
        diameter = times.get("Diameter", 0.02)
        events = []
        for position, pipe in enumerate(self.pipes):
            # The archived 14-day incipient samples staggered peak and end,
            # in the original column order (not sorted pipe order).
            delay = position * times.get("IncipientOffsetMinutes", 0) if self.kind == "incipient" else 0
            end = datetime.fromisoformat(times["LeakEndTime"]) + timedelta(minutes=delay)
            peak = datetime.fromisoformat(times["LeakPeakTime"]) + timedelta(minutes=delay)
            if self.kind == "abrupt":
                peak = datetime.fromisoformat(start)
            events.append(f"{pipe}, {start}, {end:%Y-%m-%d %H:%M}, {diameter}, {self.kind}, {peak:%Y-%m-%d %H:%M}")
        config = {key: base[key] for key in ("Network", "pressure_sensors", "flow_sensors", "level_sensors", "amrs")}
        config.update(format="leak_sample", leakages=events,
                      times={key: times[key] for key in ("StartTime", "EndTime")})
        return config


def historical_cases(dataset):
    with (CONFIG_ROOT / f"{dataset}_cases.csv").open(encoding="utf8", newline="") as stream:
        for row in csv.DictReader(stream):
            if dataset == "single_leak":
                yield Case((row["pipe"],), row["type"])
            else:
                yield Case(tuple(row["pipes"].split()), row["type"], int(row["id"]), row["profile"])


def add_options(parser):
    parser.add_argument("--type", choices=("incipient", "abrupt", "both"))
    parser.add_argument("--dry-run", action="store_true", help="Check the selection without simulating or writing files.")
    parser.add_argument("--workers", type=int, default=1, help="Number of simultaneous hydraulic simulations.")


def _execute(job):
    config, filename, path, full_nodes = job
    return annual.run_config(config, filename, path, full_nodes=full_nodes)


def _complete(output, config, full_nodes, model_digest):
    # A different selection or a partial result must not be silently reused.
    try:
        manifest = json.loads((output / "manifest.json").read_text(encoding="utf8"))
        saved = output / "configuration.yalm"
        return (manifest["network_sha256"] == model_digest
                and manifest["full_nodes"] == full_nodes
                and manifest["configuration_sha256"] == annual._digest(saved)
                and annual.load_config(saved) == config
                and manifest["measurements_sha256"] == annual._digest(output / "Measurements.xlsx")
                and manifest["pickle_sha256"] == annual._digest(output / "Measurements.pickle")
                and all((output / f"Leak_{event.split(',')[0]}.xlsx").is_file()
                        for event in config["leakages"]))
    except (OSError, ValueError, KeyError):
        return False


def run_cases(dataset, cases, args):
    if args.workers < 1:
        raise ValueError("--workers must be positive.")
    full_nodes = getattr(args, "full_nodes", False)
    filename = f"{dataset}_configuration.yalm"
    base = annual.load_config(filename)
    model = network_path(base["Network"]["filename"])
    pipes = set(wntr.network.WaterNetworkModel(str(model)).pipe_name_list)
    digest = annual._digest(model)
    counts = Counter()
    seen = set()
    jobs = []
    for case in cases:
        if case.kind not in ("incipient", "abrupt") or not 1 <= len(case.pipes) <= 5:
            raise ValueError(f"Invalid case: {case}")
        if not set(case.pipes) <= pipes or len(set(case.pipes)) != len(case.pipes):
            raise ValueError(f"Unknown or duplicate pipes: {case.pipes}")
        path = case.path(full_nodes)
        if path in seen:
            raise ValueError(f"Duplicate case: {path}")
        seen.add(path)
        counts[case.kind] += 1
        config = case.configuration(base)
        output = simulation_run_path(path)
        if output.exists():
            if _complete(output, config, full_nodes, digest):
                continue
            raise FileExistsError(f"Incomplete or different sample: {output}. Use a new WDN_RUN_ID.")
        jobs.append((config, filename, path, full_nodes))
    if not seen:
        raise ValueError("No matching samples.")
    print(f"{dataset}: {len(seen)} selected {dict(counts)}, {len(jobs)} pending, {len(seen)-len(jobs)} complete")
    for config, _, path, _ in jobs[:3]:
        print(simulation_run_path(path), config["leakages"])
    if args.dry_run or not jobs:
        return
    if args.workers == 1:
        for job in jobs:
            _execute(job)
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            for _ in pool.map(_execute, jobs):
                pass
