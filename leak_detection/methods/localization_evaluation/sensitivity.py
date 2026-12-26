import os
import pickle
from pathlib import Path
from wdn_ld.leak_detection.methods.benchmark import DMA_AB_sensors, DMA_C_sensors
from wdn_ld.leak_detection.methods.paths import (
    localization_cache_pair, prepared_input, prepared_output, save_pickle, simulation_input,
)
import pandas as pd


def read_single_leak_pressures():
    cached = localization_cache_pair("pipe")
    if cached is not None:
        return pd.read_pickle(cached[0]), pd.read_pickle(cached[1])

    DATA_DIR = simulation_input("single_leak")
    no_leak_dataset_file = prepared_input("no_leak_dataset_2018.pickle")
    with open(no_leak_dataset_file, "rb") as f:
        no_leak_dataset = pickle.load(f)
    no_leak_pressure = no_leak_dataset['Pressures (m)']

    pipe_leak_pressures = {
        'abrupt': {},
        'incipient': {},
    }
    pipe_leak_demands = {
        'abrupt': {},
        'incipient': {},
    }
    for root, dirs, files in os.walk(DATA_DIR):
        for file in files:
            if file.endswith(".pickle"):
                filename = os.path.join(root, file)
                path = Path(filename)
                pipe_name = path.parent.name.split("_")[0]
                if path.parent.name.endswith('abrupt'):
                    leak_type = 'abrupt'
                else:
                    leak_type = 'incipient'
                with open(filename, 'rb') as f:
                    if pipe_name not in pipe_leak_pressures[leak_type]:
                        pipe_leak_pressures[leak_type][pipe_name] = {}
                    if pipe_name not in pipe_leak_demands[leak_type]:
                        pipe_leak_demands[leak_type][pipe_name] = {}
                    leak_dataset = pickle.load(f)
                    for item in leak_dataset:
                        leak_dataset[item].set_index("Timestamp", inplace=True)
                        leak_dataset[item].index = pd.to_datetime(leak_dataset[item].index)
                    pressure = (no_leak_pressure - leak_dataset['Pressures (m)']).dropna()
                    demand = leak_dataset['LeakDemands (L_h)']
                    pipe_leak_pressures[leak_type][pipe_name] = pressure
                    pipe_leak_demands[leak_type][pipe_name] = demand

    if not pipe_leak_pressures["incipient"]:
        raise FileNotFoundError(f"No incipient single-leak measurements in {DATA_DIR}")
    save_pickle(prepared_output("pipe_leak_pressures.pickle"), pipe_leak_pressures)
    save_pickle(prepared_output("pipe_leak_demands.pickle"), pipe_leak_demands)
    return pipe_leak_pressures, pipe_leak_demands


def generate_sensitivity():
    """Save sensor-by-pipe sensitivity and the strongest pipe for each sensor."""
    pressures, _ = read_single_leak_pressures()
    sensors = DMA_AB_sensors + DMA_C_sensors
    mean_drops = {
        pipe: frame.mean(axis=0).reindex(sensors).fillna(0.0)
        for pipe, frame in pressures["incipient"].items()
    }
    if not mean_drops:
        raise ValueError("Single-leak cache has no incipient pressure responses.")
    absolute = pd.DataFrame(mean_drops, index=sensors).abs()
    lower, upper = absolute.min().min(), absolute.max().max()
    if upper == lower:
        raise ValueError("No variation in the single-leak pressure responses.")
    matrix = (absolute - lower) / (upper - lower)
    sensor_max = matrix.idxmax(axis=1)
    save_pickle(prepared_output("Sensitivity_Matrix.pickle"), matrix)
    save_pickle(prepared_output("sensor_max.pickle"), sensor_max)
    return matrix, sensor_max


if __name__ == "__main__":
    generate_sensitivity()
