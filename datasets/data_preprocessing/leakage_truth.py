"""Merge annual leakage-demand truth tables for the benchmark experiments."""

import pandas as pd

from wdn_ld.leak_detection.methods.paths import prepared_input, prepared_output

YEARS = (2018, 2019)


def merge_leakage_demands():
    """Concatenate the 2018 and 2019 ground-truth tables into leak_demands.csv."""
    demands = [pd.read_csv(prepared_input(f"{year}_leak_demand.csv")) for year in YEARS]
    target = prepared_output("leak_demands.csv")
    pd.concat(demands).fillna(0).to_csv(target, index=False)
    return target
