"""Reconstruct DHFC pressure features from simulated hydraulic measurements."""

import pickle

from wdn_ld.leak_detection.methods.assemble import write_pressure
from wdn_ld.leak_detection.methods.benchmark import DMA_AB_sensors, DMA_C_sensors
from wdn_ld.datasets.data_preprocessing.measurements import read_dataset
from wdn_ld.leak_detection.methods.paths import prepared_input, prepared_output, save_pickle, simulation_input

from .pump_response import evaluate_pump_model, get_dataset, train_pump_model


def load_pump_models():
    """Read the calibrated zone models, or fit them from the paired pump trials."""
    models = {}
    for zone, sensors in (("AB", DMA_AB_sensors), ("C", DMA_C_sensors)):
        filename = f"PUMP_{zone}_model.pickle"
        source = prepared_input(filename)
        if source.exists():
            with source.open("rb") as stream:
                zone_models = pickle.load(stream)
        else:
            _, _, flow, pressure = get_dataset(
                prepared_input("no_leak_dataset_2018.pickle"),
                prepared_input(f"PUMP_DMA_{zone}.pickle"),
            )
            zone_models = {sensor: train_pump_model(pressure[sensor], flow) for sensor in sensors}
            save_pickle(prepared_output(filename), zone_models)
        models.update(zone_models)
    return models


def rebuild_annual_pressure():
    models = load_pump_models()
    for prefix, leak_name, control_name in (
        ("", "leak_dataset", "no_leak_dataset"),
        ("real_", "real_dataset", "real_no_dataset"),
    ):
        for year in (2018, 2019):
            simulations = [f"{stem}_{year}" for stem in (leak_name, control_name)]
            leak, control = [
                read_dataset(simulation_input(name).parent, name) for name in simulations
            ]
            corrected, _, uncorrected, _ = evaluate_pump_model(models, leak, control)
            write_pressure(f"{prefix}fix_pressure", corrected, year=year)
            write_pressure(f"{prefix}pressure", uncorrected, year=year)
