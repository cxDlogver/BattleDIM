"""Read and cache annual EPANET measurement datasets."""

import os
import pandas as pd
import pickle
from pathlib import Path
from wdn_ld.paths import prepared_input, prepared_output, simulation_run_path


def read_dataset(dir="", filename=None):
    """
    读取数据集
    :param dir: 数据集目录
    :param filename: 数据集文件名
    :return: pandas DataFrame，表示读取的数据集
    """
    pickle_file = prepared_input(f"{filename}.pickle")
    workbook = Path(dir) / filename / "Measurements.xlsx"
    active_workbook = simulation_run_path(filename) / "Measurements.xlsx"
    # Explicit fresh simulation takes precedence over an unrelated historical cache.
    if active_workbook.is_file() and workbook.resolve() == active_workbook.resolve():
        dataset = pd.read_excel(workbook, sheet_name=None)
        with open(prepared_output(f'{filename}.pickle'), 'wb') as f:
            pickle.dump(dataset, f)
    elif os.path.exists(pickle_file):
        with open(pickle_file, 'rb') as f:
            dataset = pickle.load(f)
    else:
        dataset = pd.read_excel(workbook, sheet_name=None)
        with open(prepared_output(f'{filename}.pickle'), 'wb') as f:
            pickle.dump(dataset, f)
    return dataset


def write_pressure(name, data):
    with prepared_output(f"{name}.pickle").open("wb") as stream:
        pickle.dump(data, stream)
