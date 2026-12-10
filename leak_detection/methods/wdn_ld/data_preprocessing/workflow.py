"""Assemble pressure features and leakage truth for the benchmark experiments."""

import pandas as pd

from wdn_ld.paths import DETECTION, output_directory, prepared_input, prepared_output

from .measurements import write_pressure

PRESSURE_STEMS = ("pressure", "fix_pressure", "real_pressure", "real_fix_pressure")
YEARS = (2018, 2019)


def assemble_benchmark_inputs(*, export_pressure_csv=False):
    for stem in PRESSURE_STEMS:
        annual = [pd.read_pickle(prepared_input(f"{stem}_{year}.pickle")) for year in YEARS]
        pressure = pd.concat(annual)
        write_pressure(stem, pressure)
        if export_pressure_csv:
            output = output_directory(DETECTION, "pressure_exports") / f"{stem}.csv"
            pressure.to_csv(output)

    demands = [pd.read_csv(prepared_input(f"{year}_leak_demand.csv")) for year in YEARS]
    target = prepared_output("leak_demands.csv")
    pd.concat(demands).fillna(0).to_csv(target, index=False)
    print(f"Prepared four pressure tables and leakage demand in {target.parent.parent}.")
