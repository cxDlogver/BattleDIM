"""Generate pump-corrected pressure features from simulated hydraulic measurements."""

import pickle

import pandas as pd

from wdn_ld.datasets.data_preprocessing.measurements import read_dataset
from wdn_ld.datasets.l_town.metadata import DMA_AB_sensors, DMA_C_sensors
from wdn_ld.leak_detection.methods.paths import (
    prepared_input, prepared_output, pressure_filename, save_pickle, simulation_input,
)

from .pump_response_model import (
    _difference_inputs, evaluate_pump_response, predict_pump_response, train_pump_models,
)

ZONE_SENSORS = {"AB": DMA_AB_sensors, "C": DMA_C_sensors}
NETWORK_SCENARIOS = {
    "ideal": ("leak_dataset", "no_leak_dataset"),
    "real": ("real_dataset", "real_no_dataset"),
}
YEARS = (2018, 2019)
NETWORKS = ("ideal", "real")
STATUSES = ("raw", "corrected")


def _read_measurements(name):
    """Read a scenario cache (or its workbook when the cache is absent)."""
    return read_dataset(simulation_input(name).parent, name)


def _model_name(zone):
    return f"pump_response_model_{zone}.pickle"


def _calibration_name(zone):
    return f"pump_calibration_{zone}"


def _predict_correction(models, raw_pressure_diff, pump_flow_diff):
    """Predict pump responses for all available sensors and subtract them."""
    predicted = pd.DataFrame(index=raw_pressure_diff.index, columns=raw_pressure_diff.columns, dtype=float)
    for sensor in raw_pressure_diff.columns:
        if sensor not in models:
            continue
        response = predict_pump_response(
            models[sensor], raw_pressure_diff[sensor], pump_flow_diff, q=48
        )
        predicted[sensor] = response.reindex(predicted.index)
    filled = predicted.fillna(0)
    corrected = raw_pressure_diff - filled
    return corrected, predicted, filled


def prepare_pump_models(zone="AB", *, return_details=False):
    """Load a zone pump model or train it from its cross-zone calibration scenario."""
    if zone not in ZONE_SENSORS:
        raise ValueError(f"Unknown pump model zone: {zone}")
    sensors = ZONE_SENSORS[zone]
    model_path = prepared_input(_model_name(zone))

    if model_path.exists() and not return_details:
        with model_path.open("rb") as stream:
            return pickle.load(stream)

    reference = _read_measurements("no_leak_dataset_2018")
    calibration = _read_measurements(_calibration_name(zone))

    if model_path.exists():
        with model_path.open("rb") as stream:
            models = pickle.load(stream)
    else:
        models, _ = train_pump_models(reference, calibration, sensors)
        save_pickle(prepared_output(_model_name(zone)), models)

    if not return_details:
        return models
    inputs = _difference_inputs(reference, calibration)
    summary = evaluate_pump_response(
        models, inputs["pressure_diff"], inputs["pump_flow_diff"], sensors
    )
    return {**inputs, **summary, "models": models}


def predict_pressure_measurements(observed_dataset, reference_name="no_leak_dataset_2018"):
    """Correct an arbitrary measurement dict with both zone models.

    Returns (corrected, predicted_response, raw_pressure_diff, pump_flow_diff),
    matching the fields used by multi-leak experiments.
    """
    models = {}
    for zone in ZONE_SENSORS:
        models.update(prepare_pump_models(zone=zone))
    reference = _read_measurements(reference_name)
    inputs = _difference_inputs(reference, observed_dataset)
    corrected, _, filled = _predict_correction(
        models, inputs["pressure_diff"], inputs["pump_flow_diff"]
    )
    return corrected, filled, inputs["pressure_diff"], inputs["pump_flow_diff"]


def _write_pressure(filename, data):
    target = prepared_output(filename)
    save_pickle(target, data)
    return target


def generate_pressure_features(network="ideal", year=2018, *, return_details=False):
    """Generate raw and pump-corrected annual pressure differences."""
    if network not in NETWORK_SCENARIOS:
        raise ValueError(f"Unknown network: {network}")
    if year not in YEARS:
        raise ValueError(f"Unsupported year: {year}")
    leak_stem, control_stem = NETWORK_SCENARIOS[network]
    reference = _read_measurements(f"{control_stem}_{year}")
    observed = _read_measurements(f"{leak_stem}_{year}")
    inputs = _difference_inputs(reference, observed)
    pump_flow_diff = inputs["pump_flow_diff"]
    raw_pressure_diff = inputs["pressure_diff"]

    models = {}
    for zone in ZONE_SENSORS:
        models.update(prepare_pump_models(zone=zone))
    corrected, predicted, _ = _predict_correction(models, raw_pressure_diff, pump_flow_diff)

    _write_pressure(pressure_filename(network, year, "raw"), raw_pressure_diff)
    _write_pressure(pressure_filename(network, year, "corrected"), corrected)

    if not return_details:
        return corrected
    return {
        "reference_pump_flow": inputs["reference_pump_flow"],
        "observed_pump_flow": inputs["calibration_pump_flow"],
        "pump_flow_diff": pump_flow_diff,
        "raw_pressure_diff": raw_pressure_diff,
        "predicted_pump_response": predicted,
        "corrected_pressure_diff": corrected,
    }


def combine_pressure_features(*, export_pressure_csv=False):
    """Concatenate annual pressure tables into the 2018_2019 tables."""
    outputs = []
    for network in NETWORKS:
        for status in STATUSES:
            annual = [
                pd.read_pickle(prepared_input(pressure_filename(network, year, status)))
                for year in YEARS
            ]
            combined = pd.concat(annual)
            target = _write_pressure(pressure_filename(network, None, status), combined)
            if export_pressure_csv:
                combined.to_csv(target.with_suffix(".csv"))
            outputs.append(target)
    return outputs


def run(*, export_pressure_csv=False):
    """Prepare models, rebuild all annual features and combine the two years."""
    for zone in ZONE_SENSORS:
        prepare_pump_models(zone=zone)
    for network in NETWORKS:
        for year in YEARS:
            generate_pressure_features(network=network, year=year)
    return combine_pressure_features(export_pressure_csv=export_pressure_csv)
