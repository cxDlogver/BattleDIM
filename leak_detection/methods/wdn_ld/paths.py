"""Resolve datasets, stage-owned artifacts and cross-stage results."""

import os
import re
from pathlib import Path


REPOSITORY = Path(__file__).resolve().parents[3]
DETECTION = "leak_detection"
LOCALIZATION = "leak_localization"
SHARED = "experimental_results"
STAGES = {DETECTION, LOCALIZATION}


def _root(name, default):
    return (REPOSITORY / Path(os.environ.get(name, default)).expanduser()).resolve()


DATA_ROOT = _root("WDN_DATA_ROOT", REPOSITORY / "datasets")
RUN_ROOT = _root("WDN_RUN_ROOT", REPOSITORY)
RUN_ID = os.environ.get("WDN_RUN_ID", "local")
if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", RUN_ID):
    raise ValueError("WDN_RUN_ID must be a single directory name.")

HISTORICAL_DIRECTORIES = (
    REPOSITORY / SHARED / "historical",
    *(REPOSITORY / stage / kind / "historical"
      for stage in STAGES for kind in ("analysis_inputs", "analysis_outputs")),
)
if any(RUN_ROOT.is_relative_to(root) for root in (DATA_ROOT, *HISTORICAL_DIRECTORIES)):
    raise ValueError("WDN_RUN_ROOT must be outside historical results and dataset inputs.")

LTOWN = DATA_ROOT / "l_town"
NETWORKS = LTOWN / "network_models"
OBSERVATIONS = LTOWN / "benchmark_observations"
SIMULATED = LTOWN / "simulated_scenarios"
CONFIG_ROOT = REPOSITORY / "datasets" / "l_town" / "scenario_generation" / "configuration"
SARLL_CONFIG = REPOSITORY / LOCALIZATION / "methods" / "configuration" / "sarll_daily.yalm"

SHARED_INPUTS = {
    "no_leak_dataset_2018.pickle": "hydraulic_baselines",
    "Sensitivity_Matrix.pickle": "hydraulic_sensitivity",
    "PUMP_AB_model.pickle": "pump_response_models",
    "PUMP_C_model.pickle": "pump_response_models",
    "MultipleLeak.pickle": "scenario_cache",
}
LOCALIZATION_INPUTS = {
    "cluster_sensitivity_vectors.csv": "pipe_clustering",
    "cluster_sensitivity_vectors_cosine.csv": "pipe_clustering",
    "cluster_sensitivity_vectors_raw.csv": "pipe_clustering",
    "pipe_clusters.csv": "pipe_clustering",
    "multiple_leak_demands.pickle": "concurrent_leakage",
    "multiple_leak_pressures.pickle": "concurrent_leakage",
    "pipe_leak_demands.pickle": "single_leak_response",
    "pipe_leak_pressures.pickle": "single_leak_response",
    "sensor_max.pickle": "hydraulic_sensitivity",
    "leakage_center.pickle": "historical_estimates",
    "pipe_values_fix": "historical_estimates",
    "pipe_values_nofuzzy.pickle": "historical_estimates",
    "pipe_values_no_fix": "historical_estimates",
    "pipe_values_fuzzy.pickle": "historical_estimates",
}
GROUND_TRUTH = {"2018_leak_demand.csv", "2019_leak_demand.csv"}
DETECTION_INPUTS = {
    **{
        f"{stem}{suffix}.pickle": "pressure_features"
        for stem in ("pressure", "fix_pressure", "real_pressure", "real_fix_pressure")
        for suffix in ("", "_2018", "_2019")
    },
    **{
        f"{stem}_{year}.pickle": "annual_simulation_cache"
        for stem in ("leak_dataset", "no_leak_dataset", "real_dataset", "real_no_dataset")
        for year in (2018, 2019)
    },
    "leak_demands.csv": "evaluation_inputs",
    "sensor_sort.pickle": "evaluation_inputs",
    "PUMP_DMA_AB.pickle": "pump_response_calibration",
    "PUMP_DMA_C.pickle": "pump_response_calibration",
    "pressure_reset.pickle": "hydraulic_validation",
    "pump_response_trials": "hydraulic_validation",
    "pumps_diff_Q.csv": "hydraulic_validation",
    "sensors_diff_P.csv": "hydraulic_validation",
}


def _relative(*parts):
    path = Path(*parts)
    if path.anchor or ".." in path.parts:
        raise ValueError(f"Expected a repository-relative path, got {path}.")
    return path


def _isolated_path(base, *parts):
    path = (base / _relative(*parts)).resolve()
    if not path.is_relative_to(base):
        raise ValueError(f"Path escapes its input or output directory: {path}")
    return path


def _stage_directory(stage, kind):
    if stage not in STAGES:
        raise ValueError(f"Unknown experiment stage: {stage}")
    return _relative(stage, kind)


def _historical(directory):
    return REPOSITORY / directory / "historical"


def _run(directory):
    path = _isolated_path(RUN_ROOT, directory, "runs", RUN_ID)
    if any(path.is_relative_to(root.resolve()) for root in HISTORICAL_DIRECTORIES):
        raise ValueError(f"Output path resolves into historical results: {path}")
    return path


def _read(directory, filename, legacy=None):
    roots = (_run(directory), _historical(directory))
    if legacy is not None:
        for root in roots:
            for candidate in (filename, legacy):
                path = _isolated_path(root, candidate)
                if path.exists():
                    return path
        return _isolated_path(roots[-1], filename)
    local = _isolated_path(roots[0], filename)
    return local if local.exists() else _isolated_path(roots[-1], filename)


def _write(directory, filename):
    path = _isolated_path(_run(directory), filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def historical_outputs(stage, *parts):
    return _isolated_path(_historical(_stage_directory(stage, "analysis_outputs")), *parts)


def output_directory(stage, *parts, create=True):
    path = _isolated_path(_run(_stage_directory(stage, "analysis_outputs")), *parts)
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def input_directory(stage, *parts):
    path = _isolated_path(_run(_stage_directory(stage, "analysis_inputs")), *parts)
    path.mkdir(parents=True, exist_ok=True)
    return path


def output_input(stage, *parts):
    return _read(_stage_directory(stage, "analysis_outputs"), _relative(*parts))


def _prepared_artifact(filename):
    name = _relative(filename)
    if name.name in SHARED_INPUTS:
        return _relative(SHARED), _relative(SHARED_INPUTS[name.name], name)
    if name.name in LOCALIZATION_INPUTS:
        return (
            _stage_directory(LOCALIZATION, "analysis_inputs"),
            _relative(LOCALIZATION_INPUTS[name.name], name),
        )
    if name.parts and name.parts[0] in DETECTION_INPUTS:
        name = _relative(DETECTION_INPUTS[name.parts[0]], name)
    return _stage_directory(DETECTION, "analysis_inputs"), name


def prepared_input(filename):
    name = _relative(filename)
    if name.name in GROUND_TRUTH:
        return _isolated_path(OBSERVATIONS, "leakage_ground_truth", name)
    directory, artifact = _prepared_artifact(name)
    legacy = name if directory == _stage_directory(DETECTION, "analysis_inputs") and name != artifact else None
    return _read(directory, artifact, legacy=legacy)


def prepared_output(filename):
    if _relative(filename).name in GROUND_TRUTH:
        raise ValueError("Benchmark leakage ground truth is a read-only dataset input.")
    return _write(*_prepared_artifact(filename))


def handoff_input(filename):
    return _read(_relative(SHARED), _relative("detection_to_localization", filename))


def handoff_run_input(filename):
    return _isolated_path(_run(_relative(SHARED)), "detection_to_localization", filename)


def handoff_output(filename):
    return _write(_relative(SHARED), _relative("detection_to_localization", filename))


def detection_result(filename):
    return output_input(DETECTION, "rfloma", filename)


def detection_result_output(filename):
    return _write(_stage_directory(DETECTION, "analysis_outputs"), _relative("rfloma", filename))


def localization_result(filename):
    return output_input(LOCALIZATION, "rfloma", filename)


def localization_result_output(filename):
    return _write(_stage_directory(LOCALIZATION, "analysis_outputs"), _relative("rfloma", filename))


def simulation_run_path(scenario):
    return _isolated_path(
        RUN_ROOT, "datasets", "l_town", "simulated_scenarios", "runs", RUN_ID, scenario
    )


def simulation_input(scenario):
    active = simulation_run_path(scenario)
    return active if active.exists() else _isolated_path(SIMULATED, scenario)


def simulation_output(scenario):
    active = simulation_run_path(scenario)
    active.mkdir(parents=True, exist_ok=True)
    return active


def network_path(filename):
    # Older configurations may supply an absolute model path.
    path = Path(filename)
    return path if path.is_absolute() else _isolated_path(NETWORKS, path)
