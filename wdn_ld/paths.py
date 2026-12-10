"""Repository paths and the boundary between historical inputs and new runs."""

import os
from pathlib import Path


REPOSITORY = Path(__file__).resolve().parents[1]


def _environment_path(name, default):
    path = Path(os.environ.get(name, default)).expanduser()
    return (REPOSITORY / path).resolve()


DATA_ROOT = _environment_path("WDN_DATA_ROOT", REPOSITORY / "data")
CONFIG_ROOT = REPOSITORY / "configs" / "battledim"
NETWORKS = DATA_ROOT / "battledim" / "networks"
SIMULATED = DATA_ROOT / "battledim" / "simulated"
PROCESSED = DATA_ROOT / "battledim" / "processed"
HISTORICAL_RESULTS = REPOSITORY / "results" / "historical"
RUN_ROOT = _environment_path("WDN_RUN_ROOT", REPOSITORY / "results" / "runs" / "local")

if any(
    RUN_ROOT.is_relative_to(snapshot) or snapshot.is_relative_to(RUN_ROOT)
    for snapshot in (DATA_ROOT, HISTORICAL_RESULTS)
):
    raise ValueError("WDN_RUN_ROOT must be separate from the input and historical data.")


def _read_path(current, historical):
    return current if current.exists() else historical


def run_directory(*parts):
    path = RUN_ROOT.joinpath(*parts).resolve()
    if not path.is_relative_to(RUN_ROOT):
        raise ValueError(f"Output directory escapes WDN_RUN_ROOT: {path}")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _output_file(directory, filename):
    filename = Path(filename)
    return run_directory(directory, filename.parent) / filename.name


def simulation_input(scenario):
    return _read_path(RUN_ROOT / "simulated" / scenario, SIMULATED / scenario)


def simulation_output(scenario):
    return run_directory("simulated", scenario)


def processed_input(filename):
    return _read_path(RUN_ROOT / "processed" / filename, PROCESSED / filename)


def processed_output(filename):
    return _output_file("processed", filename)


def rfloma_input(filename):
    return _read_path(
        RUN_ROOT / "rfloma" / filename, HISTORICAL_RESULTS / "rfloma" / filename
    )


def rfloma_output(filename):
    return _output_file("rfloma", filename)


def network_path(filename):
    return NETWORKS / filename
