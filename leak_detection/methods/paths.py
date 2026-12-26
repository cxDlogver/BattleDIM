"""Resolve datasets, stage-owned artifacts and cross-stage results."""

import os
import pickle
import re
from pathlib import Path
from tempfile import TemporaryDirectory


REPOSITORY = Path(__file__).resolve().parents[2]
DETECTION = "leak_detection"
LOCALIZATION = "leak_localization"
SHARED = "experimental_results"
PREPROCESSING = Path("datasets/data_preprocessing")
DETECTION_RESULTS = Path(SHARED) / DETECTION
LOCALIZATION_RESULTS = Path(SHARED) / LOCALIZATION
DETECTION_CACHE = Path(DETECTION) / "cache"
LOCALIZATION_CACHE = Path(LOCALIZATION) / "cache"
STAGES = {DETECTION, LOCALIZATION}


def _root(name, default):
    return (REPOSITORY / Path(os.environ.get(name, default)).expanduser()).resolve()


DATA_ROOT = _root("WDN_DATA_ROOT", REPOSITORY / "datasets")
RUN_ROOT = _root("WDN_RUN_ROOT", REPOSITORY)
RUN_ID = os.environ.get("WDN_RUN_ID", "local")
if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", RUN_ID):
    raise ValueError("WDN_RUN_ID must be a single directory name.")

HISTORICAL_DIRECTORIES = (
    REPOSITORY / "datasets" / "history",
    *(REPOSITORY / stage / "history" for stage in STAGES),
    REPOSITORY / PREPROCESSING / "historical",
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

# Legacy groups are read only when a cache has not yet been migrated.
DETECTION_CACHES = {
    "leak_demands.csv": "evaluation_inputs",
    "MultipleLeak.pickle": "scenario_cache",
}
LOCALIZATION_CACHES = {
    "multiple_leak_demands.pickle", "multiple_leak_pressures.pickle",
    "pipe_leak_demands.pickle", "pipe_leak_pressures.pickle",
}
LOCALIZATION_ARTIFACTS = {
    "sensor_sort.pickle", "Sensitivity_Matrix.pickle", "sensor_max.pickle",
    "pipe_clusters.csv", "cluster_sensitivity_vectors.csv",
}
VALIDATION_TABLES = {"pumps_diff_Q.csv", "sensors_diff_P.csv"}
GROUND_TRUTH = {"2018_leak_demand.csv", "2019_leak_demand.csv"}
MASKING_SCENARIO = "strong_weak_leak_masking"
_LEGACY_MASKING_SCENARIO = "pressure_reset"
PRESSURE_FEATURES = {
    "pressure": ("leak_dataset", "pressure_diff"),
    "fix_pressure": ("leak_dataset", "corrected_pressure_diff"),
    "real_pressure": ("real_dataset", "pressure_diff"),
    "real_fix_pressure": ("real_dataset", "corrected_pressure_diff"),
}


def pressure_filename(stem, year=None):
    """Name a pressure difference after its leaking scenario and time span."""
    source, feature = PRESSURE_FEATURES[stem]
    period = "2018_2019" if year is None else str(year)
    return f"{source}_{period}_{feature}.pickle"


# Accept existing callers and older caches with names like fix_pressure_2018.
_PRESSURE_ALIASES = {
    f"{stem}{suffix}.pickle": pressure_filename(stem, year)
    for stem in PRESSURE_FEATURES
    for year, suffix in ((None, ""), (2018, "_2018"), (2019, "_2019"))
}
_ARTIFACT_ALIASES = {
    **_PRESSURE_ALIASES,
    f"{_LEGACY_MASKING_SCENARIO}.pickle": f"{MASKING_SCENARIO}.pickle",
}
_LEGACY_NAMES = {new: old for old, new in _ARTIFACT_ALIASES.items()}

# Groups are used only to locate copies made before the flat layout.
DETECTION_ARTIFACTS = {
    **{name: "pressure_features" for name in _PRESSURE_ALIASES.values()},
    "PUMP_AB_model.pickle": "pump_response_models",
    "PUMP_C_model.pickle": "pump_response_models",
}
PREPROCESSING_INPUTS = {
    **{
        f"{stem}_{year}.pickle": "annual_simulation_cache"
        for stem in ("leak_dataset", "no_leak_dataset", "real_dataset", "real_no_dataset")
        for year in (2018, 2019)
    },
    "no_leak_dataset_2018.pickle": "hydraulic_baselines",
    "PUMP_DMA_AB.pickle": "pump_response_calibration",
    "PUMP_DMA_C.pickle": "pump_response_calibration",
    f"{MASKING_SCENARIO}.pickle": "hydraulic_validation",
}


def _dataset_input(name):
    """Fixed data and archived experiments are read-only under WDN_DATA_ROOT."""
    if str(name) in GROUND_TRUTH:
        return _isolated_path(OBSERVATIONS, "leakage_ground_truth", name)
    if str(name) in VALIDATION_TABLES:
        return _isolated_path(DATA_ROOT, "hydraulic_validation", name)
    if name.parts and name.parts[0] == "pump_response_trials":
        return _isolated_path(DATA_ROOT, "history", DETECTION, name)
    if str(name) in {"leakage_center.pickle", "pipe_values_fix", "pipe_values_no_fix",
                     "pipe_values_fuzzy.pickle", "pipe_values_nofuzzy.pickle"}:
        return _isolated_path(DATA_ROOT, "history", LOCALIZATION, "historical_estimates", name)
    if str(name) in {"cluster_sensitivity_vectors_raw.csv", "cluster_sensitivity_vectors_cosine.csv"}:
        return _isolated_path(DATA_ROOT, "history", LOCALIZATION, "pipe_clustering", name)
    return None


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


def _read(directory, filename, *alternatives, legacy_directory=None):
    # An existing run always takes precedence over a historical copy.
    directories = (directory,) if legacy_directory is None else (directory, legacy_directory)
    for resolve in (_run, _historical):
        for source in directories:
            root = resolve(source)
            for candidate in (filename, *alternatives):
                path = _isolated_path(root, candidate)
                if path.exists():
                    return path
    return _isolated_path(_historical(directory), filename)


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
    """Per-run simulation cache for the daily trial prototype."""
    path = _isolated_path(RUN_ROOT, _stage_directory(stage, "cache"), *parts, RUN_ID)
    path.mkdir(parents=True, exist_ok=True)
    return path


def output_input(stage, *parts):
    return _read(_stage_directory(stage, "analysis_outputs"), _relative(*parts))


def _prepared_artifact(filename, preprocessing_group=None):
    name = _relative(filename)
    name = Path(_ARTIFACT_ALIASES.get(str(name), name))
    if str(name) in DETECTION_ARTIFACTS or preprocessing_group == "pressure_features":
        if len(name.parts) != 1:
            raise ValueError("Detection artifacts require a single filename.")
        return DETECTION_RESULTS, name
    if str(name) in PREPROCESSING_INPUTS or preprocessing_group is not None:
        if len(name.parts) != 1:
            raise ValueError("Preprocessing requires a single filename.")
        return PREPROCESSING, name
    if str(name) in DETECTION_CACHES:
        return DETECTION_CACHE, name
    if str(name) in LOCALIZATION_CACHES:
        return LOCALIZATION_CACHE, name
    if str(name) in LOCALIZATION_ARTIFACTS:
        return LOCALIZATION_RESULTS, name
    if len(name.parts) == 1 and name.suffix == ".csv":
        # Historical preparation scripts also export the original CSV names.
        if name.with_suffix(".pickle").name in _PRESSURE_ALIASES:
            return DETECTION_RESULTS, name
    raise ValueError(f"Unknown prepared file: {name}")


def _flat_path(root, directory, filename):
    return _isolated_path(_isolated_path(root, directory), filename)


def _flat_input(directory, filename, group):
    """Read new results first, falling back to pre-migration locations."""
    alias = _LEGACY_NAMES.get(filename.name)
    names = (filename,) if alias is None else (filename, Path(alias))
    roots = tuple(dict.fromkeys((RUN_ROOT, REPOSITORY)))
    locations = (directory, PREPROCESSING) if group == "pressure_features" else (directory,)
    for location in locations:
        for root in roots:
            for name in names:
                path = _flat_path(root, location, name)
                if path.is_file():
                    return path

    if group is None:
        return _flat_path(RUN_ROOT, directory, filename)

    # Read older checkouts without creating their former input directories.
    # Legacy pump models were shared. Measurement and pressure caches were
    # stored by run ID, either under datasets or in the stage input folders.
    candidates = [p for name in names for p in (_relative(group, name), name)]
    if group in ("pump_response_models", "scenario_cache", "hydraulic_sensitivity"):
        previous = _read(Path(SHARED), *candidates)
    elif directory == DETECTION_CACHE:
        previous = _read(_stage_directory(DETECTION, "analysis_inputs"), *candidates)
    else:
        legacy = (_relative(SHARED) if group == "hydraulic_baselines"
                  else _stage_directory(DETECTION, "analysis_inputs"))
        previous = _read(PREPROCESSING, *candidates, legacy_directory=legacy)
    return previous if previous.is_file() else _flat_path(RUN_ROOT, directory, filename)


def prepared_input(filename, *, preprocessing_group=None):
    name = _relative(filename)
    fixed = _dataset_input(name)
    if fixed is not None:
        return fixed
    directory, artifact = _prepared_artifact(name, preprocessing_group)
    if directory == DETECTION_CACHE:
        group = DETECTION_CACHES[artifact.name]
    elif directory == PREPROCESSING:
        group = PREPROCESSING_INPUTS.get(artifact.name, preprocessing_group)
    elif directory == DETECTION_RESULTS:
        group = DETECTION_ARTIFACTS.get(artifact.name)
    elif artifact.name == "Sensitivity_Matrix.pickle":
        group = "hydraulic_sensitivity"
    else:
        group = None
    return _flat_input(directory, artifact, group)


def prepared_output(filename, *, preprocessing_group=None):
    if _dataset_input(_relative(filename)) is not None:
        raise ValueError(f"Read-only dataset input: {filename}")
    directory, artifact = _prepared_artifact(filename, preprocessing_group)
    path = _flat_path(RUN_ROOT, directory, artifact)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def localization_cache_pair(prefix):
    """Read pressure and demand from one cache root or rebuild both from scenarios."""
    pressure = prepared_input(f"{prefix}_leak_pressures.pickle")
    demand = prepared_input(f"{prefix}_leak_demands.pickle")
    if not pressure.is_file() and not demand.is_file():
        return None
    if pressure.parent != demand.parent or not (pressure.is_file() and demand.is_file()):
        raise FileNotFoundError(f"Expected a matching pair of localization caches: {pressure}, {demand}")
    return pressure, demand


def save_pickle(target, data):
    """Replace a pickle only after serialization succeeds."""
    with TemporaryDirectory(dir=target.parent) as temp:
        staged = Path(temp) / target.name
        with staged.open("wb") as stream:
            pickle.dump(data, stream)
        staged.replace(target)


def handoff_input(filename):
    """Figure notebooks may fall back to archived handoffs."""
    current = handoff_run_input(filename)
    if current.is_file():
        return current
    return _isolated_path(_historical(SHARED), "detection_to_localization", filename)


def handoff_run_input(filename):
    """Localization must use the alarms computed for this exact run."""
    cache = _isolated_path(RUN_ROOT, DETECTION_CACHE, "detection_to_localization", RUN_ID)
    return _isolated_path(cache, filename)


def handoff_output(filename):
    path = handoff_run_input(filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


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
    """Look in this run first, then in the main and archived scenario directories."""
    name = _relative(scenario)
    candidates = (name,)
    aliases = (MASKING_SCENARIO, _LEGACY_MASKING_SCENARIO)
    if name.parts and name.parts[0] in aliases:
        candidates = tuple(Path(alias, *name.parts[1:]) for alias in aliases)
    for candidate in candidates:
        active = simulation_run_path(candidate)
        if active.exists():
            return active
    archived = DATA_ROOT / "history" / "l_town" / "simulated_scenarios"
    for directory in (SIMULATED, archived):
        for candidate in candidates:
            path = _isolated_path(directory, candidate)
            if path.exists():
                return path
    return _isolated_path(SIMULATED, candidates[0])


def simulation_output(scenario):
    active = simulation_run_path(scenario)
    active.mkdir(parents=True, exist_ok=True)
    return active


def network_path(filename):
    # Older configurations may supply an absolute model path.
    path = Path(filename)
    return path if path.is_absolute() else _isolated_path(NETWORKS, path)
