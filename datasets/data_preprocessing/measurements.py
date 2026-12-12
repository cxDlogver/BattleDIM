"""Convert each scenario workbook into a cache of its measurement tables."""

import pickle
from pathlib import Path

import pandas as pd

from wdn_ld.paths import prepared_input, prepared_output, save_pickle, simulation_run_path


def read_dataset(dir="", filename=None):
    """Read all sheets of a scenario, preferring a newly simulated workbook."""
    workbook = Path(dir) / filename / "Measurements.xlsx"
    active_workbook = simulation_run_path(filename) / "Measurements.xlsx"
    cache_name = f"{filename}.pickle"
    if not (active_workbook.is_file() and workbook.resolve() == active_workbook.resolve()):
        cache = prepared_input(cache_name, preprocessing_group="annual_simulation_cache")
        if cache.is_file():
            with cache.open("rb") as stream:
                return pickle.load(stream)

    dataset = pd.read_excel(workbook, sheet_name=None)
    cache = prepared_output(cache_name, preprocessing_group="annual_simulation_cache")
    save_pickle(cache, dataset)
    return dataset
