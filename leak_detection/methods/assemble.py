"""Assemble pressure features and leakage truth for the benchmark experiments."""

import pandas as pd

from wdn_ld.leak_detection.methods.paths import (
    PRESSURE_FEATURES, prepared_input, prepared_output, pressure_filename, save_pickle,
)

PRESSURE_STEMS = tuple(PRESSURE_FEATURES)
YEARS = (2018, 2019)


def write_pressure(stem, data, *, year=None):
    """Store a single year or the combined pressure difference in detection results."""
    target = prepared_output(pressure_filename(stem, year))
    save_pickle(target, data)
    return target


def assemble_benchmark_inputs(*, export_pressure_csv=False):
    for stem in PRESSURE_STEMS:
        annual = [pd.read_pickle(prepared_input(pressure_filename(stem, year))) for year in YEARS]
        pressure = pd.concat(annual)
        pressure_file = write_pressure(stem, pressure)
        if export_pressure_csv:
            pressure.to_csv(pressure_file.with_suffix(".csv"))

    demands = [pd.read_csv(prepared_input(f"{year}_leak_demand.csv")) for year in YEARS]
    target = prepared_output("leak_demands.csv")
    pd.concat(demands).fillna(0).to_csv(target, index=False)
    print(f"Pressure tables: {pressure_file.parent}")
    print(f"Leakage demand: {target}")
