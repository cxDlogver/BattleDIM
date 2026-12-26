"""Convert each scenario workbook into a cache of its measurement tables."""

import pickle
from pathlib import Path

import pandas as pd

from wdn_ld.leak_detection.methods.paths import prepared_input, prepared_output, save_pickle, simulation_run_path


def time_indexed(table):
    """Expose workbook columns and older indexed caches on the same time axis."""
    if not isinstance(table, pd.DataFrame):
        raise TypeError("Expected a measurement DataFrame.")
    if "Timestamp" in table.columns:
        frame = table.set_index("Timestamp")
    elif isinstance(table.index, pd.DatetimeIndex):
        return table
    else:
        raise ValueError("Missing Timestamp column or DatetimeIndex.")
    frame.index = pd.to_datetime(frame.index)
    return frame


def read_dataset(dir="", filename=None, *, refresh=False, validate=None):
    """Read a scenario. Validate newly converted tables before replacing a cache."""
    workbook = Path(dir) / filename / "Measurements.xlsx"
    active_workbook = simulation_run_path(filename) / "Measurements.xlsx"
    cache_name = f"{filename}.pickle"
    if not refresh and not (active_workbook.is_file() and workbook.resolve() == active_workbook.resolve()):
        cache = prepared_input(cache_name, preprocessing_group="annual_simulation_cache")
        if cache.is_file():
            with cache.open("rb") as stream:
                return pickle.load(stream)

    dataset = pd.read_excel(workbook, sheet_name=None)
    if validate is not None:
        validate(dataset)
    cache = prepared_output(cache_name, preprocessing_group="annual_simulation_cache")
    save_pickle(cache, dataset)
    return dataset
